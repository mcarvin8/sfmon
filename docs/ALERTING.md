# Alerting

Because metrics live in Prometheus, alerts are just PromQL rules — same toolchain as the rest of your stack:

```promql
# Daily API limit over 80 % consumed
sfmon_org_limit_usage_percent{limit_name="DailyApiRequests"} > 80

# Fewer than 1,000 daily API requests left
sfmon_org_limit_max{limit_name="DailyApiRequests"} - sfmon_org_limit_used{limit_name="DailyApiRequests"} < 1000

# Active Trust incident on the pod an org runs on
sfmon_trust_incidents == 1

# User license saturation
sfmon_user_license_usage_percent{license_name="Salesforce"} > 90
```

Route these through Alertmanager with the same receivers (PagerDuty, Slack, etc.) you use for every other service.

# Alerting on SFMon itself

Every job run also records metrics about the run, labelled with `job` (the job id used in `config.json`) and `org`:

| Metric | Meaning |
|--------|---------|
| `sfmon_job_success` | `1` if the last run finished with no exception and no failed queries, else `0` |
| `sfmon_job_last_success_timestamp_seconds` | Unix time of the last successful run (absent until the first one) |
| `sfmon_job_last_run_timestamp_seconds` | Unix time the last run finished, successful or not |
| `sfmon_job_duration_seconds` | How long the last run took |
| `sfmon_job_query_errors` | Salesforce queries that failed during the last run |

These are labelled with `org` only:

| Metric | Meaning |
|--------|---------|
| `sfmon_org_connected` | `1` if SFMon is logged in to the org, `0` if its login failed. An org that fails to log in at startup is retried every `ORG_RETRY_MINUTES` (default 5); its jobs start once a login works. |
| `sfmon_org_reauthentications` | Logins since SFMon started because the org's session expired or was revoked |
| `sfmon_org_login_failures` | Failed logins since SFMon started: at startup, on retry or on re-authentication |
| `sfmon_org_last_login_timestamp_seconds` | Unix time of the last successful login |

`sfmon_org_info` is always `1` and has an `instance_url` label holding the org's URL, such as `https://acme.my.salesforce.com`. SFMon sets it at every login. The dashboards join on it to make record links that open in the right org.

SFMon logs in at startup and again only when a session stops working, so a re-authentication now and then is normal. A failed login is not: with the JWT bearer flow it usually means the certificate expired or was replaced, the user was deactivated or lost access to the app, or the consumer key changed.

A failed query doesn't stop the job or the service: the collector carries on with the rest of its queries and the next run is scheduled as normal. The failure is counted in `sfmon_job_query_errors` and the run reports `sfmon_job_success 0`, so a job that quietly returns empty results is still visible.

```promql
# A job hasn't succeeded in 2 hours (catches expired credentials, missing permissions, API outages)
time() - sfmon_job_last_success_timestamp_seconds > 7200

# A job is running but has never succeeded since SFMon started
sfmon_job_success == 0 unless sfmon_job_last_success_timestamp_seconds

# An org failed to log in and is still waiting for a working login
sfmon_org_connected == 0

# A login failed in the last 15 minutes (startup, retry or re-authentication)
increase(sfmon_org_login_failures[15m]) > 0

# Sessions are being ended much more often than usual
increase(sfmon_org_reauthentications[1h]) > 3

# SFMon stopped reporting entirely (pod down, scrape broken)
absent(sfmon_job_success{job="monitor_salesforce_limits"})
```

These queries filter on SFMon's `job` label, so the scrape config needs `honor_labels: true` ([Quick start](../README.md#3-scrape-it)). Without it, Prometheus overwrites `job` with the scrape job's name and moves SFMon's value to `exported_job`.

With `--once`, a run with failed queries also exits `1`, so CI notices the same failures.

# Built-in Slack alerting (optional, no Alertmanager required)

For teams that don't run a full PromQL/Alertmanager stack, SFMon can also post directly to a Slack incoming webhook. Set `SLACK_WEBHOOK_URL` and it's on; leave it unset and there's no behavior change at all (no cache reads/writes, no HTTP calls).

Alerts are edge-triggered — a Slack message fires once when a breach opens and once when it resolves, not on every scheduler tick while it stays active — using an on-disk cache (`SLACK_ALERT_CACHE_DIR`) keyed per org so state survives both the long-lived daemon and `--once` CI-cron restarts.

Currently wired into governor limits (`LIMIT_ALERT_THRESHOLD_PERCENT`, default `80`), Salesforce Trust API incidents (an active incident on your org's pod posts on open and again on resolve), license seat usage (`LICENSE_ALERT_THRESHOLD_PERCENT`, default `90`), the org-wide Apex character limit (`APEX_CHARACTER_ALERT_THRESHOLD_PERCENT`, default `80`), and Apex Flex Queue depth (`FLEX_QUEUE_ALERT_THRESHOLD_PERCENT`, default `80`, `critical` once the queue actually hits its 100-job cap) — all `critical` at 95%+ except where noted. See **[docs/ENVIRONMENT.md](ENVIRONMENT.md#optional--slack-alerting)**. 

The underlying `sync_alerts()` API is generic and other collectors can adopt it over time. Please create a GitHub issue to request any new alerts.
