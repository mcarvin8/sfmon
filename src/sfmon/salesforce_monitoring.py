"""
Salesforce Monitoring Service - Main Entry Point

This is the primary orchestration module for monitoring a Salesforce org.
It implements a comprehensive monitoring strategy with resource-optimized scheduling to track:
    - Salesforce org limits and API usage
    - Apex execution, errors, and flex queue
    - Bulk API 1.0 and 2.0 operations (daily and hourly)
    - User login events and geolocation analysis
    - Deployment and validation status
    - Org-wide sharing settings changes
    - Compliance violations and suspicious audit trail activities
    - EPT/APT performance metrics
    - Report exports
    - Technical debt monitoring:
        * Permission sets (unassigned, limited users, minimal-perm-sets report)
        * Profiles (under 5 users, no active users)
        * Apex API versions (classes, triggers)
        * Security health check and risks
        * Workflow rules
        * Dormant users (Salesforce and Portal)
        * Queues (per object, no members, zero open cases)
        * Public groups (no members)
        * Dashboards (inactive running users)
        * Scheduled Apex jobs
        * PMD Apex static analysis (ruleset + report XML; see docs)

Resource Optimization Strategy:
    - Functions are staggered to prevent CPU/memory spikes
    - Critical 5-minute functions: limits, instance health, apex flex queue
    - Hourly functions distributed across :05, :15, :25, :35, :45, :55 minutes (off the hour)
    - Daily functions scheduled during off-peak hours to minimize business impact:
        * 06:00-07:35: Performance & Apex monitoring
        * 07:30-08:30: Daily business functions
        * 02:00-06:00: Tech debt monitoring (18 functions by default) - OFF-PEAK

The service uses APScheduler with cron-style scheduling and exposes metrics
via Prometheus on port 9001.

Environment Variables Required:
    - SALESFORCE_AUTH_URL: SFDX authentication URL for org (single-org mode; fleet mode
      uses SALESFORCE_AUTH_URL_<ORG_NAME> per org listed in config.json's "orgs")
    - SALESFORCE_JWT_CLIENT_ID, SALESFORCE_JWT_USERNAME, SALESFORCE_JWT_KEY or
      SALESFORCE_JWT_KEY_FILE: JWT bearer flow instead of an auth URL

Environment Variables Optional:
    - CONFIG_FILE_PATH: Path to JSON configuration file (default: /app/sfmon/config.json)
    - QUERY_TIMEOUT_SECONDS: Timeout in seconds for Salesforce SOQL queries (default: 30)
    - METRICS_PORT: Prometheus metrics server port (default: 9001)
    - METRICS_TLS_CERT_FILE, METRICS_TLS_KEY_FILE: serve metrics over HTTPS
    - METRICS_TLS_CLIENT_CA_FILE: also require client certificates (mTLS)
    - PMD_RULESET_PATH: Path to PMD Apex ruleset XML; if unset or missing, PMD metrics are skipped
    - SCHEDULER_MAX_WORKERS: APScheduler thread pool size (default: min(orgs * 2, 20))
    - OTEL_EXPORTER_OTLP_ENDPOINT: OTLP collector URL; if set, metrics and logs also
      push there in addition to /metrics and stdout (default: unset, push disabled).
      See docs/ENVIRONMENT.md.

Fleet Mode:
    Add "orgs": ["prod", "sandbox-uat"] to config.json to monitor multiple orgs from
    this one container. See docs/CONFIGURATION.md and docs/ENVIRONMENT.md for details.

Configuration File:
    A JSON configuration file is used to configure schedules, disable functions,
    and set integration user names. See README for configuration file format and examples.

CLI Flags (one-shot / CI-cron mode, similar to sfdx-hardis's org monitoring):
    --once            Run enabled jobs once, print Prometheus exposition text to
                       stdout, and exit — instead of starting the always-on daemon.
                       Exit code 0 if every run job succeeded, 1 if any failed.
    --job JOB_ID       With --once, run only this job by id (forces it to run
                       regardless of config/opt-in state). Requires --once.

Functions:
    - schedule_tasks: Configures all APScheduler jobs with optimized timing
    - run_once: Runs enabled jobs (or one job) a single time and exits (--once)
    - main: Entry point; parses CLI args, then dispatches to run_once() or the daemon
"""

