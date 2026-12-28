"""Guards for metric naming: one sfmon_ prefix, snake_case labels, and no
dashboard, docs PromQL example or compat rule pointing at a metric that doesn't exist."""

import importlib
import json
import pathlib
import re

import pytest

from sfmon.org_gauge import OrgAwareGauge

ROOT = pathlib.Path(__file__).resolve().parent.parent
GAUGE_MODULES = [
    "sfmon.core.gauges",
    "sfmon.audit.gauges",
    "sfmon.ops.gauges",
    "sfmon.tech_debt.gauges",
    "sfmon.self_metrics",
]
SNAKE_CASE = re.compile(r"[a-z][a-z0-9_]*")
SFMON_NAME = re.compile(r"(?<![A-Za-z0-9_])sfmon_(?:[a-z0-9_]|\$\{(?:interval|bulk_api)\})+")
# Values of the Grafana variables that dashboards splice into metric names.
VARIABLES = {"${interval}": ("hourly", "daily"), "${bulk_api}": ("bulk_api", "bulk_api2")}
# Defined, but on purpose not on a dashboard: the panels use the _count gauges,
# and these stay for alert rules and the v3 compat rules.
NOT_ON_DASHBOARDS = {"sfmon_deployment_status", "sfmon_validation_status"}


def _gauges():
    gauges = []
    for module_name in GAUGE_MODULES:
        module = importlib.import_module(module_name)
        gauges += [v for v in vars(module).values() if isinstance(v, OrgAwareGauge)]
    return gauges


GAUGES = _gauges()
DEFINED = {g.name for g in GAUGES}


def _referenced(text):
    """sfmon_ metric names in text, expanding the Grafana variables in VARIABLES."""
    names = set()
    for match in SFMON_NAME.findall(text):
        expanded = {match}
        for variable, values in VARIABLES.items():
            expanded = {n.replace(variable, v) for n in expanded for v in values}
        names |= expanded
    return names


def _dashboard_queries(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("expr", "query", "definition") and isinstance(value, str):
                yield value
            else:
                yield from _dashboard_queries(value)
    elif isinstance(node, list):
        for value in node:
            yield from _dashboard_queries(value)


def test_gauge_modules_define_every_gauge():
    assert len(GAUGES) == len(DEFINED) >= 80


@pytest.mark.parametrize("gauge", GAUGES, ids=lambda g: g.name)
def test_gauge_name_has_sfmon_prefix(gauge):
    assert gauge.name.startswith("sfmon_")
    assert SNAKE_CASE.fullmatch(gauge.name)


@pytest.mark.parametrize("gauge", GAUGES, ids=lambda g: g.name)
def test_gauge_labels_are_snake_case(gauge):
    bad = [label for label in gauge._original_labelnames if not SNAKE_CASE.fullmatch(label)]
    assert not bad


@pytest.mark.parametrize(
    "dashboard", sorted((ROOT / "grafana").glob("*.json")), ids=lambda p: p.name
)
def test_dashboard_queries_use_defined_metrics(dashboard):
    queries = _dashboard_queries(json.loads(dashboard.read_text(encoding="utf-8")))
    referenced = set().union(*(_referenced(q) for q in queries))
    assert referenced, "dashboard has no sfmon_ queries"
    assert referenced <= DEFINED, sorted(referenced - DEFINED)


def _panel_exprs(node):
    if isinstance(node, dict):
        if isinstance(node.get("expr"), str):
            yield node["expr"]
        for value in node.values():
            yield from _panel_exprs(value)
    elif isinstance(node, list):
        for value in node:
            yield from _panel_exprs(value)


@pytest.mark.parametrize(
    "dashboard", sorted((ROOT / "grafana").glob("*.json")), ids=lambda p: p.name
)
def test_dashboard_queries_filter_by_org_variable(dashboard):
    """Every metric selector honours the org dropdown, so fleet-mode users can
    pick one org or several."""
    d = json.loads(dashboard.read_text(encoding="utf-8"))
    org_vars = [v for v in d["templating"]["list"] if v["name"] == "org"]
    assert org_vars and org_vars[0]["includeAll"] and org_vars[0]["allValue"] == ".*"
    selector = re.compile(SFMON_NAME.pattern + r"(\{[^}]*\})?")
    unscoped = [
        m.group(0)
        for expr in _panel_exprs(d["panels"])
        for m in selector.finditer(expr)
        if 'org=~"$org"' not in (m.group(1) or "")
    ]
    assert not unscoped, unscoped


def test_every_metric_is_on_a_dashboard():
    referenced = set()
    for dashboard in (ROOT / "grafana").glob("*.json"):
        queries = _dashboard_queries(json.loads(dashboard.read_text(encoding="utf-8")))
        referenced |= set().union(*(_referenced(q) for q in queries))
    assert not DEFINED - NOT_ON_DASHBOARDS - referenced, sorted(
        DEFINED - NOT_ON_DASHBOARDS - referenced
    )
    assert not NOT_ON_DASHBOARDS & referenced


@pytest.mark.parametrize(
    "doc",
    [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))],
    ids=lambda p: p.name,
)
def test_promql_examples_use_defined_metrics(doc):
    blocks = re.findall(r"```promql(.*?)```", doc.read_text(encoding="utf-8"), re.S)
    referenced = set().union(set(), *(_referenced(b) for b in blocks))
    assert referenced <= DEFINED, sorted(referenced - DEFINED)


