"""
Core Org-Level Monitoring Module

Always-on baseline functions that run regardless of preset or opt-in mode.

Functions:
    - monitor_salesforce_limits: Tracks all org limits with usage percentages
    - get_salesforce_licenses: Monitors all license types and utilization
    - get_salesforce_instance: Coordinates pod fetching and incident/maintenance checks
    - fetch_pod: Retrieves the Salesforce pod/instance name for the org
    - get_salesforce_incidents: Queries active incidents from Salesforce Trust API
    - get_salesforce_maintenances: Queries scheduled maintenance from Trust API

Data Sources:
    - Salesforce REST API /limits endpoint
    - Organization object metadata
    - UserLicense, PermissionSetLicense, TenantUsageEntitlement objects
    - Salesforce Trust Status API (configurable via SALESFORCE_STATUS_API_URL)

Environment Variables:
    - SALESFORCE_STATUS_API_URL: Base URL for Salesforce Trust status API
                                  (default: https://api.status.salesforce.com)
    - LIMIT_ALERT_THRESHOLD_PERCENT: Usage percentage at/above which a limit
                                      triggers a Slack alert, if SLACK_WEBHOOK_URL
                                      is set (default: 80)
    - LICENSE_ALERT_THRESHOLD_PERCENT: Usage percentage at/above which a user,
                                        permission set, or usage-based entitlement
                                        license triggers a Slack alert (default: 90)
"""

import os

import requests

from ..constants import REQUESTS_TIMEOUT_SECONDS
from ..logger import logger
from ..query import call_api, query_records_all, sf_timestamp_seconds
from ..slack_notify import sync_alerts
from .gauges import (
    api_usage_percentage_gauge,
    incident_gauge,
    maintenance_gauge,
    org_limit_max_gauge,
    org_limit_used_gauge,
    percent_permissionset_used_gauge,
    percent_usage_based_entitlements_used_gauge,
    percent_user_licenses_used_gauge,
    permissionset_license_expiration_gauge,
    total_permissionset_licenses_gauge,
    total_usage_based_entitlements_licenses_gauge,
    total_user_licenses_gauge,
    usage_based_entitlement_expiration_gauge,
    used_permissionset_licenses_gauge,
    used_usage_based_entitlements_licenses_gauge,
    used_user_licenses_gauge,
)
from .limits import salesforce_limits_descriptions

# Salesforce Trust Status API base URL
SALESFORCE_STATUS_API_URL = os.getenv(
    "SALESFORCE_STATUS_API_URL", "https://api.status.salesforce.com"
)
LIMIT_ALERT_THRESHOLD_PERCENT = float(os.getenv("LIMIT_ALERT_THRESHOLD_PERCENT", 80))
LICENSE_ALERT_THRESHOLD_PERCENT = float(os.getenv("LICENSE_ALERT_THRESHOLD_PERCENT", 90))


def monitor_salesforce_limits(sf):
    """
    Monitor all Salesforce limits.

    Limits at or above LIMIT_ALERT_THRESHOLD_PERCENT usage are also passed to
    sync_alerts() for Slack notification (no-op unless SLACK_WEBHOOK_URL is set).
    """
    try:
        logger.info("Getting Salesforce API limits...")
        limits = call_api(sf, lambda conn: conn.limits(), "Limits request")
        if limits is None:
            return
        limits = dict(limits)
        api_usage_percentage_gauge.clear()
        org_limit_used_gauge.clear()
        org_limit_max_gauge.clear()
        breached_limits = {}
        for limit_name, limit_data in limits.items():
            max_limit = limit_data["Max"]
            remaining = limit_data["Remaining"]
            used = max_limit - remaining

            if max_limit != 0:
                usage_percentage = (used * 100) / max_limit
                description = salesforce_limits_descriptions.get(
                    limit_name, "Description not available"
                )
                api_usage_percentage_gauge.labels(
                    limit_name=limit_name, limit_description=description
                ).set(usage_percentage)
                org_limit_used_gauge.labels(limit_name=limit_name).set(used)
                org_limit_max_gauge.labels(limit_name=limit_name).set(max_limit)

                if usage_percentage >= LIMIT_ALERT_THRESHOLD_PERCENT:
                    breached_limits[limit_name] = {
                        "title": f"{limit_name} at {usage_percentage:.1f}% of limit",
                        "message": (
                            f"{description} Used {used}/{max_limit} ({usage_percentage:.1f}%)."
                        ),
                        "severity": "critical" if usage_percentage >= 95 else "warning",
                    }
        sync_alerts("salesforce_limits", breached_limits)
    except Exception as e:
        logger.error("Error getting limits: %s", e)