import argparse
import os
import sys

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from prometheus_client import generate_latest
from simple_salesforce.exceptions import SalesforceExpiredSession

from . import custom_metrics, metrics_server, orgs, self_metrics

# Audit and compliance functions (audit package)
from .audit import (
    expose_suspicious_records,
    geolocation,
    get_deployment_status,
    hourly_observe_user_querying_large_records,
    hourly_report_export_records,
    monitor_forbidden_profile_assignments,
    monitor_login_events,
    monitor_org_wide_sharing_settings,
)

# Always-on baseline functions (core package)
from .core import (
    get_salesforce_instance,
    get_salesforce_licenses,
    monitor_salesforce_limits,
)

# Shared modules from root
from .logger import logger

# Operations monitoring functions (ops package)
from .ops import (
    async_apex_execution_summary,
    async_apex_job_status,
    concurrent_apex_errors,
    daily_analyse_bulk_api,
    expose_apex_exception_metrics,
    expose_concurrent_long_running_apex_errors,
    get_salesforce_ept_and_apt,
    hourly_analyse_bulk_api,
    monitor_apex_execution_time,
    monitor_apex_flex_queue,
)
from .org_gauge import gauge_transaction, set_current_org

# Tech debt monitoring functions (tech_debt package)
from .tech_debt import (
    apex_classes_api_version,
    apex_triggers_api_version,
    apex_used_limits_monitoring,
    dashboards_with_inactive_users,
    dormant_portal_users,
    dormant_salesforce_users,
    monitor_minimal_perm_sets,
    monitor_pmd_code_smells,
    perm_sets_limited_users,
    profile_assignment_under5,
    profile_no_active_users,
    public_groups_with_no_members,
    queues_with_no_members,
    queues_with_zero_open_cases,
    salesforce_health_risks,
    scheduled_apex_jobs_monitoring,
    security_health_check,
    total_queues_per_object,
    unassigned_permission_sets,
    workflow_rules_monitoring,
)

# Orgs connected at startup. The live connection objects are kept in
# orgs.py's registry (see orgs.get_connection / orgs.reconnect), which
# scheduled jobs read on every run so a re-authenticated session is used.
sf_connections = {}

# Always-on jobs: run regardless of preset/opt-in mode; can only be disabled
# explicitly. Shared by schedule_tasks() (the always-on daemon) and run_once()
# (the --once CLI path) so the job list only lives in one place.
ALWAYS_ON_JOBS = [
    (
        "monitor_salesforce_limits",
        {"minute": "*/5"},
        monitor_salesforce_limits,
        "Monitor Salesforce Limits",
    ),
    (
        "get_salesforce_instance",
        {"minute": "*/5"},
        get_salesforce_instance,
        "Get Salesforce Instance",
    ),
    (
        "get_salesforce_licenses",
        {"minute": "15"},
        get_salesforce_licenses,
        "Get Salesforce Licenses",
    ),
]

