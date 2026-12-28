"""Run every dashboard panel's queries against the soak Prometheus and list the empty ones.

Reads the expanded dashboards in grafana/dashboards/ (run expand_dashboards.py
first). Each Prometheus target is run as a range query over --from (default
the last 24 hours), with custom variables set to their dashboard defaults, or
to every option with --all-options. A panel is "empty" when none of its
targets return a sample in the window. A time series panel has "breaks" when
a series stops and comes back inside the window, which Grafana draws as a
gap in the line (gaps the panel's spanNulls setting joins are ignored). A
series starting late or ending early is not a break, but a time series panel
"stops" when one of a query's series ends well before the others from the same
query (for example one limit's line ending while the rest carry on), which is
how a metric that quietly stops being exported shows up. A job summary from
sfmon_job_success and the run timestamps follows.

    python check_panels.py                  # last 24h, default variable values
    python check_panels.py --from 2h --all-options
    python check_panels.py --json report.json
    python check_panels.py --from 12h --per-org   # fleet: all orgs, then each org

The dashboards' org dropdown is set to All, or with --per-org to each org
Prometheus has in turn, so a fleet run shows which org a panel is empty for.

Expected empties in a scratch org: panels built on event log files (Event
Monitoring isn't available there). Anything else empty is worth a look.
"""

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DASHBOARDS = HERE / "grafana" / "dashboards"
DURATION = re.compile(r"^(\d+)([smhd])$")
SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def seconds(text):
    m = DURATION.match(text)
    if not m:
        raise SystemExit(f"bad duration {text!r}, use e.g. 90m, 24h, 2d")
    return int(m.group(1)) * SECONDS[m.group(2)]


def prom(base, path, **params):
    url = f"{base}{path}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=60) as r:
        body = json.load(r)
    if body.get("status") != "success":
        raise RuntimeError(body.get("error", body))
    return body["data"]


def walk(panels):
    for p in panels:
        yield p
        yield from walk(p.get("panels", []))


LABEL_VALUES = re.compile(r"^label_values\(\s*([^,]+?)\s*,\s*(\w+)\s*\)$")


def variable_values(dashboard, all_options, scope):
    """name -> list of values to try, for custom and query variables.

    A query variable (the dashboards' org dropdown) gets its All value, or the
    value scope gives it: {"org": "devhub"} checks every panel for one org.
    """
    out = {}
    for v in dashboard.get("templating", {}).get("list", []):
        if v.get("type") == "query":
            if v["name"] in scope:
                # Grafana escapes a selected value for a regex matcher.
                out[v["name"]] = [re.escape(scope[v["name"]])]
            else:
                out[v["name"]] = [v.get("allValue") or ".*"]
            continue
        if v.get("type") != "custom":
            continue
        options = [o["value"] for o in v.get("options", []) if "value" in o]
        current = v.get("current", {}).get("value")
        if isinstance(current, list):
            current = current[0] if current else None
        out[v["name"]] = options if all_options and options else [current]
    return out


def query_variable_options(prometheus, dashboard, name):
    """The values a label_values() query variable offers, from Prometheus."""
    for v in dashboard.get("templating", {}).get("list", []):
        if v.get("type") == "query" and v["name"] == name:
            m = LABEL_VALUES.match(v.get("definition", ""))
            if m:
                return prom(
                    prometheus, f"/api/v1/label/{m.group(2)}/values", **{"match[]": m.group(1)}
                )
    return []


def expand(expr, values, window_s, step_s):
    """Yield (label, expr) with Grafana macros and variables filled in."""
    expr = (
        expr.replace("$__rate_interval", f"{max(step_s * 4, 60)}s")
        .replace("${__rate_interval}", f"{max(step_s * 4, 60)}s")
        .replace("$__interval", f"{step_s}s")
        .replace("${__interval}", f"{step_s}s")
        .replace("$__range", f"{window_s}s")
        .replace("${__range}", f"{window_s}s")
    )
    used = [n for n in values if re.search(r"\$\{?" + n + r"\b", expr)]
    combos = [{}]
    for n in used:
        combos = [dict(c, **{n: val}) for c in combos for val in values[n]]
    for c in combos:
        e = expr
        for n, val in c.items():
            e = re.sub(r"\$\{" + n + r"(:\w+)?\}|\$" + n + r"\b", str(val), e)
        yield ",".join(f"{k}={v}" for k, v in c.items()), e


