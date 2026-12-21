# SFMon environment variables

## Required

Set **one** of these per org: an auth URL, or the JWT bearer variables. If `SALESFORCE_JWT_CLIENT_ID` is set, SFMon uses JWT and ignores `SALESFORCE_AUTH_URL`.

| Variable | Description |
|----------|-------------|
| `SALESFORCE_AUTH_URL` | SFDX auth URL (`sf org auth show-sfdx-auth-url --target-org my-org --json > authFile.json`). Format: `force://PlatformCLI::...`. |
| `SALESFORCE_JWT_CLIENT_ID` | Consumer key of the External Client App (or Connected App) that holds your certificate. Setting it switches the org to the JWT bearer flow. |
| `SALESFORCE_JWT_USERNAME` | Username of the monitoring user. |
| `SALESFORCE_JWT_KEY` | PEM private key matching the app's certificate. It can be multi-line, or one line with literal `\n` between lines. |
| `SALESFORCE_JWT_KEY_FILE` | Path to the PEM private key, e.g. a mounted Kubernetes secret. Used instead of `SALESFORCE_JWT_KEY` when both are set. |
| `SALESFORCE_JWT_LOGIN_URL` | Optional. Where the token request goes. Default `https://login.salesforce.com`. Use `https://test.salesforce.com` for sandboxes, or the org's My Domain URL. |
| `SALESFORCE_JWT_AUDIENCE` | Optional. Overrides the JWT `aud` claim. By default it's `https://test.salesforce.com` for sandbox and scratch org login URLs and `https://login.salesforce.com` for everything else, which is what Salesforce expects. |

In fleet mode every variable gets the org suffix (`SALESFORCE_JWT_CLIENT_ID_PROD`, `SALESFORCE_JWT_KEY_FILE_PROD`, ...), so orgs can use different flows in the same container. See below.

### Salesforce authentication

**Refresh token flow (`SALESFORCE_AUTH_URL`).** The URL contains a refresh token, which SFMon exchanges for an access token when it connects. It's the quickest setup, but the token comes from an interactive `sf org login web`, and it stops working if someone revokes it, if the app's refresh token policy expires it, or if the user's session settings change.

**JWT bearer flow (`SALESFORCE_JWT_*`).** SFMon signs a short-lived JWT with your private key and exchanges it for an access token. Nobody has to log in through a browser, there's no refresh token to revoke, and you rotate the credential by uploading a new certificate. It's the usual choice for unattended server-to-server access, and many teams already use it for CI (`sf org login jwt`), so you can reuse that app.

With either flow, SFMon logs in again when a session expires. With AWS Secrets Manager enabled it fetches the secret again on every login.

#### Setting up JWT

1. Generate a key and a self-signed certificate:

   ```bash
   openssl req -x509 -newkey rsa:2048 -nodes -days 730 \
     -keyout server.key -out server.crt -subj "/CN=sfmon"
   ```

2. In Setup, create an **External Client App** (new orgs can no longer create Connected Apps; an existing Connected App works too). Enable OAuth with two scopes: **Manage user data via APIs (`api`)** and **Perform requests at any time (`refresh_token`, `offline_access`)**. Then turn on **JWT Bearer Flow** and upload `server.crt`. The JWT bearer flow never uses a refresh token, but Salesforce refuses the token request without that scope.
3. Under the app's OAuth policies, set **Permitted Users** to *Admin approved users are pre-authorized*, then give the monitoring user access through a permission set or profile assigned to the app. If you skip this, the token request fails with `user is not admin approved to access this app`.
4. Copy the app's **consumer key** into `SALESFORCE_JWT_CLIENT_ID`. Store `server.key` as a secret and pass it in as `SALESFORCE_JWT_KEY` or `SALESFORCE_JWT_KEY_FILE`.

```bash
docker run -d --name sfmon -p 9001:9001 \
  -e SALESFORCE_JWT_CLIENT_ID="3MVG9..." \
  -e SALESFORCE_JWT_USERNAME="sfmon@example.com" \
  -e SALESFORCE_JWT_KEY_FILE=/run/secrets/sfmon.key \
  -v /host/path/server.key:/run/secrets/sfmon.key:ro \
  -e ORG_NAME="production" \
  mcarvin8/sfmon:latest
```