# Opt-in-by-default jobs: run on their default schedule unless config.json
# switches to opt-in mode (only listed jobs run) or explicitly disables one.
SCHEDULED_JOBS = [
    (
        "monitor_apex_flex_queue",
        {"minute": "*/5"},
        monitor_apex_flex_queue,
        "Monitor Apex Flex Queue",
    ),
    (
        "daily_analyse_bulk_api",
        {"hour": "7", "minute": "30"},
        daily_analyse_bulk_api,
        "Daily Analyse Bulk API",
    ),
    (
        "geolocation",
        {"hour": "8", "minute": "0"},
        geolocation,
        "Geolocation Analysis",
    ),
    (
        "expose_suspicious_records",
        {"hour": "8", "minute": "15"},
        expose_suspicious_records,
        "Expose Suspicious Records",
    ),
    (
        "monitor_org_wide_sharing_settings",
        {"hour": "8", "minute": "30"},
        monitor_org_wide_sharing_settings,
        "Monitor Org Wide Sharing Settings",
    ),
    (
        "unassigned_permission_sets",
        {"hour": "2", "minute": "0"},
        unassigned_permission_sets,
        "Unassigned Permission Sets",
    ),
    (
        "perm_sets_limited_users",
        {"hour": "2", "minute": "15"},
        perm_sets_limited_users,
        "Permission Sets Limited Users",
    ),
    (
        "monitor_minimal_perm_sets",
        None,
        monitor_minimal_perm_sets,
        "Monitor Minimal Permission Sets",
    ),
    (
        "profile_assignment_under5",
        {"hour": "2", "minute": "30"},
        profile_assignment_under5,
        "Profile Assignment Under 5",
    ),
    (
        "profile_no_active_users",
        {"hour": "2", "minute": "45"},
        profile_no_active_users,
        "Profile No Active Users",
    ),
    (
        "apex_classes_api_version",
        {"hour": "3", "minute": "0"},
        apex_classes_api_version,
        "Apex Classes API Version",
    ),
    (
        "apex_used_limits_monitoring",
        {"hour": "3", "minute": "5"},
        apex_used_limits_monitoring,
        "Apex Used Limits Monitoring",
    ),
    (
        "monitor_pmd_code_smells",
        None,
        monitor_pmd_code_smells,
        "Monitor PMD Code Smells",
    ),
    (
        "apex_triggers_api_version",
        {"hour": "3", "minute": "15"},
        apex_triggers_api_version,
        "Apex Triggers API Version",
    ),
    (
        "security_health_check",
        {"hour": "3", "minute": "30"},
        security_health_check,
        "Security Health Check",
    ),
    (
        "salesforce_health_risks",
        {"hour": "3", "minute": "45"},
        salesforce_health_risks,
        "Salesforce Health Risks",
    ),
    (
        "workflow_rules_monitoring",
        {"hour": "4", "minute": "0"},
        workflow_rules_monitoring,
        "Workflow Rules Monitoring",
    ),
    (
        "dormant_salesforce_users",
        {"hour": "4", "minute": "15"},
        dormant_salesforce_users,
        "Dormant Salesforce Users",
    ),
    (
        "dormant_portal_users",
        {"hour": "4", "minute": "30"},
        dormant_portal_users,
        "Dormant Portal Users",
    ),
    (
        "total_queues_per_object",
        {"hour": "4", "minute": "45"},
        total_queues_per_object,
        "Total Queues Per Object",
    ),
    (
        "queues_with_no_members",
        {"hour": "5", "minute": "0"},
        queues_with_no_members,
        "Queues With No Members",
    ),
    (
        "queues_with_zero_open_cases",
        {"hour": "5", "minute": "15"},
        queues_with_zero_open_cases,
        "Queues With Zero Open Cases",
    ),
    (
        "public_groups_with_no_members",
        {"hour": "5", "minute": "30"},
        public_groups_with_no_members,
        "Public Groups With No Members",
    ),
    (
        "dashboards_with_inactive_users",
        {"hour": "5", "minute": "45"},
        dashboards_with_inactive_users,
        "Dashboards With Inactive Users",
    ),
    (
        "scheduled_apex_jobs_monitoring",
        {"hour": "5", "minute": "55"},
        scheduled_apex_jobs_monitoring,
        "Scheduled Apex Jobs Monitoring",
    ),
    (
        "get_salesforce_ept_and_apt",
        {"hour": "6", "minute": "0"},
        get_salesforce_ept_and_apt,
        "Get Salesforce EPT and APT",
    ),
    (
        "monitor_login_events",
        {"hour": "6", "minute": "15"},
        monitor_login_events,
        "Monitor Login Events",
    ),
    (
        "async_apex_job_status",
        {"hour": "6", "minute": "30"},
        async_apex_job_status,
        "Async Apex Job Status",
    ),
    (
        "monitor_apex_execution_time",
        {"hour": "6", "minute": "45"},
        monitor_apex_execution_time,
        "Monitor Apex Execution Time",
    ),
    (
        "async_apex_execution_summary",
        {"hour": "7", "minute": "0"},
        async_apex_execution_summary,
        "Async Apex Execution Summary",
    ),
    (
        "concurrent_apex_errors",
        {"hour": "7", "minute": "15"},
        concurrent_apex_errors,
        "Concurrent Apex Errors",
    ),
    (
        "expose_apex_exception_metrics",
        {"hour": "7", "minute": "25"},
        expose_apex_exception_metrics,
        "Expose Apex Exception Metrics",
    ),
    (
        "expose_concurrent_long_running_apex_errors",
        {"hour": "7", "minute": "35"},
        expose_concurrent_long_running_apex_errors,
        "Expose Concurrent Long Running Apex Errors",
    ),
    (
        "hourly_analyse_bulk_api",
        {"minute": "5"},
        hourly_analyse_bulk_api,
        "Hourly Analyse Bulk API",
    ),
    (
        "hourly_observe_user_querying_large_records",
        {"minute": "25"},
        hourly_observe_user_querying_large_records,
        "Hourly Observe User Querying Large Records",
    ),
    (
        "monitor_forbidden_profile_assignments",
        {"minute": "35"},
        monitor_forbidden_profile_assignments,
        "Monitor Forbidden Profile Assignments",
    ),
    (
        "hourly_report_export_records",
        {"minute": "45"},
        hourly_report_export_records,
        "Hourly Report Export Records",
    ),
    (
        "get_deployment_status",
        {"minute": "55"},
        get_deployment_status,
        "Get Deployment Status",
    ),
]


