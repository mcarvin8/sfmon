# Soak test kit

Runs a released sfmon image for a day or more against a throwaway scratch
org that has real activity in it, so every dashboard row has data. Use it to
check a release under load, catch scheduler or memory problems that unit tests
can't, and take the screenshots for the docs site.

Everything here is for local use. Nothing in this folder ships in the image or
on PyPI.

| File | What it does |
|------|--------------|
| `docker-compose.yml` | sfmon, Prometheus and Grafana, bound to localhost only |
| `config.json` | Every job on a short schedule (every 1–15 minutes) |
| `prometheus.yml` | Scrapes sfmon every 15 seconds, `honor_labels: true` |
| `grafana/provisioning/` | Datasource (uid `local-prometheus`) and dashboard provider |
| `expand_dashboards.py` | Copies `../../grafana/*.json` into `grafana/dashboards/` with every row expanded |
| `apex/good` | A class and its test, deployed again and again |
| `apex/demo` | A slow batch (fills the flex queue), a failing batch, and a failing test |
| `apex/bad` | A class that doesn't compile, for failed deployments |
| `load.ps1` | Hourly batches, deployments and validations |
| `harden.ps1` | Fixes Security Health Check settings in steps, so the score trend moves |
| `screenshot.py` | Headless Edge or Chrome screenshot of a dashboard or one panel |

## Before you start

- Salesforce CLI (`sf`) with a Dev Hub authorized, and the
  [sfdmu](https://github.com/forcedotcom/SFDX-Data-Move-Utility) plugin.
- Docker Desktop.
- Python 3.11+ and PowerShell (Windows PowerShell 5.1 or `pwsh`).
- Edge or Chrome for screenshots, or set `BROWSER` to a Chromium binary.
- A machine that stays awake for the whole run. Turn off sleep on AC power
  first; the screen can still turn off.

## 1. Make the org

The org is built from the Helios sample project in
[sfdx-hardis-training](https://github.com/hardisgroupcom/sfdx-hardis-training),
which has enough metadata and data for the license, user and tech-debt panels.
Run these from PowerShell: under Git Bash the `sf` shim splits arguments that
contain spaces.

```powershell
git clone --depth 1 https://github.com/hardisgroupcom/sfdx-hardis-training
cd sfdx-hardis-training
sf org create scratch --definition-file config/project-scratch-def.json `
  --alias helios-soak --target-dev-hub <devhub> --duration-days 3 --wait 20
sf project deploy start --target-org helios-soak
sf org assign permset --name Helios_Delivery_Crew --target-org helios-soak
sf sfdmu run --sourceusername csvfile --targetusername helios-soak `
  --path scripts/data/HeliosBaseline --noprompt
```

Give the org a password and log in through the browser once. sfmon needs an
auth URL with a refresh token, and a scratch org's default login doesn't give
one:

```powershell
sf org generate password --target-org helios-soak
sf org display --target-org helios-soak          # note the instance URL
sf org login web --instance-url <instance-url> --alias helios-soak-web
```

Click **Allow** in the browser. Then:

```powershell
sf org display --target-org helios-soak-web --verbose --json
```

Copy `result.sfdxAuthUrl` into `sfmon.env` (start from `sfmon.env.example`).
That file is gitignored. Never commit it: the auth URL is a refresh token for
the org.

Deploy the load classes, `good` first because `demo`'s test uses it:

```powershell
cd <sfmon>/dev/soak/apex/good;  sf project deploy start --source-dir force-app --target-org helios-soak
cd ../demo;                     sf project deploy start --source-dir force-app --target-org helios-soak
```

Optional: add a second user with `sf org create user` so the login and
dormant-user panels have more than one row.

## 2. Start the stack

```powershell
cd <sfmon>/dev/soak
python expand_dashboards.py
docker compose up -d
```

Grafana is at <http://localhost:3000> (anonymous admin, localhost only) and
Prometheus at <http://localhost:9090>. sfmon pulls `mcarvin8/sfmon:latest`. To
test something else, set `SFMON_IMAGE`:

```powershell
$env:SFMON_IMAGE = 'mcarvin8/sfmon:4.3.1'   # or a local build tag
docker compose up -d
```

Dashboards are read at startup. After changing a dashboard in `../../grafana`,
run `expand_dashboards.py` again and `docker compose restart grafana`.

## 3. Put load on the org

```powershell
Start-Job { & "$using:PWD/load.ps1" -Org helios-soak -Hours 24 }
```

Each hour it queues batch jobs (30 of them every 6th hour, which fills the
flex queue), deploys `apex/good` one to three times, deploys `apex/bad` some
hours, and runs a validation every third hour, a third of which fail. It logs
to `load.log` and puts `QuoteRounding.cls` back the way it was when it stops.

For the Security Health Check trend, run `harden.ps1` once some baseline
scores are in. It changes org-wide security settings, so only point it at the
soak org:

```powershell
./harden.ps1 -Org helios-soak -IntervalMinutes 30
```

## 4. Screenshots

```powershell
python screenshot.py edqq6je4aevb4b --from now-24h --out shots/monitoring.png
python screenshot.py feya5pwtlxxc0d --panel 147 --from now-24h `
  --width 1060 --height 320 --out shots/health-check.png
```

Dashboard uids:

| Dashboard | uid |
|-----------|-----|
| Salesforce Monitoring | `edqq6je4aevb4b` |
| Salesforce Audit | `salesforce-auditing` |
| Tech Debt | `feya5pwtlxxc0d` |

`--var bulk_api=bulk_api2` sets a dashboard variable. `--crop TOP BOTTOM` trims
pixels off the image. Headless Chromium won't go narrower than about 500px.

## 5. Clean up

```powershell
docker compose down
sf org delete scratch --target-org helios-soak --no-prompt
```

## Things that will catch you out

- **Sleep.** If the machine sleeps, jobs stop and the graphs have a gap.
- **Unchanged deploys.** A scratch org tracks source, so deploying the same
  files again does nothing. `load.ps1` adds a `// run N` comment each time.
- **Queued batches.** Salesforce won't redeploy a class that has batch jobs
  queued. Wait for the queue to drain before changing `apex/demo`.
- **`sf project deploy validate`** needs `--source-dir`.
- **Scratch org limits.** A Dev Hub allows a few active scratch orgs and a
  few new ones a day. Delete the org when you're done.
- **Event Monitoring.** Scratch orgs don't have it, so panels built on event
  log files (logins by IP, report exports, large queries) stay empty.
