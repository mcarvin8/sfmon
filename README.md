# SFMon site (GitHub Pages)

This branch is the site at <https://mcarvin8.github.io/sfmon/>. It is not part of SFMon's
source and has no history in common with `main`.

- `index.html`: the home page. The version comes from PyPI when the page loads.
- `metrics/`: every collector job, its default schedule and metrics, and the Grafana dashboards.
- `deploy/`: authentication (auth URL, JWT bearer flow), Docker, pip, one-shot mode, the GitHub Action, fleet mode,
  AWS Secrets Manager, TLS/mTLS for `/metrics`, OTLP.
- `configure/`: presets, schedules, custom SOQL metrics, file-based reports.
- `alerting/`: PromQL rules, alerts on SFMon itself, built-in Slack alerts.
- `assets/site.css`: shared styles, based on the aplint site's.
- `assets/dashboards/`: Grafana screenshots of the included dashboards, taken on a scratch org running
  the sfdx-hardis training's Helios Energy app, with generated batch jobs and deployments.
- `assets/og.png`: the link preview image, drawn from `assets/og.html` (see the comment in it).

The pages are written by hand from `README.md` and `docs/` on `main`, which stay the full
reference. Edit these pages when a job, metric or option ships.