def get_schedule_config(job_id, default_schedule, org_name=None):
    """
    Get schedule for an opt-in job. Returns None if job is not listed when opt-in mode is active.
    """
    from .config import get_schedule_from_config

    return get_schedule_from_config(job_id, default_schedule, org_name=org_name)


def get_always_on_config(job_id, default_schedule, org_name=None):
    """
    Get schedule for an always-on job. Always uses default unless explicitly overridden or disabled.
    """
    from .config import get_always_on_schedule

    return get_always_on_schedule(job_id, default_schedule, org_name=org_name)


def _run_job(org_name, sf, func, job_name, job_id):
    """Run a single org's job, isolating failures so one org never blocks others.

    Records the run in the sfmon_job_* self-monitoring metrics. Returns True
    on success, False if the job raised or any of its queries failed (both
    already logged).
    """
    set_current_org(org_name)
    started = self_metrics.start_job_run()
    success = _call_job(org_name, sf, func, job_name)
    query_errors = self_metrics.query_error_count()
    if success and query_errors:
        logger.error(
            "Job '%s' for org '%s' finished with %d failed queries",
            job_name,
            org_name,
            query_errors,
        )
        success = False
    try:
        self_metrics.record_job_result(job_id, started, success)
    except Exception as e:
        # Self-monitoring must never take down a job or the scheduler.
        logger.error("Failed to record metrics for job '%s': %s", job_name, e)
    return success


def _call_job(org_name, sf, func, job_name):
    """Call the collector, logging instead of raising. Returns False if it raised.

    The collector's gauge writes are staged and applied together when it
    returns, so a scrape mid-run never sees its series half cleared.
    """
    try:
        with gauge_transaction():
            func(sf)
        return True
    except SalesforceExpiredSession as e:
        # Raised by calls that bypass query.py's retry (e.g. sf.limits()).
        # Refresh the session so the next run of every job for this org works.
        logger.error("Job '%s' failed for org '%s': session expired: %s", job_name, org_name, e)
        try:
            orgs.reconnect(org_name, stale=sf)
        except Exception as reconnect_e:
            logger.error("Failed to re-authenticate to org '%s': %s", org_name, reconnect_e)
        return False
    except Exception as e:
        logger.error("Job '%s' failed for org '%s': %s", job_name, org_name, e)
        return False


def _add_job_with_schedule(scheduler, org_name, job_id, schedule, func, job_name):
    """Add a job to the scheduler with the given schedule, scoped to one org.

    The org's connection is looked up when the job fires, not captured here,
    so runs after a re-authentication use the refreshed session.
    """
    scheduler.add_job(
        func=lambda: _run_job(org_name, orgs.get_connection(org_name), func, job_name, job_id),
        trigger=CronTrigger(**schedule),
        id=f"{job_id}::{org_name}",
        name=f"{job_name} [{org_name}]",
    )


