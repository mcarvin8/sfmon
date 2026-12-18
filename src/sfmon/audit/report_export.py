"""
Report Export Monitoring Module

This module monitors Salesforce report export activity by analyzing ReportExport
EventLogFile records. It tracks which users are exporting reports, what types of
reports are being exported, and when exports occur. This is useful for compliance,
data security, and usage pattern analysis.

Monitoring Focus:
    - User-level report export activity
    - Report types being exported
    - Export frequency and timing patterns
    - Sensitive report identification

Functions:
    - hourly_report_export_records: Processes last hour's report export logs

Process Flow:
    1. Query hourly ReportExport EventLogFile
    2. Parse log CSV to extract export events
    3. Extract report ID from URI field
    4. Query Report object for report details (name, type)
    5. Expose metrics with user and report context

Metrics Exposed:
    - user_name: User who exported the report
    - timestamp: When the export occurred
    - report_name: Friendly name of the exported report
    - report_type_api_name: Report type for categorization

Use Cases:
    - Compliance auditing for data exports
    - Identifying frequently exported reports
    - Detecting unusual export patterns
    - Monitoring access to sensitive reports
    - Tracking report usage for optimization

Alert Triggers:
    - High-frequency exports by single user
    - Exports of sensitive report types
    - Exports outside business hours
    - Unusual export patterns
"""

from ..log_parser import parse_logs
from ..logger import logger
from ..query import query_records_all
from .gauges import hourly_report_export_metric
from .utils import get_user_name


def hourly_report_export_records(sf):
    """
    Query and expose report export details
    """
    logger.info("Getting report export records...")

    try:
        hourly_report_export_metric.clear()
        log_query = "SELECT Id FROM EventLogFile WHERE EventType = 'ReportExport' and Interval = 'Hourly' ORDER BY LogDate DESC LIMIT 1"

        # parse_logs returns None when the org has no log for the hour (or no Event Monitoring).
        api_log_records = parse_logs(sf, log_query) or []

        for row in api_log_records:
            user_name = get_user_name(sf, row["USER_ID"])
            timestamp = row["TIMESTAMP_DERIVED"]

            modified_id = row["URI"][1:] if row["URI"].startswith("/") else row["URI"]

            # Add validation for the report ID format (15 or 18 alphanumeric)
            if (
                not modified_id
                or len(modified_id) < 15
                or not modified_id.isalnum()
                or len(modified_id) not in (15, 18)
            ):
                logger.warning("Invalid report ID format: %s", modified_id)
                continue

            # SOQL; modified_id validated as Salesforce Id format (B608)
            report_detail_query = (
                f"SELECT Id, Name, ReportTypeApiName FROM Report WHERE Id = '{modified_id}'"  # nosec B608
            )
            result = query_records_all(sf, report_detail_query)
            report_name = result[0].get("Name") if result and len(result) > 0 else None
            report_type_api_name = (
                result[0].get("ReportTypeApiName") if result and len(result) > 0 else None
            )

            logger.info(
                "Report export detected",
                extra={
                    "event": {
                        "user_name": user_name,
                        "timestamp": timestamp,
                        "report_id": modified_id,
                        "report_name": report_name,
                        "report_type_api_name": report_type_api_name,
                    }
                },
            )
            hourly_report_export_metric.labels(
                report_type_api_name=report_type_api_name or "Unknown",
            ).inc()
    # pylint: disable=broad-except
    except Exception as e:
        logger.error("An error occurred in report_export_records : %s", e)
