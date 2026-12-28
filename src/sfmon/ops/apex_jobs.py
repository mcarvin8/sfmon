"""
Apex Job Monitoring and Performance Analysis Module

This module provides comprehensive monitoring of Apex job execution, performance metrics,
and error tracking in the production Salesforce environment. It analyzes EventLogFile
records including ApexExecution, ApexUnexpectedException, and ConcurrentLongRunningApexLimit
events to expose detailed metrics for performance optimization and error detection.

Key Monitoring Areas:
    - Async Apex job status and error counts
    - Apex execution time metrics (runtime, CPU time, DB time, callout time)
    - Unexpected exceptions with categorization
    - Concurrent long-running request analysis
    - Top problematic entry points sorted by runtime and frequency
    - Apex execution summary with quiddity-based analysis

Environment Variables:
    - LONG_RUNNING_APEX_MS: Milliseconds threshold for long-running Apex requests (default: 5000)
    - VERY_LONG_RUNNING_APEX_MS: Milliseconds threshold for very long-running Apex requests (default: 10000)

Functions:
    - async_apex_job_status: Monitors daily AsyncApexJob records
    - monitor_apex_execution_time: Tracks execution time metrics per entry point
    - expose_apex_exception_metrics: Processes and categorizes unexpected exceptions
    - concurrent_apex_errors: Per-entry-point stats for the top long-running requests
    - expose_concurrent_long_running_apex_errors: Counts concurrent limit violations
    - async_apex_execution_summary: Provides aggregated execution statistics

Performance Thresholds:
    - Long-running requests: Configurable via LONG_RUNNING_APEX_MS (default: 5000ms)
    - Very long-running requests: Configurable via VERY_LONG_RUNNING_APEX_MS (default: 10000ms)
    - Monitors IS_LONG_RUNNING_REQUEST flag from logs
"""

import os

import pandas as pd

from ..log_parser import parse_logs
from ..logger import logger
from ..query import query_records_all
from .gauges import (
    apex_avg_cputime,
    apex_avg_runtime,
    apex_entry_point_count,
    apex_exception_category_count_gauge,
    apex_exceptions_gauge,
    apex_max_cputime,
    apex_max_runtime,
    apex_runtime_gt_5s_count,
    apex_runtime_gt_5s_percentage,
    apex_runtime_gt_10s_count,
    apex_total_runtime,
    async_job_errors_gauge,
    async_job_status_gauge,
    callout_time_metric,
    concurrent_errors_count_gauge,
    cpu_time_metric,
    db_total_time_metric,
    exec_time_metric,
    long_running_avg_db_time_gauge,
    long_running_avg_exec_time_gauge,
    long_running_avg_run_time_gauge,
    long_running_requests_gauge,
    run_time_metric,
)

# Thresholds for long-running Apex requests (in milliseconds)
LONG_RUNNING_APEX_MS = int(os.getenv("LONG_RUNNING_APEX_MS", 5000))
VERY_LONG_RUNNING_APEX_MS = int(os.getenv("VERY_LONG_RUNNING_APEX_MS", 10000))


APEX_EXECUTION_EVENT_QUERY = """
    SELECT Id FROM EventLogFile WHERE EventType = 'ApexExecution' and Interval = 'Hourly'
    ORDER BY LogDate DESC LIMIT 1
"""


def async_apex_job_status(sf):
    """
    Get async apex job status details from the org.
    """
    logger.info("Getting Async Job status...")
    query = """
        SELECT Id, Status, JobType, ApexClassId, MethodName, NumberOfErrors FROM AsyncApexJob
        WHERE CreatedDate = TODAY
    """
    result = query_records_all(sf, query)

    job_counts = {}
    error_counts = {}
    async_job_status_gauge.clear()
    async_job_errors_gauge.clear()

    for record in result:
        key = (record["Status"], record["MethodName"], record["JobType"])
        job_counts[key] = job_counts.get(key, 0) + 1
        error_counts[key] = error_counts.get(key, 0) + (record.get("NumberOfErrors") or 0)

    for (status, method, job_type), count in job_counts.items():
        async_job_status_gauge.labels(status=status, method=method, job_type=job_type).set(count)
        async_job_errors_gauge.labels(status=status, method=method, job_type=job_type).set(
            error_counts[(status, method, job_type)]
        )