def span_nulls_s(panel):
    """Gap length (s) Grafana joins over for this panel: 0 none, None all."""
    custom = panel.get("fieldConfig", {}).get("defaults", {}).get("custom", {})
    span = custom.get("spanNulls", False)
    if span is True:
        return None
    if isinstance(span, (int, float)) and not isinstance(span, bool):
        return span / 1000
    return 0


def series_gaps(result, step_s, joined_s):
    """Interior breaks per series: gaps between a series' first and last sample.

    A range query fills holes shorter than Prometheus's lookback (5m), so a
    missing step here is a hole Grafana draws as a broken line too. Series that
    start late or stop early aren't breaks; a series that stops and comes back is.
    """
    out = []
    for s in result:
        ts = [float(v[0]) for v in s.get("values", [])]
        holes = [
            (a, b)
            for a, b in zip(ts, ts[1:], strict=False)
            if b - a > step_s * 1.5 and (joined_s == 0 or b - a - step_s > joined_s)
        ]
        if holes:
            labels = {k: v for k, v in s["metric"].items() if k not in ("__name__", "instance")}
            out.append({"series": labels, "holes": holes})
    return out


def series_stops(result, step_s):
    """Series that end well before the query's other series do.

    The yardstick is the newest sample of any series in the result, so a whole
    query going quiet (sfmon down, laptop asleep) isn't flagged here; one
    series out of several ending early is. A series whose labels change over
    time ends early too, so this also catches label churn.
    """
    lasts = [(s, float(s["values"][-1][0])) for s in result if s.get("values")]
    if len(lasts) < 2:
        return []
    newest = max(last for _, last in lasts)
    slack = max(3 * step_s, 600)
    return [
        {
            "series": {k: v for k, v in s["metric"].items() if k not in ("__name__", "instance")},
            "last": last,
        }
        for s, last in lasts
        if newest - last > slack
    ]


def check_dashboard(d, args, window_s, step_s, now, scope):
    values = variable_values(d, args.all_options, scope)
    rows = []
    for p in walk(d.get("panels", [])):
        targets = [t for t in p.get("targets", []) if t.get("expr") and not t.get("hide")]
        if not targets:
            continue
        results = []
        is_ts = p.get("type") == "timeseries"
        joined = span_nulls_s(p) if is_ts else None
        for t in targets:
            for label, expr in expand(t["expr"], values, window_s, step_s):
                try:
                    data = prom(
                        args.prometheus,
                        "/api/v1/query_range",
                        query=expr,
                        start=now - window_s,
                        end=now,
                        step=step_s,
                    )
                    series = len(data["result"])
                    gaps = (
                        series_gaps(data["result"], step_s, joined)
                        if is_ts and joined is not None
                        else []
                    )
                    stops = series_stops(data["result"], step_s) if is_ts else []
                    err = None
                except Exception as e:  # report and keep going
                    series, gaps, stops, err = 0, [], [], str(e)
                results.append(
                    {
                        "ref": t.get("refId"),
                        "vars": label,
                        "series": series,
                        "gaps": gaps,
                        "stops": stops,
                        "error": err,
                        "expr": expr,
                    }
                )
        rows.append(
            {
                "dashboard": d.get("title"),
                "scope": ",".join(f"{k}={v}" for k, v in scope.items()) or "all orgs",
                "id": p.get("id"),
                "title": p.get("title") or "(untitled)",
                "type": p.get("type"),
                "ok": any(r["series"] for r in results),
                "broken": any(r["gaps"] for r in results),
                "stopped": any(r["stops"] for r in results),
                "errors": [r for r in results if r["error"]],
                "targets": results,
            }
        )
    return rows