def build_scheduler(org_count):
    """Build the scheduler, sizing its worker pool to the fleet.

    APScheduler's default misfire grace is one second, and it's checked when a
    worker picks the run up, not when the trigger fires. Whenever more jobs are
    due at the same tick than there are workers, the ones left waiting start
    more than a second late and APScheduler drops them as missed. A job that
    always shares its tick with busier ones (every */15 job alongside the */5
    ones, say) would never run after startup. So late runs still run, and runs
    that pile up behind one another collapse into one.
    """
    max_workers = int(os.getenv("SCHEDULER_MAX_WORKERS", min(org_count * 2, 20)))
    return BlockingScheduler(
        executors={"default": ThreadPoolExecutor(max_workers)},
        job_defaults={"misfire_grace_time": None, "coalesce": True},
    )


def schedule_tasks(scheduler):
    """
    Schedule all tasks using APScheduler with cron syntax for precise timing.

    OPTIMIZATION STRATEGY (Resource Load Distribution):
    - ALL non-critical functions are staggered to prevent CPU/memory spikes
    - Hourly functions offset 5 minutes from the hour to avoid system congestion
    - Tech debt functions run during off-peak hours (2 AM - 6 AM) to minimize business impact
    - Resource-intensive functions have 15-minute intervals between executions

    SCHEDULE OVERVIEW:

    Always-On Functions (run regardless of preset/opt-in mode):
        - monitor_salesforce_limits (every 5 minutes)
        - get_salesforce_instance (every 5 minutes)
        - get_salesforce_licenses (hourly at :15)

    Critical Functions (Every 5 minutes):
        - monitor_apex_flex_queue

    Hourly Functions (staggered 5 mins off the hour):
        - :05 - hourly_analyse_bulk_api
        - :25 - hourly_observe_user_querying_large_records
        - :35 - monitor_forbidden_profile_assignments
        - :45 - hourly_report_export_records
        - :55 - get_deployment_status

    Daily Performance & Apex Monitoring (06:00-07:35):
        - 06:00 - get_salesforce_ept_and_apt
        - 06:15 - monitor_login_events
        - 06:30 - async_apex_job_status
        - 06:45 - monitor_apex_execution_time
        - 07:00 - async_apex_execution_summary
        - 07:15 - concurrent_apex_errors
        - 07:25 - expose_apex_exception_metrics
        - 07:35 - expose_concurrent_long_running_apex_errors

    Daily Business Functions (07:30-08:30):
        - 07:30 - daily_analyse_bulk_api
        - 08:00 - geolocation
        - 08:15 - expose_suspicious_records
        - 08:30 - monitor_org_wide_sharing_settings

    Daily Tech Debt Monitoring (02:00-06:00) - OFF-PEAK HOURS:
        - 02:00 - unassigned_permission_sets
        - 02:15 - perm_sets_limited_users
        - 02:30 - profile_assignment_under5
        - 02:45 - profile_no_active_users
        - 03:00 - apex_classes_api_version
        - 03:05 - apex_used_limits_monitoring
        - 03:15 - apex_triggers_api_version
        - 03:30 - security_health_check
        - 03:45 - salesforce_health_risks
        - 04:00 - workflow_rules_monitoring
        - 04:15 - dormant_salesforce_users
        - 04:30 - dormant_portal_users
        - 04:45 - total_queues_per_object
        - 05:00 - queues_with_no_members
        - 05:15 - queues_with_zero_open_cases
        - 05:30 - public_groups_with_no_members
        - 05:45 - dashboards_with_inactive_users
        - 05:55 - scheduled_apex_jobs_monitoring

    Opt-in only (list under config.json schedules + mounted files; see docs/CONFIGURATION.md):
        - monitor_minimal_perm_sets — minimal-perm-sets.json
        - monitor_pmd_code_smells — pmd-report.xml and PMD_RULESET_PATH

    Custom metrics (config.json "custom_metrics"; see docs/CUSTOM_METRICS.md):
        - custom_<name> — each entry runs on its own schedule
    """
    for org_name, sf in sf_connections.items():
        _start_org(scheduler, org_name, sf)
    logger.info("Initial execution completed, all jobs scheduled with APScheduler")
    if orgs.missing_orgs():
        _schedule_org_retry(scheduler)