def monitor_apex_execution_time(sf):
    """
    Get apex job execution details from the org
    and expose run_time, cpu_time, execution_time, database_time, callout_time etc details.
    """
    logger.info("Getting Apex executions...")
    try:
        run_time_metric.clear()
        cpu_time_metric.clear()
        exec_time_metric.clear()
        db_total_time_metric.clear()
        callout_time_metric.clear()

        apex_execution_logs = parse_logs(sf, APEX_EXECUTION_EVENT_QUERY)

        df = pd.DataFrame(apex_execution_logs)

        for _, log_entry in df.iterrows():
            entry_point = log_entry["ENTRY_POINT"]
            quiddity = log_entry["QUIDDITY"]
            run_time = float(log_entry.get("RUN_TIME", 0))
            cpu_time = float(log_entry.get("CPU_TIME", 0))
            exec_time = float(log_entry.get("EXEC_TIME", 0))
            db_total_time = float(log_entry.get("DB_TOTAL_TIME", 0))
            callout_time = float(log_entry.get("CALLOUT_TIME", 0))

            run_time_metric.labels(entry_point=entry_point, quiddity=quiddity).set(run_time)
            cpu_time_metric.labels(entry_point=entry_point, quiddity=quiddity).set(cpu_time)
            exec_time_metric.labels(entry_point=entry_point, quiddity=quiddity).set(exec_time)
            db_total_time_metric.labels(entry_point=entry_point, quiddity=quiddity).set(
                db_total_time
            )
            callout_time_metric.labels(entry_point=entry_point, quiddity=quiddity).set(callout_time)
    # pylint: disable=broad-except
    except Exception as e:
        logger.error("An unexpected error occurred in monitor_apex_execution : %s", e)


def exception_kind(message):
    """
    Sort an Apex exception message into a bounded kind for the
    sfmon_apex_exceptions gauge: cpu_timeout, row_lock or other.
    """
    message = message or ""
    if "Apex CPU time limit exceeded" in message:
        return "cpu_timeout"
    if "UNABLE_TO_LOCK_ROW" in message:
        return "row_lock"
    return "other"


def expose_apex_exception_metrics(sf):
    """
    Processes list of Apex Unexpected Exception records and exposes two Prometheus metrics:
    1. Exception counts by category, type and kind (cpu_timeout, row_lock, other).
       Messages, stack traces and request IDs are not labels: each one would be
       a new series. Read them from the ApexUnexpectedException event log.
    2. Exception counts by category.
    """
    logger.info("Getting Apex unexpected execeptions...")
    apex_exceptions_gauge.clear()
    apex_exception_category_count_gauge.clear()

    apex_unexpected_exception_query = """
        SELECT Id FROM EventLogFile WHERE EventType = 'ApexUnexpectedException' and Interval = 'Hourly'
        ORDER BY LogDate DESC LIMIT 1
    """
    # parse_logs returns None when the org has no log for the hour (or no Event Monitoring).
    apex_unexpected_exception_records = list(parse_logs(sf, apex_unexpected_exception_query) or [])

    exception_category_counts = {}
    exception_counts = {}

    for row in apex_unexpected_exception_records:
        try:
            category = row["EXCEPTION_CATEGORY"]

            # Count the number of occurrences of each exception category
            if category in exception_category_counts:
                exception_category_counts[category] += 1
            else:
                exception_category_counts[category] = 1

            key = (category, row["EXCEPTION_TYPE"], exception_kind(row.get("EXCEPTION_MESSAGE")))
            exception_counts[key] = exception_counts.get(key, 0) + 1

        except KeyError as e:
            logger.error("Missing expected key: %s. Record: %s", e, row)
        except TypeError as e:
            logger.error("Type error encountered: %s. Record: %s", e, row)
        # pylint: disable=broad-except
        except Exception as e:
            logger.error("Unexpected error: %s. Record: %s", e, row)

    try:
        # Expose the metrics for each exception category
        for category, count in exception_category_counts.items():
            apex_exception_category_count_gauge.labels(exception_category=category).set(count)
        for (category, exception_type, kind), count in exception_counts.items():
            apex_exceptions_gauge.labels(
                exception_category=category, exception_type=exception_type, exception_kind=kind
            ).set(count)
    # pylint: disable=broad-except
    except Exception as e:
        logger.error("Error while exposing category count metrics: %s", e)


