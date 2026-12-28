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
| `docker-compose.reports.yml` | Overlay that mounts the PMD and minimal-permission-set reports |
| `apex/sched`, `seed/` | Data and metadata for the tech-debt panels; `seed/make_reports.py` writes the report files |
| `docker-compose.jwt.yml` | Overlay that mounts `jwt/keys/server.key` for a JWT bearer flow soak |
| `reauth.ps1` | Ends sfmon's Salesforce session on a schedule and checks it re-authenticates |
| `keepawake.ps1` | Holds off idle sleep until a given time, for runs on a laptop |
| `check_panels.py` | Runs every dashboard panel's queries; lists empty panels, broken lines and series that stop early |
| `docker-compose.fleet.yml`, `config.fleet.json`, `sfmon.fleet.env.example` | One sfmon watching three orgs, for a fleet mode soak |

## Before you start

- Salesforce CLI (`sf`) with a Dev Hub authorized, and the
  [sfdmu](https://github.com/forcedotcom/SFDX-Data-Move-Utility) plugin.
- Docker Desktop.
- Python 3.11+ and PowerShell (Windows PowerShell 5.1 or `pwsh`).
- Edge or Chrome for screenshots, or set `BROWSER` to a Chromium binary.
- A machine that stays awake for the whole run, plugged in. Turn off sleep on
  AC power first; the screen can still turn off. `keepawake.ps1` doesn't help
  once a laptop is unplugged: on battery it went into standby mid-run anyway,
  leaving a 10-hour hole in the v5.0.0 fleet soak.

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
sf org auth show-sfdx-auth-url --target-org helios-soak-web --no-prompt
```

Copy the `force://...` URL into `sfmon.env` (start from `sfmon.env.example`).
That file is gitignored. Never commit it: the auth URL is a refresh token for
the org. Recent Salesforce CLI versions print `[REDACTED]` for `sfdxAuthUrl`
in `sf org display --verbose`, so that command no longer works for this.

Deploy the load classes, `good` first because `demo`'s test uses it:

```powershell
cd <sfmon>/dev/soak/apex/good;  sf project deploy start --source-dir force-app --target-org helios-soak
cd ../demo;                     sf project deploy start --source-dir force-app --target-org helios-soak
```

Optional: add a second user with `sf org create user` so the login and
dormant-user panels have more than one row.

Seed the tech-debt panels, which are empty in a new org:

```powershell
cd <sfmon>/dev/soak
sf apex run --file seed/groups.apex --target-org helios-soak            # empty queues and group
cd apex/sched; sf project deploy start --source-dir force-app --target-org helios-soak; cd ../..
sf apex run --file seed/schedule.apex --target-org helios-soak          # two scheduled jobs
```

`seed/meta` holds a report, a dashboard and an inactive workflow rule. Its
dashboard's `runningUser` is a placeholder: create a user (Salesforce licenses
run out after two users, so use `profileName=Standard Platform User`), put
its username in place of `RUNNING_USER`, deploy `seed/meta`, then set the user
`IsActive=false` so the dashboard counts as running under an inactive user.
For the permission set license panel, insert a `PermissionSetLicenseAssign`
or two for the admin.

The two file-fed jobs read report files, not the org:

```powershell
python seed/make_reports.py <helios>/force-app apex jwt/force-app
docker compose -f docker-compose.yml -f docker-compose.reports.yml up -d
```

`pmd-report.xml` from `make_reports.py` is a sample in PMD's format, not a
real scan. Use `pmd check ... -f xml` when Java is installed.