def _start_org(scheduler, org_name, sf):
    """Run org_name's enabled jobs once, then schedule them.

    Job lists live at module level (ALWAYS_ON_JOBS / SCHEDULED_JOBS) so
    run_once() (the --once CLI path) can share them without duplication.
    """
    for job_id, default_schedule, func, job_name in ALWAYS_ON_JOBS:
        schedule = get_always_on_config(job_id, default_schedule, org_name=org_name)
        if schedule:
            _run_job(org_name, sf, func, job_name, job_id)
            _add_job_with_schedule(scheduler, org_name, job_id, schedule, func, job_name)

    logger.info("Executing enabled tasks at startup for org '%s' (respecting config)...", org_name)
    for job_id, default_schedule, func, job_name in SCHEDULED_JOBS:
        schedule = get_schedule_config(job_id, default_schedule, org_name=org_name)
        if schedule:
            _run_job(org_name, sf, func, job_name, job_id)  # initial run only for enabled jobs
            _add_job_with_schedule(scheduler, org_name, job_id, schedule, func, job_name)
    for metric in custom_metrics.load_custom_metrics():
        schedule = metric.schedule_for(org_name)
        if schedule:
            _run_job(org_name, sf, metric.collect, metric.job_name, metric.job_id)
            _add_job_with_schedule(
                scheduler,
                org_name,
                metric.job_id,
                schedule,
                metric.collect,
                metric.job_name,
            )


ORG_RETRY_JOB_ID = "connect_missing_orgs"


def org_retry_minutes():
    """Minutes between login attempts for orgs that couldn't connect (ORG_RETRY_MINUTES)."""
    try:
        minutes = int(os.getenv("ORG_RETRY_MINUTES", "5"))
    except ValueError:
        logger.warning("ORG_RETRY_MINUTES must be a whole number of minutes; using 5")
        return 5
    return max(minutes, 1)


def _schedule_org_retry(scheduler):
    """Retry the login of every org that failed to connect, until all have."""
    minutes = org_retry_minutes()
    logger.warning(
        "Not connected to org(s) %s; retrying every %d minute(s)",
        ", ".join(f"'{o}'" for o in orgs.missing_orgs()),
        minutes,
    )
    scheduler.add_job(
        func=lambda: _connect_missing_orgs(scheduler),
        trigger=IntervalTrigger(minutes=minutes),
        id=ORG_RETRY_JOB_ID,
        name="Connect orgs that failed to log in",
    )


def _connect_missing_orgs(scheduler):
    """Log in to orgs that have no connection yet, and start the jobs of each that does.

    Without this, an org whose login failed at startup (a JWT app still
    propagating, a Salesforce outage, a secret not yet rotated in) got no
    jobs until sfmon restarted.
    """
    for org_name, sf in orgs.connect_missing().items():
        sf_connections[org_name] = sf
        _start_org(scheduler, org_name, sf)
    if not orgs.missing_orgs():
        scheduler.remove_job(ORG_RETRY_JOB_ID)
        logger.info("All configured orgs are connected; stopped retrying logins")