def expose_long_running_request_metrics(df_filtered, top_n=5):
    """
    Expose count and average run, exec and DB time per entry point for the
    long-running requests in df_filtered. Only the entry points among the top
    top_n by average run time and the top top_n by count are exported, so a
    run sets at most 2 * top_n series per gauge.
    """
    try:
        stats = (
            df_filtered.groupby("ENTRY_POINT")
            .agg(
                count=("RUN_TIME", "size"),
                avg_run_time=("RUN_TIME", "mean"),
                avg_exec_time=("EXEC_TIME", "mean"),
                avg_db_time=("DB_TOTAL_TIME", "mean"),
            )
            .reset_index()
        )
        top_by_avg = stats.sort_values(by="avg_run_time", ascending=False).head(top_n)
        top_by_count = stats.sort_values(by="count", ascending=False).head(top_n)
        keep = set(top_by_avg["ENTRY_POINT"]) | set(top_by_count["ENTRY_POINT"])

        for _, record in stats[stats["ENTRY_POINT"].isin(keep)].iterrows():
            entry_point = record["ENTRY_POINT"]
            long_running_requests_gauge.labels(entry_point=entry_point).set(record["count"])
            long_running_avg_run_time_gauge.labels(entry_point=entry_point).set(
                record["avg_run_time"]
            )
            long_running_avg_exec_time_gauge.labels(entry_point=entry_point).set(
                record["avg_exec_time"]
            )
            long_running_avg_db_time_gauge.labels(entry_point=entry_point).set(
                record["avg_db_time"]
            )
    except KeyError as ke:
        logger.error("KeyError in expose_long_running_request_metrics: %s", ke)
    except Exception as e:  # pylint: disable=broad-except
        logger.error("An unexpected error occurred in expose_long_running_request_metrics: %s", e)


def concurrent_apex_errors(sf):
    """
    Expose per-entry-point metrics for long-running Apex requests from the
    latest hourly ApexExecution log: the top entry points by average run time
    and by request count.
    """
    try:
        long_running_requests_gauge.clear()
        long_running_avg_run_time_gauge.clear()
        long_running_avg_exec_time_gauge.clear()
        long_running_avg_db_time_gauge.clear()

        apex_execution_logs = parse_logs(sf, APEX_EXECUTION_EVENT_QUERY)

        df = pd.DataFrame(apex_execution_logs)
        if df.empty:
            logger.info("No ApexExecution event log found.")
            return

        df["RUN_TIME"] = pd.to_numeric(df["RUN_TIME"], errors="coerce")
        df["IS_LONG_RUNNING_REQUEST"] = pd.to_numeric(
            df["IS_LONG_RUNNING_REQUEST"], errors="coerce"
        )
        df["EXEC_TIME"] = pd.to_numeric(df["EXEC_TIME"], errors="coerce")
        df["DB_TOTAL_TIME"] = pd.to_numeric(df["DB_TOTAL_TIME"], errors="coerce")

        df_filtered = df[
            (df["IS_LONG_RUNNING_REQUEST"] == 1) & (df["RUN_TIME"] > LONG_RUNNING_APEX_MS)
        ]

        if df_filtered.empty:
            logger.info("No long-running requests found in the logs.")
            return

        expose_long_running_request_metrics(df_filtered)
    # pylint: disable=broad-except
    except Exception as e:
        logger.error("An unexpected error occurred in concurrent_apex_errors: %s", e)