def job_summary(args, now):
    def by_job(query, value=float):
        return {
            (r["metric"].get("org", ""), r["metric"]["job"]): value(float(r["value"][1]))
            for r in prom(args.prometheus, "/api/v1/query", query=query, time=now)["result"]
        }

    ok = by_job("sfmon_job_success")
    last_ok = by_job("sfmon_job_last_success_timestamp_seconds", lambda v: now - v)
    failed_runs = by_job(f"changes(sfmon_job_success[{seconds(args.window)}s])")
    return [
        {
            "org": key[0],
            "job": key[1],
            "success": ok[key],
            "last_success_age_s": round(last_ok.get(key, -1)),
            "success_flips": failed_runs.get(key, 0),
        }
        for key in sorted(ok)
    ]


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--prometheus", default="http://127.0.0.1:9090")
    ap.add_argument(
        "--from", dest="window", default="24h", help="window to look back over, e.g. 2h, 24h"
    )
    ap.add_argument(
        "--all-options", action="store_true", help="try every option of custom variables"
    )
    ap.add_argument(
        "--per-org",
        action="store_true",
        help="fleet mode: check every dashboard for each org on its own too, not only for all orgs",
    )
    ap.add_argument("--json", help="also write the full report here")
    args = ap.parse_args()

    window_s = seconds(args.window)
    step_s = max(60, window_s // 300)
    now = time.time()
    files = sorted(DASHBOARDS.glob("*.json"))
    if not files:
        sys.exit(f"no dashboards in {DASHBOARDS}; run expand_dashboards.py first")

    panels = []
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        scopes = [{}]
        if args.per_org:
            scopes += [{"org": o} for o in query_variable_options(args.prometheus, d, "org")]
        for scope in scopes:
            panels += check_dashboard(d, args, window_s, step_s, now, scope)
    jobs = job_summary(args, now)

    for dash, scope in dict.fromkeys((p["dashboard"], p["scope"]) for p in panels):
        mine = [p for p in panels if p["dashboard"] == dash and p["scope"] == scope]
        empty = [p for p in mine if not p["ok"]]
        broken = [p for p in mine if p["broken"]]
        stopped = [p for p in mine if p["stopped"]]
        print(
            f"\n== {dash} [{scope}]: {len(mine) - len(empty)}/{len(mine)} panels have data, "
            f"{len(broken)} time series panel(s) with breaks, {len(stopped)} with series that stop early"
        )
        for p in empty:
            print(f"   EMPTY  #{p['id']:<4} {p['title']}  [{p['type']}]")
            for t in p["targets"]:
                print(f"            {t['ref']} {t['vars']} {t['error'] or ''} {t['expr'][:110]}")
        for p in mine:
            if not p["broken"]:
                continue
            print(f"   BREAKS #{p['id']:<4} {p['title']}")
            for t in p["targets"]:
                for g in t["gaps"]:
                    holes = ", ".join(
                        f"{time.strftime('%m-%d %H:%M', time.localtime(a))}-{time.strftime('%H:%M', time.localtime(b))}"
                        for a, b in g["holes"][:4]
                    )
                    more = f" (+{len(g['holes']) - 4} more)" if len(g["holes"]) > 4 else ""
                    print(f"            {t['ref']} {t['vars']} {g['series']}: {holes}{more}")
        for p in stopped:
            print(f"   STOPS  #{p['id']:<4} {p['title']}")
            for t in p["targets"]:
                for g in t["stops"][:4]:
                    when = time.strftime("%m-%d %H:%M", time.localtime(g["last"]))
                    print(f"            {t['ref']} {t['vars']} {g['series']}: last sample {when}")
                if len(t["stops"]) > 4:
                    print(f"            {t['ref']} (+{len(t['stops']) - 4} more)")
        for p in mine:
            for e in p["errors"]:
                print(f"   ERROR  #{p['id']:<4} {p['title']}: {e['error']}")

    bad = [j for j in jobs if j["success"] != 1]
    print(f"\n== Jobs: {len(jobs) - len(bad)}/{len(jobs)} succeeding now")
    fleet = any(j["org"] for j in jobs)
    for j in jobs:
        flag = "FAIL " if j["success"] != 1 else "     "
        name = f"{j['org']}/{j['job']}" if fleet else j["job"]
        print(
            f"   {flag}{name:<56} last ok {j['last_success_age_s']:>6}s ago, "
            f"success flips in window: {j['success_flips']:.0f}"
        )

    if args.json:
        Path(args.json).write_text(
            json.dumps({"panels": panels, "jobs": jobs}, indent=2), encoding="utf-8"
        )
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