The dormant-user panels stay empty: they only count users created more than
`DORMANT_USER_DAYS` ago.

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
$env:SFMON_IMAGE = 'mcarvin8/sfmon:v4.3.1'  # release tags have a v; or a local build tag
docker compose up -d
```

Dashboards are read at startup. After changing a dashboard in `../../grafana`,
run `expand_dashboards.py` again and `docker compose restart grafana`.

## 3. Put load on the org

```powershell
Start-Process powershell -WindowStyle Hidden -ArgumentList '-File', "$PWD/load.ps1", '-Org', 'helios-soak', '-Hours', '24'
```

`Start-Process` rather than `Start-Job`: a job dies with the shell that
started it.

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

To start it later without waiting, delay it in its own process, and don't
redirect its output to `harden.log`: the script writes that file itself, and
the redirect holds it open so every log line fails.

```powershell
Start-Process powershell -WindowStyle Hidden -ArgumentList '-Command', "Start-Sleep 7200; & '$PWD/harden.ps1' -Org helios-soak -IntervalMinutes 30"
```

## 3a. JWT soak: login and re-authentication

To soak the JWT bearer flow instead of an auth URL, give sfmon its own user
and an External Client App. Keep everything under `jwt/` (gitignored):

1. Key and certificate. Under Git Bash, set `MSYS_NO_PATHCONV=1` or `-subj`
   becomes a Windows path:
   `openssl req -x509 -newkey rsa:2048 -nodes -days 30 -keyout jwt/keys/server.key -out jwt/keys/server.crt -subj "/CN=sfmon-soak"`
2. A `jwt/` SFDX project with ExternalClientApplication,
   ExtlClntAppOauthSettings (`Api, RefreshToken`), ExtlClntAppGlobalOauthSettings
   (the certificate inline), ExtlClntAppOauthConfigurablePolicies
   (`AdminApprovedPreAuthorized`) and an empty permission set. Scratch orgs
   refuse ConnectedApp metadata.
3. `sf org create user --target-org helios-soak "username=sfmon-jwt-N@example.com" "profileName=System Administrator"`,
   deploy, then retrieve `ExtlClntAppGlobalOauthSettings` to read the
   generated `consumerKey`.
4. Pre-authorize: insert `SetupEntityAccess` (ParentId = permission set Id,
   SetupEntityId = the tooling `ExternalClientApplication` Id) and assign the
   permission set to the user.
5. `sfmon.env` gets `SALESFORCE_JWT_CLIENT_ID`, `SALESFORCE_JWT_USERNAME`,
   `SALESFORCE_JWT_LOGIN_URL` (the org's instance URL) and
   `SALESFORCE_JWT_KEY_FILE=/run/secrets/sfmon.key`, and no
   `SALESFORCE_AUTH_URL`. Start with the overlay that mounts the key:

```powershell
docker compose -f docker-compose.yml -f docker-compose.jwt.yml up -d
```

API sessions slide with activity, and sfmon polls every minute, so its
session never expires by itself. `reauth.ps1` ends it on purpose every two
hours or so (deletes the user's `AuthSession` rows), then checks that sfmon
logged `Re-authenticated to org`, opened a new session, and that every job is
succeeding again. Each cycle writes PASS or FAIL to `reauth.log`, or SKIP
when there was no session to end because sfmon's had already expired on its
own (after the machine slept, for example):

```powershell
Start-Process powershell -WindowStyle Hidden -ArgumentList '-File', "$PWD/reauth.ps1", '-Org', 'helios-soak', '-User', 'sfmon-jwt-N@example.com', '-Hours', '24'
```

Use `Start-Process`, not `Start-Job`, when the shell that starts it won't stay
open: a job dies with its shell.

## 3b. Fleet soak: several orgs in one container

One sfmon watches three orgs, named in `config.fleet.json`:

| Org | What it is | Login |
|-----|------------|-------|
| `devhub` | Your Dev Hub, with real data | JWT, as a read-only integration user |
| `scratch` | The soak scratch org from step 1, with the load on it | Auth URL |
| `late` | The same scratch org, as a second user | JWT, not pre-authorized when the stack starts |

It checks that orgs don't affect each other (one org's expired session, failed
login or `clear()` leaves the others alone), that both login flows work side
by side, and that an org that can't log in at startup connects once it can.
`org_overrides` turns off `geolocation` and `get_deployment_status` for
`devhub`: a read-only user can't run them (see "Permissions for the
monitoring user" in [docs/ENVIRONMENT.md](../../docs/ENVIRONMENT.md)).

1. **`devhub`.** In the Dev Hub, create the integration user and the
   read-only permission set from that docs section, and an External Client
   App as in 3a with its own key under `jwt/devhub/`. Pre-authorize the user.
   A Developer Edition org logs in at `https://login.salesforce.com`.
2. **`scratch`.** Make the org as in step 1 and put its auth URL in
   `SALESFORCE_AUTH_URL_SCRATCH`.