def expose_concurrent_long_running_apex_errors(sf):
    """
    Count and expose total requests made from ConcurrentLongRunningApexLimit log
    """
    try:
        concurrent_errors_count_gauge.clear()
        log_query = """
            SELECT Id FROM EventLogFile WHERE EventType = 'ConcurrentLongRunningApexLimit' AND Interval = 'Daily'
            AND LogDate = TODAY ORDER BY LogDate DESC LIMIT 1
        """

        concurrent_long_running_apex_logs = parse_logs(sf, log_query)

        if not concurrent_long_running_apex_logs:
            logger.info("No concurrent long running apex error occurred yesterday")
            return

        df = pd.DataFrame(concurrent_long_running_apex_logs)
        requests_made = df["REQUEST_ID"].dropna().shape[0]
        event_type = df["EVENT_TYPE"].iloc[0] if not df.empty else "ConcurrentLongRunningApexLimit"
        concurrent_errors_count_gauge.labels(event_type=event_type).set(requests_made)
    # pylint: disable=broad-except
    except Exception as e:
        logger.error(
            "An unexpected error occurred in exposing concurrent_longrunning_apex_limits: %s",
            e,
        )


def async_apex_execution_summary(sf):
    """
    Fetch apex job execution details from the org, calculate metrics, and expose them via Prometheus.
    """

    logger.info("Getting Apex executions summary...")
    try:
        apex_entry_point_count.clear()
        apex_avg_runtime.clear()
        apex_max_runtime.clear()
        apex_total_runtime.clear()
        apex_avg_cputime.clear()
        apex_max_cputime.clear()
        apex_runtime_gt_5s_count.clear()
        apex_runtime_gt_10s_count.clear()
        apex_runtime_gt_5s_percentage.clear()

        apex_execution_logs = parse_logs(sf, APEX_EXECUTION_EVENT_QUERY)

        df = pd.DataFrame(apex_execution_logs)
        if df.empty:
            logger.info("No ApexExecution event log found.")
            return

        valid_quiddities = ["F", "S", "Q", "BA", "C", "K", "QTXF", "B"]
        df = df[df["QUIDDITY"].isin(valid_quiddities)]
        if df.empty:
            logger.info(
                "Latest ApexExecution event log has no async Apex executions "
                "(quiddities %s); nothing to summarize.",
                ",".join(valid_quiddities),
            )
            return

        df["RUN_TIME"] = pd.to_numeric(df["RUN_TIME"])
        df["CPU_TIME"] = pd.to_numeric(df["CPU_TIME"])

        grouped = (
            df.groupby(["ENTRY_POINT", "QUIDDITY"])
            .agg(
                count=("RUN_TIME", "size"),
                total_runtime=("RUN_TIME", "sum"),
                avg_runtime=("RUN_TIME", "mean"),
                max_runtime=("RUN_TIME", "max"),
                total_cputime=("CPU_TIME", "sum"),
                avg_cputime=("CPU_TIME", "mean"),
                max_cputime=("CPU_TIME", "max"),
                runtime_gt_5s=("RUN_TIME", lambda x: (x > LONG_RUNNING_APEX_MS).sum()),
                runtime_gt_10s=(
                    "RUN_TIME",
                    lambda x: (x > VERY_LONG_RUNNING_APEX_MS).sum(),
                ),
            )
            .reset_index()
        )

        grouped["runtime_gt_5s_percentage"] = (grouped["runtime_gt_5s"] / grouped["count"]) * 100

        for _, row in grouped.iterrows():
            entry_point = row["ENTRY_POINT"]
            quiddity = row["QUIDDITY"]

            apex_entry_point_count.labels(entry_point, quiddity).inc(row["count"])
            apex_avg_runtime.labels(entry_point, quiddity).set(row["avg_runtime"])
            apex_max_runtime.labels(entry_point, quiddity).set(row["max_runtime"])
            apex_total_runtime.labels(entry_point, quiddity).set(row["total_runtime"])
            apex_avg_cputime.labels(entry_point, quiddity).set(row["avg_cputime"])
            apex_max_cputime.labels(entry_point, quiddity).set(row["max_cputime"])
            apex_runtime_gt_5s_count.labels(entry_point, quiddity).inc(row["runtime_gt_5s"])
            apex_runtime_gt_10s_count.labels(entry_point, quiddity).inc(row["runtime_gt_10s"])
            apex_runtime_gt_5s_percentage.labels(entry_point, quiddity).set(
                row["runtime_gt_5s_percentage"]
            )
    # pylint: disable=broad-except
    except Exception as e:
        logger.error("Error fetching async_apex_execution_summary : %s", e)