def get_salesforce_licenses(sf):
    """
    Get all license data.

    User, permission set, and usage-based entitlement licenses at or above
    LICENSE_ALERT_THRESHOLD_PERCENT usage are also passed to sync_alerts()
    for Slack notification (no-op unless SLACK_WEBHOOK_URL is set).
    """
    logger.info("Getting Salesforce licenses...")
    total_user_licenses_gauge.clear()
    used_user_licenses_gauge.clear()
    percent_user_licenses_used_gauge.clear()
    percent_permissionset_used_gauge.clear()
    total_permissionset_licenses_gauge.clear()
    used_permissionset_licenses_gauge.clear()
    total_usage_based_entitlements_licenses_gauge.clear()
    used_usage_based_entitlements_licenses_gauge.clear()
    percent_usage_based_entitlements_used_gauge.clear()
    permissionset_license_expiration_gauge.clear()
    usage_based_entitlement_expiration_gauge.clear()
    breached_licenses = {}

    result_user_license = query_records_all(
        sf, "SELECT Name, Status, UsedLicenses, TotalLicenses FROM UserLicense"
    )
    for entry in result_user_license:
        status = dict(entry)["Status"]
        license_name = entry["Name"]
        total_licenses = dict(entry)["TotalLicenses"]
        used_licenses = dict(entry)["UsedLicenses"]

        total_user_licenses_gauge.labels(license_name=license_name, status=status).set(
            total_licenses
        )
        used_user_licenses_gauge.labels(license_name=license_name, status=status).set(used_licenses)

        if total_licenses != 0:
            percent_used = (used_licenses / total_licenses) * 100
            percent_user_licenses_used_gauge.labels(license_name=license_name, status=status).set(
                percent_used
            )

            if percent_used >= LICENSE_ALERT_THRESHOLD_PERCENT:
                breached_licenses[f"user_license:{license_name}"] = {
                    "title": f"User license '{license_name}' at {percent_used:.1f}% used",
                    "message": (
                        f"Used {used_licenses}/{total_licenses} "
                        f"({percent_used:.1f}%). Status: {status}."
                    ),
                    "severity": "critical" if percent_used >= 95 else "warning",
                }

    result_perm_set_license = query_records_all(
        sf,
        "SELECT MasterLabel, Status, ExpirationDate, TotalLicenses, UsedLicenses FROM PermissionSetLicense",
    )
    for entry in result_perm_set_license:
        status = dict(entry)["Status"]
        license_name = entry["MasterLabel"]
        total_licenses = dict(entry)["TotalLicenses"]
        used_licenses = dict(entry)["UsedLicenses"]
        expiration_date = dict(entry)["ExpirationDate"]

        total_permissionset_licenses_gauge.labels(license_name=license_name, status=status).set(
            total_licenses
        )
        used_permissionset_licenses_gauge.labels(license_name=license_name, status=status).set(
            used_licenses
        )
        expires = sf_timestamp_seconds(expiration_date)
        if expires is not None:
            permissionset_license_expiration_gauge.labels(
                license_name=license_name, status=status
            ).set(expires)

        if total_licenses != 0:
            percent_used = (used_licenses / total_licenses) * 100
            percent_permissionset_used_gauge.labels(license_name=license_name, status=status).set(
                percent_used
            )

            if percent_used >= LICENSE_ALERT_THRESHOLD_PERCENT:
                breached_licenses[f"permset_license:{license_name}"] = {
                    "title": (
                        f"Permission set license '{license_name}' at {percent_used:.1f}% used"
                    ),
                    "message": (
                        f"Used {used_licenses}/{total_licenses} "
                        f"({percent_used:.1f}%). Status: {status}, expires: "
                        f"{expiration_date}."
                    ),
                    "severity": "critical" if percent_used >= 95 else "warning",
                }

    result_usage_based_entitlements = query_records_all(
        sf,
        "SELECT MasterLabel, AmountUsed, CurrentAmountAllowed, EndDate FROM TenantUsageEntitlement",
    )
    for entry in result_usage_based_entitlements:
        license_name = dict(entry)["MasterLabel"]
        total_licenses = dict(entry)["CurrentAmountAllowed"]
        used_licenses = dict(entry)["AmountUsed"]
        expiration_date = dict(entry)["EndDate"]

        total_usage_based_entitlements_licenses_gauge.labels(license_name=license_name).set(
            total_licenses
        )
        expires = sf_timestamp_seconds(expiration_date)
        if expires is not None:
            usage_based_entitlement_expiration_gauge.labels(license_name=license_name).set(expires)
        if used_licenses:
            used_usage_based_entitlements_licenses_gauge.labels(license_name=license_name).set(
                used_licenses
            )

        if total_licenses != 0 and used_licenses is not None:
            percent_used = (used_licenses / total_licenses) * 100
            percent_usage_based_entitlements_used_gauge.labels(license_name=license_name).set(
                percent_used
            )

            if percent_used >= LICENSE_ALERT_THRESHOLD_PERCENT:
                breached_licenses[f"usage_entitlement:{license_name}"] = {
                    "title": (
                        f"Usage-based entitlement '{license_name}' at {percent_used:.1f}% used"
                    ),
                    "message": (
                        f"Used {used_licenses}/{total_licenses} "
                        f"({percent_used:.1f}%). Expires: {expiration_date}."
                    ),
                    "severity": "critical" if percent_used >= 95 else "warning",
                }

    sync_alerts("salesforce_licenses", breached_licenses)