3. **`late`.** In the scratch org, set up 3a's app and key (`jwt/keys/`) for a
   second user, `sfmon-late-N@example.com`, and link the permission set to
   the app, but don't assign it to the user yet.
4. Copy `sfmon.fleet.env.example` to `sfmon.fleet.env` (gitignored), fill it
   in, and start the stack with the fleet overlay. Add the reports overlay too
   if you made the report files.

```powershell
docker compose -f docker-compose.yml -f docker-compose.fleet.yml up -d
```

At startup sfmon logs `Failed to connect to org 'late'`, and **Orgs Not
Connected** on the Job Health row shows 1 while `devhub` and `scratch` run.
About an hour in, assign the permission set to the `late` user. Within
`ORG_RETRY_MINUTES` (5 in the overlay) sfmon logs `Connected to org 'late'
... after an earlier failed login`, and `late`'s panels start to fill.

Run `load.ps1` against the scratch org only. Run `reauth.ps1` with one
`-Target` per JWT org, `cli-alias|username|sfmon-org`, and it takes them in
turn:

```powershell
Start-Process powershell -WindowStyle Hidden -ArgumentList '-File', "$PWD/reauth.ps1", '-Target', 'devhub-alias|sfmon-int-N@example.com|devhub,soak-alias|sfmon-late-N@example.com|late', '-Hours', '24'
```

Each cycle also fails unless the other orgs stayed healthy: no re-auth of
their own and every job still succeeding. Leave `scratch` out: its auth URL
belongs to the admin user the CLI is logged in as, and ending that user's
sessions ends the script's own.

Two orgs share the scratch org's API limit, and the Dev Hub has its own daily
limit (15,000 calls in a Developer Edition). Watch
`sfmon_org_limit_usage_percent{limit_name="DailyApiRequests"}` for each org
early in the run.

## 3c. Check the dashboards

```powershell
python check_panels.py --from 24h               # every panel, default variable values
python check_panels.py --from 24h --all-options # every option of each custom variable
python check_panels.py --from 24h --per-org     # fleet: all orgs, then each org on its own
```

It runs each panel's queries against Prometheus and lists panels with no data
in the window, time series panels whose lines break (a series that stops
and comes back), and time series panels with a series that stops early while
the query's other series carry on (how a metric that's no longer exported
shows up: in the v4.5.0 fleet soak, `DailyApiRequests` stopped while the other
limits kept going). Then each job's current `sfmon_job_success`. The dashboards'
Org dropdown is set to All; `--per-org` checks every dashboard again for each
org, so you can see which org a panel is empty for.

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

`--var bulk_api=bulk_api2` sets a dashboard variable; repeat it to pick orgs,
e.g. `--var org=devhub --var org=scratch`. `--crop TOP BOTTOM` trims
pixels off the image. Headless Chromium won't go narrower than about 500px.

## 5. Clean up

```powershell
docker compose down
sf org delete scratch --target-org helios-soak --no-prompt
```

After a fleet soak, also deactivate the Dev Hub integration user and delete
its permission set, permission set license assignment and External Client App.

## Things that will catch you out

- **Sleep.** If the machine sleeps, everything stops (Docker too) and the
  graphs have a gap. "Never sleep" in Power settings covers AC power only: a
  laptop unplugged mid-run goes into Modern Standby on battery. Keep it
  plugged in, and run `keepawake.ps1` to hold off idle sleep until the run
  ends (`-Until 2026-12-21T09:55:00`; write the time with a `T`, because
  `Start-Process` splits arguments at spaces). Closing the lid still sleeps.
  After a sleep, sfmon's session has usually expired; it logs in again on its
  own, and `reauth.log` notes it as a natural expiry. Check results over the
  part of the run after the gap, e.g. `check_panels.py --from 12h`.
- **Unchanged deploys.** A scratch org tracks source, so deploying the same
  files again does nothing. `load.ps1` adds a `// run N` comment each time.
- **Queued batches.** Salesforce won't redeploy a class that has batch jobs
  queued. Wait for the queue to drain before changing `apex/demo`.
- **`sf project deploy validate`** needs `--source-dir`.
- **Scratch org limits.** A Dev Hub allows a few active scratch orgs and a
  few new ones a day. Delete the org when you're done.
- **Event Monitoring.** Scratch orgs don't have it, so panels built on event
  log files (logins by IP, report exports, large queries) stay empty.