def run_once(job_filter=None):
    """Run every enabled job once (or a single job by id if job_filter is
    given), print the resulting Prometheus exposition text to stdout, and
    return an exit code.

    This is the --once / CI-cron path (see module docstring), not the
    always-on daemon: it skips the Prometheus HTTP server and APScheduler
    entirely, and exits instead of blocking forever. A job_filter forces
    that one job to run regardless of its config/opt-in state — with no
    filter, only jobs enabled per the current config (same rules as the
    daemon's startup run) are executed.

    Returns:
        0 if every run job succeeded, 1 if any job (or the initial org
        connection step) failed, 2 if job_filter names an unknown job id
        or the custom_metrics config is invalid.
    """
    try:
        custom = custom_metrics.load_custom_metrics()
    except custom_metrics.CustomMetricConfigError as e:
        logger.error("%s", e)
        return 2
    all_jobs = ALWAYS_ON_JOBS + SCHEDULED_JOBS
    always_on_ids = {job_id for job_id, *_ in ALWAYS_ON_JOBS}
    known_ids = {job_id for job_id, *_ in all_jobs} | {m.job_id for m in custom}

    if job_filter and job_filter not in known_ids:
        logger.error("Unknown job '%s'. Known jobs: %s", job_filter, ", ".join(sorted(known_ids)))
        return 2

    connections = orgs.build_connections()
    if not connections:
        logger.error(
            "No Salesforce org connections could be established. Check "
            "SALESFORCE_AUTH_URL or the SALESFORCE_JWT_* variables (suffixed "
            "with _<ORG> in fleet mode)."
        )
        return 1

    had_failure = False
    for org_name, sf in connections.items():
        for job_id, default_schedule, func, job_name in all_jobs:
            if job_filter:
                if job_id != job_filter:
                    continue
                # Explicit --job forces a run regardless of opt-in/disabled config.
            else:
                get_config = (
                    get_always_on_config if job_id in always_on_ids else get_schedule_config
                )
                if not get_config(job_id, default_schedule, org_name=org_name):
                    continue
            if not _run_job(org_name, sf, func, job_name, job_id):
                had_failure = True
        for metric in custom:
            if job_filter:
                # --job forces a run regardless of schedule, but a metric
                # limited to other orgs is skipped (its objects may not exist).
                if metric.job_id != job_filter or not metric.applies_to(org_name):
                    continue
            elif not metric.schedule_for(org_name):
                continue
            if not _run_job(org_name, sf, metric.collect, metric.job_name, metric.job_id):
                had_failure = True

    sys.stdout.write(generate_latest().decode("utf-8"))
    return 1 if had_failure else 0


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="sfmon",
        description="Monitor a Salesforce org and expose Prometheus metrics.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help=(
            "Run enabled jobs once and exit instead of starting the always-on "
            "daemon. Prints Prometheus exposition text to stdout. For "
            "CI/cron-triggered checks (similar to sfdx-hardis's org monitoring)."
        ),
    )
    parser.add_argument(
        "--job",
        metavar="JOB_ID",
        default=None,
        help=(
            "With --once, run only this job by id, regardless of its config/"
            "opt-in state. Requires --once."
        ),
    )
    return parser.parse_args(argv)


def main():
    """
    Main function. Parses CLI args, then either runs once and exits
    (--once) or starts the always-on APScheduler daemon (default).
    """
    global sf_connections
    args = _parse_args()

    if args.job and not args.once:
        logger.error("--job requires --once")
        sys.exit(2)

    if args.once:
        sys.exit(run_once(job_filter=args.job))

    # Validate custom metrics before connecting so a config typo fails fast
    try:
        custom_metrics.load_custom_metrics()
    except custom_metrics.CustomMetricConfigError as e:
        logger.error("%s", e)
        sys.exit(2)

    # Start the metrics endpoint (HTTP, or HTTPS/mTLS with METRICS_TLS_*)
    try:
        metrics_server.start_metrics_server()
    except metrics_server.MetricsServerConfigError as e:
        logger.error("%s", e)
        sys.exit(2)
    # Connect to every configured Salesforce org (one org in legacy/default mode)
    sf_connections = orgs.build_connections()
    if not sf_connections:
        raise RuntimeError(
            "No Salesforce org connections could be established. Check "
            "SALESFORCE_AUTH_URL or the SALESFORCE_JWT_* variables (suffixed "
            "with _<ORG> in fleet mode)."
        )
    scheduler = build_scheduler(len(orgs.get_org_names()))
    # Schedule all tasks
    schedule_tasks(scheduler)
    try:
        logger.info("Starting APScheduler...")
        scheduler.start()
    except KeyboardInterrupt:
        logger.info("Received interrupt signal, shutting down scheduler...")
        scheduler.shutdown()


if __name__ == "__main__":
    main()