def fetch_pod(instance):
    """
    Fetch the Salesforce pod for a given instance.
    """
    result = query_records_all(instance, "Select FIELDS(ALL) From Organization LIMIT 1")
    return result[0]["InstanceName"]


def get_salesforce_instance(sf):
    """
    Get instance info.
    """
    logger.info("Getting Salesforce instance info for Production...")
    try:
        pod = fetch_pod(sf)
        get_salesforce_incidents("Production", pod)
        get_salesforce_maintenances({"Production": pod})
    except requests.RequestException as e:
        logger.error("Error getting Salesforce instance status: %s", e)
    except Exception as e:
        logger.error("Error getting pod or incidents: %s", e)


def get_salesforce_incidents(org, instancepod):
    """
    Get all open incidents against the org.

    Active incidents on this pod are also passed to sync_alerts() for Slack
    notification (no-op unless SLACK_WEBHOOK_URL is set) — one alert per
    incident, opened when it first appears here and resolved once it drops
    off the Trust API's active list.
    """
    try:
        response = requests.get(
            f"{SALESFORCE_STATUS_API_URL}/v1/incidents/active",
            timeout=REQUESTS_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        incidents = response.json()
        incident_gauge.clear()
        incident_cnt = 0
        active_incidents = {}

        for element in incidents:
            try:
                incident_id = element.get("id", "unknown")
                severity = element["IncidentImpacts"][0].get("severity", "unknown")
                pods = (
                    str(element["instanceKeys"]).replace("'", "").replace("[", "").replace("]", "")
                )

                if instancepod in pods:
                    incident_gauge.labels(
                        environment=org,
                        pod=instancepod,
                        severity=severity,
                        incident_id=incident_id,
                    ).set(1)
                    incident_cnt += 1
                    active_incidents[incident_id] = {
                        "title": f"Salesforce incident on pod {instancepod}",
                        "message": (
                            f"Active incident {incident_id} impacting pod "
                            f"{instancepod}, severity: {severity}."
                        ),
                        "severity": (
                            "critical"
                            if str(severity).lower() in ("major", "critical")
                            else "warning"
                        ),
                    }
            except (KeyError, IndexError) as e:
                logger.warning("Error processing incident element: %s", e)

        if incident_cnt == 0:
            incident_gauge.labels(
                environment=org, pod=instancepod, severity="ok", incident_id=None
            ).set(0)

        sync_alerts("salesforce_incidents", active_incidents)

    except requests.RequestException as e:
        logger.error("Error fetching incidents: %s", e)


def get_salesforce_maintenances(pod_map):
    """
    Get all scheduled maintenance details for the Production org only.
    """
    try:
        response = requests.get(
            f"{SALESFORCE_STATUS_API_URL}/v1/maintenances",
            timeout=REQUESTS_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        maintenance_data = response.json()

        pod_map_reversed = {v: k for k, v in pod_map.items()}
        maintenance_gauge.clear()

        for maintenance in maintenance_data:
            instance_keys = maintenance.get("instanceKeys", [])

            for pod in instance_keys:
                if pod in pod_map_reversed:
                    status = maintenance["message"].get("eventStatus", "unknown")
                    if str(status).lower() in ("scheduled", "in progress"):
                        pod_name = pod_map_reversed[pod]
                        maintenance_id = maintenance["id"]
                        planned_start_time = maintenance.get("plannedStartTime", "unknown")
                        planned_end_time = maintenance.get("plannedEndTime", "unknown")
                        maintenance_gauge.labels(
                            environment=pod_name,
                            maintenance_id=maintenance_id,
                            status=status,
                            planned_start_time=planned_start_time,
                            planned_end_time=planned_end_time,
                        ).set(1)

    except requests.RequestException as e:
        logger.error("Error fetching maintenance data: %s", e)