Common errors are logged with Salesforce's response: `audience is invalid` means `SALESFORCE_JWT_LOGIN_URL` or `SALESFORCE_JWT_AUDIENCE` points at the wrong environment (production vs. sandbox), `invalid_client_id` means the consumer key is wrong or the app hasn't finished propagating (this can take a few minutes after you create it), and `refresh_token scope is required and the connected app should be installed and preauthorized` means the app is missing the `refresh_token, offline_access` scope or the user isn't pre-authorized for it.

#### Permissions for the monitoring user

SFMon only reads, so it can run as a read-only API user. A tested setup:

- License **Salesforce Integration**, profile **Minimum Access - API Only Integrations**, and the **Salesforce API Integration** permission set license.
- A permission set with these system permissions (API names, as in permission set metadata): `ApiEnabled`, `ViewSetup`, `ViewRoles`, `ViewAllData`, `ViewAllUsers`, `ViewEventLogFiles` and `ViewHealthCheck`. Salesforce makes `ViewAllData` depend on `ViewDataLeakageEvents`, `ViewPlatformEvents`, `ViewPublicDashboards` and `ViewPublicReports`, and `ViewSetup` on `ViewRoles`, so those come along.

Two default jobs need more than that, and both permissions allow changes to the org:

| Job | Fails with | Needs |
| --- | --- | --- |
| `geolocation` | `Didn't understand relationship 'LoginGeo'` | `ManageUsers`, which brings a dozen user-admin permissions with it |
| `get_deployment_status` | `sObject type 'DeployRequest' is not supported` | `ModifyMetadata` (Modify Metadata Through Metadata API Functions) |

Either grant them, or set those jobs to `"disabled"` under `schedules` (see [CONFIGURATION.md](CONFIGURATION.md)) and keep the user read-only. In a test against a Developer Edition org with those two disabled, the other 39 jobs in the soak test configuration all ran as this user.

## Optional — runtime

