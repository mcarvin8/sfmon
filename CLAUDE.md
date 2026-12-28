# sfmon

Python service that polls Salesforce orgs on a schedule and exposes what it
finds as Prometheus metrics on `:9001/metrics`. Ships as a Docker image
(`mcarvin8/sfmon`), a PyPI package (`sfmon`) and a GitHub Action. Grafana
dashboards live in `grafana/` and are attached to each GitHub release.

## Commands

```sh
python -m pytest -q                 # tests (pythonpath = src)
python -m ruff check .
python -m ruff format --check .
```

Run all three before every commit. CI runs the same.

## Commits and pull requests

- **No Claude attribution.** No `Co-Authored-By: Claude` trailer, no
  "Generated with Claude Code" line, no session link, in commits or PR bodies.
  `.claude/settings.json` turns the defaults off; don't add them by hand.
- Conventional Commit titles (`feat:`, `fix:`, `chore:`, `docs:`, `ci:`,
  `test:`, `refactor:`). release-please builds versions and the changelog from
  them, so the type decides the version bump. Don't edit `CHANGELOG.md` or
  `version.txt` by hand.
- Work on a branch and open a PR. The maintainer merges; never merge it
  yourself.
- release-please PRs show failing checks because the GitHub token opens them.
  That's expected.

## Rules the tests enforce

- Every gauge name starts with `sfmon_` and every label is snake_case.
- Every metric must appear on a shipped dashboard
  (`test_every_metric_is_on_a_dashboard`). A metric kept off on purpose goes
  in `NOT_ON_DASHBOARDS` in `tests/test_metric_names.py`, with a reason.
- Dashboard queries may only use defined metrics.
- Label names that look like timestamps, counts, measured values or free text
  (`*_date`, `*_time`, `total_*`, `used_*`, `avg_*`, `email` ...) fail
  `test_gauge_labels_are_bounded`. Export the value as its own gauge; a label
  that truly can't churn goes in `ALLOWED_UNBOUNDED_LABELS` with a reason.
- v3 compatibility: `prometheus/` has recording rules mapping old v3 names to
  the `sfmon_` names. A new metric with no v3 name goes in `NO_V3_NAME`.

## Conventions

- Gauges are `OrgAwareGauge` (`src/sfmon/org_gauge.py`). A collector calls
  `clear()` at the start of its run, which drops only the current org's
  series, so in fleet mode one org never wipes another's. Use
  `gauge_transaction()` when a run sets several gauges that must change
  together. Don't call `clear_all()` from collectors.
- Keep labels bounded: no IDs, timestamps or free text as label values.
- Count gauges plus averages: for "average X", export the count too, so
  dashboards can do `sum(avg * count) / sum(count)` across orgs.
- **Dashboard line endings.** `salesforce-audit.json` and
  `salesforce-tech-debt-monitoring.json` are stored with CRLF;
  `salesforce-monitoring.json` is LF. `.gitattributes` says `eol=lf`, so a
  normal `git add` would rewrite the CRLF files whole. Edit them byte-for-byte
  and stage with
  `git update-index --add --cacheinfo 100644,$(git hash-object -w --no-filters <file>),<file>`.
- Dashboards use the `${datasource}` variable, never a fixed datasource uid.

## Soak testing

`dev/soak/` runs a released image for a day against a scratch org with real
activity, with Prometheus and Grafana, and takes the docs screenshots. See
[dev/soak/README.md](dev/soak/README.md). Never commit `dev/soak/sfmon.env`:
it holds an org auth URL, which is a refresh token.

## Docs site

The site at <https://mcarvin8.github.io/sfmon/> is the `gh-pages` branch, not
`docs/`. Screenshots from a soak run go there.