def test_docs_have_promql_examples():
    docs = [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]
    assert any("```promql" in d.read_text(encoding="utf-8") for d in docs)


# Metrics added after v4.0 have no v3 name, so no compat rule records them.
NO_V3_NAME = {
    "sfmon_deployment_count",
    "sfmon_validation_count",
    "sfmon_org_connected",
    "sfmon_org_reauthentications",
    "sfmon_org_login_failures",
    "sfmon_org_last_login_timestamp_seconds",
    "sfmon_org_info",
    "sfmon_org_limit_used",
    "sfmon_org_limit_max",
    # v7: values, IDs and timestamps moved out of labels into their own gauges
    "sfmon_apex_exceptions",
    "sfmon_apex_long_running_requests",
    "sfmon_apex_long_running_avg_run_time_milliseconds",
    "sfmon_apex_long_running_avg_exec_time_milliseconds",
    "sfmon_apex_long_running_avg_db_time",
    "sfmon_async_apex_job_errors",
    "sfmon_bulk_api_daily_records_processed",
    "sfmon_bulk_api_daily_records_failed",
    "sfmon_bulk_api_hourly_records_processed",
    "sfmon_bulk_api_hourly_records_failed",
    "sfmon_bulk_api2_daily_records_processed",
    "sfmon_bulk_api2_daily_records_failed",
    "sfmon_bulk_api2_hourly_records_processed",
    "sfmon_bulk_api2_hourly_records_failed",
    "sfmon_permission_set_license_expiration_timestamp_seconds",
    "sfmon_usage_based_entitlement_expiration_timestamp_seconds",
    "sfmon_scheduled_apex_job_next_fire_timestamp_seconds",
    "sfmon_scheduled_apex_job_previous_fire_timestamp_seconds",
}


def test_compat_rules_record_from_defined_metrics():
    rules = (ROOT / "prometheus" / "sfmon-v3-compat.rules.yml").read_text(encoding="utf-8")
    records = re.findall(r"- record: (\S+)", rules)
    exprs = re.findall(r"expr: '(.*)'", rules)
    assert (
        len(records)
        == len(exprs)
        == len(DEFINED - NO_V3_NAME - {g.name for g in GAUGES if g.name.startswith("sfmon_job_")})
    )
    assert set().union(*(_referenced(e) for e in exprs)) <= DEFINED
    assert not set(records) & DEFINED
