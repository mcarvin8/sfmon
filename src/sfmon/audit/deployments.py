"""
Deployment Monitoring Module

This module monitors Salesforce metadata deployments and validations by querying
DeployRequest records via the Tooling API. It tracks deployment timing, status,
and identifies bottlenecks in the deployment process.

Key Metrics:
    - Number of deployments and validations per deployer and status
    - Deployment status (Succeeded, Failed, InProgress, Canceled)
    - Average pending time (time between creation and start)
    - Average deployment time (time between start and completion)
    - Deployment vs validation separation (CheckOnly flag)
    - Deployer identification and timing analysis

Functions:
    - get_deployment_status: Main function to fetch and process deployment records
    - process_deployment_record: Logs one deployment/validation record and returns its times
    - parse_datetime: Converts Salesforce datetime strings to Python datetime objects
    - calculate_minutes_difference: Calculates duration between two timestamps
    - report_deployment_metrics: Exposes the per-(deployer, status) totals to Prometheus gauges

Status Mapping:
    - Succeeded: 1
    - Failed: 0
    - InProgress: 2 (excluded from metrics)
    - Canceled: -1

Use Cases:
    - Identifying slow deployments
    - Tracking deployment success rates
    - Analyzing queue/pending times
    - Monitoring validation-only deployments
    - Correlating deployer with deployment performance
"""

from datetime import datetime

from ..logger import logger
from ..query import tooling_query_records_all
from .gauges import (
    deployment_count_gauge,
    deployment_details_gauge,
    deployment_time_gauge,
    pending_time_gauge,
    validation_count_gauge,
    validation_details_gauge,
    validation_pending_time_gauge,
    validation_time_gauge,
)

STATUS_MAPPING = {"Succeeded": 1, "Failed": 0, "InProgress": 2, "Canceled": -1}

DEPLOYMENT_GAUGES = (
    deployment_count_gauge,
    deployment_details_gauge,
    pending_time_gauge,
    deployment_time_gauge,
)
VALIDATION_GAUGES = (
    validation_count_gauge,
    validation_details_gauge,
    validation_pending_time_gauge,
    validation_time_gauge,
)


def get_deployment_status(sf):
    """
    Get deployment related info from the org and report metrics.
    """
    logger.info("Getting deployment status...")

    query = "SELECT Id, Status, StartDate, CreatedBy.Name, CreatedDate, CompletedDate, CheckOnly FROM DeployRequest ORDER BY CompletedDate DESC"

    try:
        result = tooling_query_records_all(sf, query)
        totals = {}
        for record in result:
            if record.get("Status") == "InProgress":
                continue
            is_validation = bool(record.get("CheckOnly", False))
            deployment_time, pending_time = process_deployment_record(record, is_validation)
            key = (is_validation, record["CreatedBy"]["Name"], record["Status"])
            total = totals.setdefault(key, {"count": 0, "pending": 0.0, "duration": 0.0})
            total["count"] += 1
            total["pending"] += pending_time
            total["duration"] += deployment_time
        report_deployment_metrics(totals)
    # pylint: disable=broad-except
    except Exception as e:
        logger.error("Failed to retrieve deployment status: %s", e)


def process_deployment_record(record, is_validation=False):
    """
    Log a single deployment record as a structured event and return its times.

    Args:
        record (dict): Deployment record from Salesforce.
        is_validation (bool): Whether the record is a check-only deployment.

    Returns:
        tuple: (deployment_time, pending_time) in minutes.
    """
    created_date = parse_datetime(record.get("CreatedDate"))
    start_date = parse_datetime(record.get("StartDate"))
    completed_date = parse_datetime(record.get("CompletedDate"))

    deployment_time = calculate_minutes_difference(start_date, completed_date)
    pending_time = calculate_minutes_difference(created_date, start_date)

    logger.info(
        "Validation record processed" if is_validation else "Deployment record processed",
        extra={
            "event": {
                "deployment_id": record["Id"],
                "deployed_by": record["CreatedBy"]["Name"],
                "status": record["Status"],
                "start_date": record.get("StartDate") or "",
                "completed_date": record.get("CompletedDate") or "",
                "pending_time_minutes": pending_time,
                "deployment_time_minutes": deployment_time,
                "is_validation": is_validation,
            }
        },
    )

    return deployment_time, pending_time


def parse_datetime(date_str):
    """
    Parse Salesforce datetime string into a datetime object.

    Args:
        date_str (str): Datetime string.

    Returns:
        datetime or None
    """
    if not date_str:
        return None
    return datetime.strptime(date_str, "%Y-%m-%dT%H:%M:%S.%f%z")


def calculate_minutes_difference(start, end):
    """
    Calculate the difference in minutes between two datetime objects.

    Args:
        start (datetime): Start time.
        end (datetime): End time.

    Returns:
        float: Difference in minutes, or 0.0 if inputs are None.
    """
    if start and end:
        return (end - start).total_seconds() / 60
    return 0.0


def report_deployment_metrics(totals):
    """
    Replace the deployment and validation gauges with this run's totals.

    Each (deployer, status) series counts every deployment that deployer ran
    with that status and holds their average pending and deployment times, so
    a deployment never overwrites the one before it. The gauges are cleared
    first, so a deployer or status no longer in DeployRequest drops out.

    Args:
        totals (dict): Maps (is_validation, deployed_by, status) to a dict of
            count, summed pending minutes and summed duration minutes.
    """
    for gauge in DEPLOYMENT_GAUGES + VALIDATION_GAUGES:
        gauge.clear()

    for (is_validation, deployed_by, status), total in totals.items():
        count_gauge, details_gauge, pending_gauge, time_gauge = (
            VALIDATION_GAUGES if is_validation else DEPLOYMENT_GAUGES
        )
        count = total["count"]
        labels = {"deployed_by": deployed_by, "status": status}
        count_gauge.labels(**labels).set(count)
        details_gauge.labels(**labels).set(STATUS_MAPPING.get(status, -1))
        pending_gauge.labels(**labels).set(total["pending"] / count)
        time_gauge.labels(**labels).set(total["duration"] / count)