| Variable | Default | Description |
|----------|---------|-------------|
| `METRICS_PORT` | `9001` | Prometheus scrape port inside the container |
| `METRICS_TLS_CERT_FILE` | unset | PEM server certificate (chain). Serves the metrics endpoint over HTTPS. See [below](#optional--metrics-endpoint-tls). |
| `METRICS_TLS_KEY_FILE` | unset | PEM private key for that certificate. Not needed if the key is in the cert file. |
| `METRICS_TLS_CLIENT_CA_FILE` | unset | PEM CA bundle. Requires every scraper to present a client certificate from this CA (mTLS). |
| `CONFIG_FILE_PATH` | `/app/sfmon/config.json` | JSON config path (optional; mount file + set path if needed). Default only exists inside the Docker image — pip installs (`sfmon` console script) must set this explicitly, e.g. `/etc/sfmon/config.json` |
| `QUERY_TIMEOUT_SECONDS` | `30` | SOQL query timeout |
| `REQUESTS_TIMEOUT_SECONDS` | `300` | HTTP timeout (Event Log, Trust API, etc.) |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `ORG_NAME` | `""` | Value injected as the `org` label on **every** Prometheus metric. Set this to a human-readable identifier for your Salesforce org (e.g. `production`, `sandbox-uat`) so you can filter or aggregate across multiple SFMon instances in the same Prometheus/Grafana setup. If unset, the label is present but empty. **Ignored in fleet mode** — org names there come from `config.json`'s `orgs` list instead. |
| `ORG_RETRY_MINUTES` | `5` | Minutes between login attempts for an org whose login failed at startup (fleet mode; a single org that can't log in stops SFMon instead). Its jobs start once a login works. |
| `SCHEDULER_MAX_WORKERS` | `min(orgs * 2, 20)` | Size of the APScheduler thread pool. Raise this if you run many orgs and see jobs queueing behind each other at shared cron ticks. |

## Optional — metrics endpoint TLS

By default `/metrics` is plain HTTP. Some metrics carry personal data (`sfmon_dormant_users` and `sfmon_dormant_portal_users` have `username` and `email` labels; `sfmon_forbidden_profile_users` and `sfmon_hourly_large_queries` name users), so encrypt the endpoint when scrapes cross a network you don't control, or when your security review asks for encryption in transit.

- **HTTPS:** set `METRICS_TLS_CERT_FILE` and `METRICS_TLS_KEY_FILE`. Scrapes are encrypted, and Prometheus can verify it's talking to SFMon. Anyone who can reach the port can still read the metrics.
- **mTLS:** also set `METRICS_TLS_CLIENT_CA_FILE`. SFMon then refuses any connection without a client certificate signed by that CA, so only your scrapers can read the metrics.

Plain HTTP is refused once TLS is on. A missing or invalid file, or a CA or key without a certificate, stops SFMon at startup with an error naming the variable, rather than falling back to plain HTTP.

```bash
docker run -d --name sfmon -p 9001:9001 \
  -e SALESFORCE_AUTH_URL="force://..." \
  -e METRICS_TLS_CERT_FILE=/tls/tls.crt \
  -e METRICS_TLS_KEY_FILE=/tls/tls.key \
  -e METRICS_TLS_CLIENT_CA_FILE=/tls/client-ca.crt \
  -v /host/path/tls:/tls:ro \
  mcarvin8/sfmon:latest
```

```yaml
# prometheus.yml
scrape_configs:
  - job_name: sfmon
    honor_labels: true # keep SFMon's own job and org labels
    scheme: https
    tls_config:
      ca_file: /etc/prometheus/sfmon-ca.crt       # CA that signed SFMon's certificate
      cert_file: /etc/prometheus/sfmon-client.crt # mTLS only
      key_file: /etc/prometheus/sfmon-client.key  # mTLS only
      # server_name: sfmon.monitoring.svc         # if the target address isn't in the cert
    static_configs:
      - targets: ["<host>:9001"]
```

Notes:
- The certificate is loaded once at startup. After rotating it (e.g. cert-manager renewing a Kubernetes secret), restart SFMon or roll the pod to serve the new one.
- The Docker `HEALTHCHECK` follows these variables: it checks HTTPS without verifying the certificate, and under mTLS, where it has no client certificate, it only checks that the port accepts connections.
- Not needed when a service mesh (Istio, Linkerd) already encrypts pod-to-pod traffic, when Prometheus scrapes over localhost or from a sidecar, or with OTLP push, where the exporter's `https://` endpoint covers transport.

## Optional — secrets backend

By default, auth URLs come straight from the environment (`SALESFORCE_AUTH_URL` / `SALESFORCE_AUTH_URL_<NAME>`). Setting `SECRETS_BACKEND` fetches them from a secrets manager instead, using the same name as the secret identifier — so switching backends doesn't change how orgs are named anywhere else (fleet mode, `config.json`, logs).

JWT private keys work the same way: with a backend set, `SALESFORCE_JWT_KEY` / `SALESFORCE_JWT_KEY_<NAME>` is read from it (with the same prefix), unless `SALESFORCE_JWT_KEY_FILE` is set. `SALESFORCE_JWT_CLIENT_ID` and `SALESFORCE_JWT_USERNAME` aren't secret and always come from the environment.

| Variable | Default | Description |
|----------|---------|-------------|
| `SECRETS_BACKEND` | unset | Set to `aws` to fetch auth URLs from AWS Secrets Manager instead of the environment. Any other non-empty value fails fast with a clear error rather than silently falling back to the environment. |
| `AWS_SECRETS_PREFIX` | `""` | Prepended to the secret name looked up in AWS Secrets Manager, e.g. `sfmon/` turns `SALESFORCE_AUTH_URL_PROD` into `sfmon/SALESFORCE_AUTH_URL_PROD`. Only used when `SECRETS_BACKEND=aws`. |

**AWS Secrets Manager (`SECRETS_BACKEND=aws`):**
- Requires the `boto3` package. The Docker image includes it by default; pip installs need `pip install "sfmon[aws]"`. If it's missing, SFMon raises a clear error naming the fix instead of an opaque `ModuleNotFoundError`.
- Store the secret's value as a **SecretString** — the raw SFDX auth URL (`force://...`) or PEM key, not JSON. Binary secrets aren't supported.
- Region and credentials come from boto3's standard resolution chain (`AWS_REGION`/`AWS_DEFAULT_REGION`, an IAM role, `~/.aws/credentials`, etc.) — no SFMon-specific wiring.
- Minimum IAM permission: `secretsmanager:GetSecretValue` on the secret(s) SFMon reads.
- Secrets are fetched fresh on every connect/reconnect (startup and the session-expiry retry path in `query.py`), not cached across the process lifetime — so rotating a secret takes effect on the next reauthentication without a restart.

## Optional — OTLP push

Metrics and logs are always available the same way as before: metrics on `/metrics` (Prometheus scrape format), logs as JSON lines on stdout. Setting `OTEL_EXPORTER_OTLP_ENDPOINT` additionally **pushes** both to an OTLP-compatible collector or backend (Datadog, Honeycomb, Grafana Alloy, an OTel Collector, ...) — useful when you don't want to run a Prometheus scrape target, or your log pipeline ingests OTLP directly instead of tailing container stdout. Leaving it unset keeps today's behavior exactly as-is.

| Variable | Default | Description |
|----------|---------|-------------|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | unset | Base URL of an OTLP/HTTP collector, e.g. `http://otel-collector:4318`. When set, metrics push on a periodic interval (default 60s) in addition to being scrapeable, and log records push in addition to stdout. |

Standard OTel SDK environment variables (`OTEL_EXPORTER_OTLP_HEADERS` for auth, `OTEL_METRIC_EXPORT_INTERVAL` to change the push interval, `OTEL_EXPORTER_OTLP_TIMEOUT`, etc.) are read automatically by the underlying SDK — no SFMon-specific wiring needed for those. See the [OpenTelemetry SDK environment variable spec](https://opentelemetry.io/docs/specs/otel/configuration/sdk-environment-variables/) for the full list.

The structured `event` payload on log records (see [logger.py](../src/sfmon/logger.py)) survives as a nested log attribute over OTLP — unlike Prometheus metric labels, OTLP log attributes support nested values, so no data is lost in the push path.

## Fleet mode — monitoring multiple orgs from one container

Add an `orgs` array to `config.json` to monitor several Salesforce orgs from a single SFMon container instead of running one container per org:

```json
{
  "orgs": ["prod", "sandbox-uat"],
  "schedules": { "monitor_salesforce_limits": "*/5" },
  "org_overrides": {
    "sandbox-uat": {
      "schedules": { "monitor_salesforce_limits": "*/15" }
    }
  }
}
```

Each name in `orgs` resolves to a `SALESFORCE_AUTH_URL_<NAME>` environment variable (uppercased, non-alphanumeric characters replaced with `_`) — e.g. `"prod"` → `SALESFORCE_AUTH_URL_PROD`, `"sandbox-uat"` → `SALESFORCE_AUTH_URL_SANDBOX_UAT`. For JWT, use the suffixed `SALESFORCE_JWT_*_<NAME>` variables instead; each org picks its own flow. Every metric is labeled `org="prod"` / `org="sandbox-uat"` accordingly. `org_overrides` is optional and lets one org's schedule diverge from the fleet-wide `schedules` block. An org whose credentials fail to authenticate is logged and skipped at startup — it doesn't block the rest of the fleet. See [CONFIGURATION.md](CONFIGURATION.md) for the full schedule format.

Omitting `orgs` (or leaving it empty) keeps today's single-org behavior unchanged, driven by `SALESFORCE_AUTH_URL` and `ORG_NAME`.

The shipped Grafana dashboards have an **Org** dropdown, filled from the `org` label. Pick one org, several, or All (the default). Panels that break values down (licenses, limits, Apex jobs, tables) show a series or column per org. Totals and averages, such as login counts and deployment times, are combined across the selected orgs. The Apex execution-time panels and the Trust incident panels always combine the selected orgs; pick one org to see them for that org alone. The dropdown also works for several single-org containers that each set `ORG_NAME` and share one Prometheus.

## Optional — compliance

| Variable | Description |
|----------|-------------|
| `INTEGRATION_USER_NAMES` | Comma-separated names → categorized as integration users in audit metrics |
| `FORBIDDEN_PROD_PROFILES` | Comma-separated profile names that should not be active in prod |
| `LARGE_QUERY_THRESHOLD` | Row count threshold for “large query” alerts (default `10000`) |

## Optional — tech debt thresholds

| Variable | Default |
|----------|---------|
| `DORMANT_USER_DAYS` | `90` |
| `DEPRECATED_API_VERSION` | `50` |
| `PERMSET_LIMITED_USERS_THRESHOLD` | `10` |
| `PROFILE_UNDER_USERS_THRESHOLD` | `5` |
| `APEX_CHARACTER_LIMIT` | `6000000` |

## PMD and minimal permission sets (optional)

These collectors use **files on disk** inside the container and are **not scheduled by default**. Enable **`monitor_pmd_code_smells`** and **`monitor_minimal_perm_sets`** under **`schedules`** in **`config.json`** (non-empty `schedules`); see **[CONFIGURATION.md](CONFIGURATION.md#opt-in-only--file-based-reports-no-default-schedule)**.

The files are **not** included in the **published** Docker image: **`.dockerignore`** omits **`apexruleset.xml`**, **`pmd-report.xml`**, and **`minimal-perm-sets.json`** under **`src/sfmon/tech_debt/`**. Generate them in **your** repo using CI (see **[Refreshing reports in CI](#refreshing-reports-in-ci)** below), then **mount** them or **rebuild a private image** after removing those lines from **`.dockerignore`**.

| Variable | Required | Description |
|----------|----------|-------------|
| `PMD_RULESET_PATH` | Yes, for PMD metrics | Absolute path inside the container to your Apex ruleset XML. If unset or missing, **`monitor_pmd_code_smells`** exits quietly (DEBUG only). |

**Fixed paths in code**

| Collector | File | Path inside container |
|-----------|------|------------------------|
| PMD | Report XML | **`/app/sfmon/tech_debt/pmd-report.xml`** |
| Minimal permission sets | JSON | **`/app/sfmon/tech_debt/minimal-perm-sets.json`** |

These paths aren't a configurable constant — both collectors resolve them at runtime relative to their own module file (`tech_debt/pmd.py`'s and `tech_debt/permissions.py`'s own directory). In the Docker image that directory is `/app/sfmon/tech_debt/`, matching the table above. **pip installs** resolve this to wherever `pip` put the package — typically `<venv>/lib/pythonX.Y/site-packages/sfmon/tech_debt/` — so you'd need to drop the report files directly into site-packages, which isn't a normal workflow. These two file-based collectors are effectively Docker/container-only; pip installs are better suited to the other collectors that only need `SALESFORCE_AUTH_URL` and env vars.

### Refreshing reports in CI

The GitHub Actions workflow [`.github/workflows/update-local-reports.yml`](../.github/workflows/update-local-reports.yml) retrieves with **`manifest/package.xml`** (override with the `workflow_dispatch` input **`manifest_path`**), runs PMD on **`force-app/main/default/classes`** and **`triggers`**, runs **`scripts/determine_minimal_perm_sets.py`**, and commits **`src/sfmon/tech_debt/pmd-report.xml`** and **`minimal-perm-sets.json`**. You must commit **`src/sfmon/tech_debt/apexruleset.xml`** yourself (ruleset is not generated).

| | |
|--|--|
| **Auth URL** | Repository secret **`SALESFORCE_AUTH_URL`** |
| **Git push** | `GITHUB_TOKEN` (**`permissions: contents: write`**) |
| **Schedule** | `workflow_dispatch`; uncomment the `schedule` block for a weekly `cron` |

For GitHub branch-protection bypass or PAT substitution, see comments in the workflow file.

**Other CI systems** (GitLab CI, etc.): port the same steps — Salesforce CLI + Java 17, `sf org login sfdx-url`, `sf project retrieve start`, PMD, the perm-set script — and push the two report files with a token that has write access to the repository (for GitLab, a project access token with **`write_repository`**).

**Operational loop**

1. Run **CI** in the repo you deploy from so refreshed reports land on the default branch (or copy artifacts out).
2. **Redeploy without rebuilding** the app image: update volumes/ConfigMaps (or host bind mounts) with the new files, then roll the Pod so it picks up changes. Set **`PMD_RULESET_PATH`** to the mounted ruleset path (for example **`/app/sfmon/config/apexruleset.xml`**).
3. **Or** rebuild and redeploy your **own** image from source that includes those files (fork removes the tech_debt file entries from **`.dockerignore`** so `COPY src/sfmon/` embeds them).

**Docker example** — published image + bind mounts:

```bash
docker run -d --name sfmon -p 9001:9001 \
  -e SALESFORCE_AUTH_URL="force://..." \
  -e ORG_NAME="production" \
  -e PMD_RULESET_PATH=/app/sfmon/config/apexruleset.xml \
  -v /host/path/apexruleset.xml:/app/sfmon/config/apexruleset.xml:ro \
  -v /host/path/pmd-report.xml:/app/sfmon/tech_debt/pmd-report.xml:ro \
  -v /host/path/minimal-perm-sets.json:/app/sfmon/tech_debt/minimal-perm-sets.json:ro \
  mcarvin8/sfmon:latest
```

Very large reports may exceed **Kubernetes ConfigMap** size limits; use a **Secret**, **PVC**, **CSI**, or an **initContainer** that fetches from object storage if needed.

## Optional — performance

| Variable | Default |
|----------|---------|
| `LONG_RUNNING_APEX_MS` | `5000` |
| `VERY_LONG_RUNNING_APEX_MS` | `10000` |

## Optional — geolocation

| Variable | Default |
|----------|---------|
| `GEOLOCATION_CHUNK_SIZE` | `100` |
| `GEOLOCATION_LOOKBACK_HOURS` | `1` |

## Optional — external API

| Variable | Default |
|----------|---------|
| `SALESFORCE_STATUS_API_URL` | `https://api.status.salesforce.com` |

## Optional — Slack alerting

Threshold/compliance breaches can optionally post to a Slack channel via an [incoming webhook](https://api.slack.com/messaging/webhooks). Alerts are edge-triggered: a Slack message fires when an alert item first appears ("opened") and again when it disappears ("resolved"), never on every scheduler tick while it stays active. State is cached to disk per `(org, category)` so this dedup works across restarts and `--once` CI-cron invocations, not just within one long-lived process. Leaving `SLACK_WEBHOOK_URL` unset disables alerting entirely — no cache reads/writes, no HTTP calls.

| Variable | Default | Description |
|----------|---------|-------------|
| `SLACK_WEBHOOK_URL` | unset | Slack incoming webhook URL. Unset = alerting disabled. |
| `SLACK_ALERT_CACHE_DIR` | `./sfmon_alert_cache` | Directory for the on-disk alert state cache (one JSON file per org/category). Relative paths resolve against the current working directory. Mount a persistent volume here if you want `--once`/cron runs to dedup across invocations; an ephemeral/ container-local path just means the first alert after every restart re-fires once. |
| `LIMIT_ALERT_THRESHOLD_PERCENT` | `80` | Usage percentage at/above which a Salesforce limit (from `monitor_salesforce_limits`) triggers a Slack alert. Limits at 95%+ are flagged `critical`, otherwise `warning`. |
| `LICENSE_ALERT_THRESHOLD_PERCENT` | `90` | Usage percentage at/above which a user, permission set, or usage-based entitlement license (from `get_salesforce_licenses`) triggers a Slack alert. 95%+ is `critical`. Default is higher than the limits threshold since license usage typically runs close to the purchased seat count by design. |
| `APEX_CHARACTER_ALERT_THRESHOLD_PERCENT` | `80` | Usage percentage of `APEX_CHARACTER_LIMIT` (from `apex_used_limits_monitoring`) at/above which a Slack alert triggers. 95%+ is `critical`. Lower default than the license threshold since this is a hard compile-time wall — deployments start failing at 100%, so earlier warning matters more than noise. |
| `FLEX_QUEUE_LIMIT` | `100` | Max jobs the Apex Flex Queue can hold at once (from `monitor_apex_flex_queue`). Fixed Salesforce platform constant — not exposed via SOQL or `/limits`, so this is a hardcoded default like `APEX_CHARACTER_LIMIT`, not a live lookup. |
| `FLEX_QUEUE_ALERT_THRESHOLD_PERCENT` | `80` | Usage percentage of `FLEX_QUEUE_LIMIT` at/above which a Slack alert triggers. Depth at/above the limit itself (100%) is `critical` — that's the actual hard cap where new jobs get rejected, not just an early-warning tier. |

Currently wired into `monitor_salesforce_limits` (governor limit breaches), `get_salesforce_incidents` (active Salesforce Trust API incidents on your org's pod), `get_salesforce_licenses` (license seat usage), `apex_used_limits_monitoring` (org-wide Apex character limit), and `monitor_apex_flex_queue` (flex queue depth); the underlying `sync_alerts()` API in [`slack_notify.py`](../src/sfmon/slack_notify.py) is generic and intended to be reused by other collectors over time.
