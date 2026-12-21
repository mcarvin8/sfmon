# Monitoring multiple orgs

Two ways to monitor more than one org. Both label every metric with `org` so a single Prometheus-compatible backend can scrape and filter/aggregate across orgs in PromQL.

# Fleet mode (one container, several orgs)

Add an `orgs` array to `config.json` and the same container polls every org on its own schedule:

```json
{
  "orgs": ["prod", "sandbox-uat"],
  "schedules": { "monitor_salesforce_limits": "*/5" },
  "org_overrides": {
    "sandbox-uat": { "schedules": { "monitor_salesforce_limits": "*/15" } }
  }
}
```

Each name resolves to a `SALESFORCE_AUTH_URL_<NAME>` env var (uppercased, non-alphanumerics → `_`):

```bash
docker run -d \
  --name sfmon \
  -p 9001:9001 \
  -v /host/path/config.json:/app/sfmon/config.json \
  -e SALESFORCE_AUTH_URL_PROD="force://PlatformCLI::...@prod.my.salesforce.com" \
  -e SALESFORCE_AUTH_URL_SANDBOX_UAT="force://PlatformCLI::...@sandbox-uat.my.salesforce.com" \
  mcarvin8/sfmon:latest
```

An org can use the JWT bearer flow instead by setting its suffixed `SALESFORCE_JWT_*` variables, e.g. `SALESFORCE_JWT_CLIENT_ID_PROD`, `SALESFORCE_JWT_USERNAME_PROD` and `SALESFORCE_JWT_KEY_FILE_PROD` ([details](ENVIRONMENT.md#setting-up-jwt)). Each org picks its own flow.

`org_overrides` is optional and lets one org diverge from the fleet-wide `schedules`. An org whose credentials fail to authenticate at startup doesn't block the rest of the fleet: it's logged, reported as `sfmon_org_connected 0`, and retried every `ORG_RETRY_MINUTES` (default 5) until a login works, then its jobs start. `ORG_NAME` is ignored once `orgs` is set. See **[docs/CONFIGURATION.md](CONFIGURATION.md#fleet-mode--multiple-orgs)** · template **`config.example.fleet.json`**.

# One container per org (alternate)

Run a separate container per org, each with a distinct `ORG_NAME` and `SALESFORCE_AUTH_URL`:

```yaml
# prometheus.yml
scrape_configs:
  - job_name: sfmon
    honor_labels: true # keep SFMon's own job and org labels
    static_configs:
      - targets: ["sfmon-prod:9001"]
      - targets: ["sfmon-uat:9001"]
```

Each container already labels its metrics with its own `ORG_NAME`, so the scrape config doesn't need to add an `org` label. Setting one there as well conflicts with SFMon's: Prometheus keeps the target label and renames SFMon's to `exported_org`, unless `honor_labels` is on.

Prefer this when you want full process/resource isolation per org (independent restarts, separate resource limits) rather than a shared scheduler.
