"""Unit tests for core/overall_sf_org.py – SF and requests are mocked."""

from unittest.mock import MagicMock, patch

import pytest
import responses as responses_lib

TRUST_API = "https://api.status.salesforce.com"


class TestMonitorSalesforceLimits:
    def test_sets_gauge_for_each_limit(self, mock_sf):
        from sfmon.core.overall_sf_org import monitor_salesforce_limits

        mock_sf.limits.return_value = {
            "DailyApiRequests": {"Max": 15000, "Remaining": 14000},
            "DataStorageMB": {"Max": 5120, "Remaining": 4096},
        }
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.api_usage_percentage_gauge", mock_gauge):
            monitor_salesforce_limits(mock_sf)
        assert mock_gauge.labels.call_count == 2

    def test_used_and_max_are_gauges_so_usage_changes_keep_one_series(self, mock_sf):
        from sfmon.core.gauges import (
            api_usage_percentage_gauge,
            org_limit_max_gauge,
            org_limit_used_gauge,
        )
        from sfmon.core.overall_sf_org import monitor_salesforce_limits
        from sfmon.org_gauge import set_current_org

        def series(gauge):
            return {
                dict(key)["limit_name"]: value
                for key, value in gauge._snapshot()
                if dict(key)["org"] == "limits-test"
            }

        set_current_org("limits-test")
        for remaining in (14000, 13500, 13000):
            mock_sf.limits.return_value = {
                "DailyApiRequests": {"Max": 15000, "Remaining": remaining}
            }
            monitor_salesforce_limits(mock_sf)

        assert series(org_limit_used_gauge) == {"DailyApiRequests": 2000}
        assert series(org_limit_max_gauge) == {"DailyApiRequests": 15000}
        assert series(api_usage_percentage_gauge) == pytest.approx(
            {"DailyApiRequests": 2000 * 100 / 15000}
        )
        labels = {k for key, _ in api_usage_percentage_gauge._snapshot() for k, _ in key}
        assert labels == {"org", "limit_name", "limit_description"}

    def test_skips_zero_max_limit(self, mock_sf):
        from sfmon.core.overall_sf_org import monitor_salesforce_limits

        mock_sf.limits.return_value = {
            "ZeroLimit": {"Max": 0, "Remaining": 0},
        }
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.api_usage_percentage_gauge", mock_gauge):
            monitor_salesforce_limits(mock_sf)
        mock_gauge.labels.assert_not_called()

    def test_handles_exception_gracefully(self, mock_sf):
        from sfmon.core.overall_sf_org import monitor_salesforce_limits

        mock_sf.limits.side_effect = RuntimeError("API down")
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.api_usage_percentage_gauge", mock_gauge):
            monitor_salesforce_limits(mock_sf)  # Should not raise

    def test_expired_session_reauths_and_sets_gauges_in_same_run(self, mock_sf):
        from simple_salesforce.exceptions import SalesforceExpiredSession

        from sfmon.core.overall_sf_org import monitor_salesforce_limits

        mock_sf.limits.side_effect = SalesforceExpiredSession(
            "https://example.com", 401, "Expired", "EXPIRED"
        )
        recovered_sf = MagicMock()
        recovered_sf.limits.return_value = {"DailyApiRequests": {"Max": 1000, "Remaining": 750}}
        mock_gauge = MagicMock()
        with (
            patch("sfmon.query.get_current_org", return_value="prod"),
            patch("sfmon.orgs.reconnect", return_value=recovered_sf) as mock_reconnect,
            patch("sfmon.core.overall_sf_org.api_usage_percentage_gauge", mock_gauge),
        ):
            monitor_salesforce_limits(mock_sf)
        mock_reconnect.assert_called_once_with("prod", stale=mock_sf)
        mock_gauge.labels.return_value.set.assert_called_once_with(25.0)

    def test_failed_request_keeps_previous_series_and_counts_error(self, mock_sf):
        from sfmon import self_metrics
        from sfmon.core.overall_sf_org import monitor_salesforce_limits

        mock_sf.limits.side_effect = RuntimeError("API down")
        mock_gauge = MagicMock()
        self_metrics.start_job_run()
        with patch("sfmon.core.overall_sf_org.api_usage_percentage_gauge", mock_gauge):
            monitor_salesforce_limits(mock_sf)
        mock_gauge.clear.assert_not_called()
        assert self_metrics.query_error_count() == 1

    def test_usage_percentage_calculation(self, mock_sf):
        from sfmon.core.overall_sf_org import monitor_salesforce_limits

        mock_sf.limits.return_value = {
            "DailyApiRequests": {"Max": 1000, "Remaining": 750},
        }
        captured = {}
        mock_gauge = MagicMock()
        mock_gauge.labels.return_value.set.side_effect = lambda v: captured.update({"pct": v})
        with patch("sfmon.core.overall_sf_org.api_usage_percentage_gauge", mock_gauge):
            monitor_salesforce_limits(mock_sf)
        assert captured["pct"] == pytest.approx(25.0)

    def test_syncs_alerts_with_breached_limits_above_threshold(self, mock_sf):
        from sfmon.core.overall_sf_org import monitor_salesforce_limits

        mock_sf.limits.return_value = {
            "DailyApiRequests": {"Max": 1000, "Remaining": 100},  # 90% used
            "DataStorageMB": {"Max": 1000, "Remaining": 900},  # 10% used
        }
        with (
            patch("sfmon.core.overall_sf_org.api_usage_percentage_gauge"),
            patch("sfmon.core.overall_sf_org.sync_alerts") as mock_sync,
        ):
            monitor_salesforce_limits(mock_sf)
        mock_sync.assert_called_once()
        category, breached = mock_sync.call_args.args
        assert category == "salesforce_limits"
        assert set(breached) == {"DailyApiRequests"}
        assert breached["DailyApiRequests"]["severity"] == "warning"

    def test_marks_critical_severity_at_95_percent(self, mock_sf):
        from sfmon.core.overall_sf_org import monitor_salesforce_limits

        mock_sf.limits.return_value = {
            "DailyApiRequests": {"Max": 1000, "Remaining": 40},  # 96% used
        }
        with (
            patch("sfmon.core.overall_sf_org.api_usage_percentage_gauge"),
            patch("sfmon.core.overall_sf_org.sync_alerts") as mock_sync,
        ):
            monitor_salesforce_limits(mock_sf)
        _, breached = mock_sync.call_args.args
        assert breached["DailyApiRequests"]["severity"] == "critical"

    def test_syncs_empty_alerts_when_nothing_breached(self, mock_sf):
        from sfmon.core.overall_sf_org import monitor_salesforce_limits

        mock_sf.limits.return_value = {
            "DailyApiRequests": {"Max": 1000, "Remaining": 900},  # 10% used
        }
        with (
            patch("sfmon.core.overall_sf_org.api_usage_percentage_gauge"),
            patch("sfmon.core.overall_sf_org.sync_alerts") as mock_sync,
        ):
            monitor_salesforce_limits(mock_sf)
        mock_sync.assert_called_once_with("salesforce_limits", {})

    def test_custom_threshold_constant(self, mock_sf):
        import sfmon.core.overall_sf_org as overall_sf_org

        mock_sf.limits.return_value = {
            "DailyApiRequests": {"Max": 1000, "Remaining": 550},  # 45% used
        }
        with (
            patch.object(overall_sf_org, "LIMIT_ALERT_THRESHOLD_PERCENT", 50),
            patch.object(overall_sf_org, "api_usage_percentage_gauge"),
            patch.object(overall_sf_org, "sync_alerts") as mock_sync,
        ):
            overall_sf_org.monitor_salesforce_limits(mock_sf)
        mock_sync.assert_called_once_with("salesforce_limits", {})


class TestGetSalesforceLicenses:
    def test_user_licenses_processed(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_licenses

        user_lic = [
            {"Name": "Salesforce", "Status": "Active", "TotalLicenses": 100, "UsedLicenses": 40}
        ]
        perm_lic = []
        usage_lic = []

        with (
            patch(
                "sfmon.core.overall_sf_org.query_records_all",
                side_effect=[user_lic, perm_lic, usage_lic],
            ),
            patch("sfmon.core.overall_sf_org.total_user_licenses_gauge") as m_total,
            patch("sfmon.core.overall_sf_org.used_user_licenses_gauge") as m_used,
            patch("sfmon.core.overall_sf_org.percent_user_licenses_used_gauge") as m_pct,
            patch("sfmon.core.overall_sf_org.total_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_permissionset_used_gauge"),
            patch("sfmon.core.overall_sf_org.total_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_usage_based_entitlements_used_gauge"),
        ):
            get_salesforce_licenses(mock_sf)

        m_total.labels.assert_called_once()
        m_used.labels.assert_called_once()
        m_pct.labels.assert_called_once()

    def test_zero_total_licenses_skips_percent(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_licenses

        user_lic = [{"Name": "Chatter", "Status": "Active", "TotalLicenses": 0, "UsedLicenses": 0}]

        with (
            patch("sfmon.core.overall_sf_org.query_records_all", side_effect=[user_lic, [], []]),
            patch("sfmon.core.overall_sf_org.total_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_user_licenses_used_gauge") as m_pct,
            patch("sfmon.core.overall_sf_org.total_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_permissionset_used_gauge"),
            patch("sfmon.core.overall_sf_org.total_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_usage_based_entitlements_used_gauge"),
        ):
            get_salesforce_licenses(mock_sf)

        m_pct.labels.assert_not_called()

    def test_syncs_alerts_across_all_three_license_types(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_licenses

        user_lic = [
            {"Name": "Salesforce", "Status": "Active", "TotalLicenses": 100, "UsedLicenses": 95}
        ]
        perm_lic = [
            {
                "MasterLabel": "Sales Cloud PSL",
                "Status": "Active",
                "ExpirationDate": None,
                "TotalLicenses": 50,
                "UsedLicenses": 46,  # 92% used
            }
        ]
        usage_lic = [
            {
                "MasterLabel": "CDP Credits",
                "AmountUsed": 999,
                "CurrentAmountAllowed": 1000,
                "EndDate": "2026-12-31",
            }
        ]
        with (
            patch(
                "sfmon.core.overall_sf_org.query_records_all",
                side_effect=[user_lic, perm_lic, usage_lic],
            ),
            patch("sfmon.core.overall_sf_org.total_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_user_licenses_used_gauge"),
            patch("sfmon.core.overall_sf_org.total_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_permissionset_used_gauge"),
            patch("sfmon.core.overall_sf_org.total_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_usage_based_entitlements_used_gauge"),
            patch("sfmon.core.overall_sf_org.sync_alerts") as mock_sync,
        ):
            get_salesforce_licenses(mock_sf)

        mock_sync.assert_called_once()
        category, breached = mock_sync.call_args.args
        assert category == "salesforce_licenses"
        assert set(breached) == {
            "user_license:Salesforce",
            "permset_license:Sales Cloud PSL",
            "usage_entitlement:CDP Credits",
        }
        # 95% used -> critical; 80%/99.9% used -> below/at threshold checks below
        assert breached["user_license:Salesforce"]["severity"] == "critical"
        assert breached["permset_license:Sales Cloud PSL"]["severity"] == "warning"
        assert breached["usage_entitlement:CDP Credits"]["severity"] == "critical"

    def test_syncs_empty_alerts_when_nothing_breached(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_licenses

        user_lic = [
            {"Name": "Salesforce", "Status": "Active", "TotalLicenses": 100, "UsedLicenses": 10}
        ]

        with (
            patch("sfmon.core.overall_sf_org.query_records_all", side_effect=[user_lic, [], []]),
            patch("sfmon.core.overall_sf_org.total_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_user_licenses_used_gauge"),
            patch("sfmon.core.overall_sf_org.total_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_permissionset_used_gauge"),
            patch("sfmon.core.overall_sf_org.total_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_usage_based_entitlements_used_gauge"),
            patch("sfmon.core.overall_sf_org.sync_alerts") as mock_sync,
        ):
            get_salesforce_licenses(mock_sf)

        mock_sync.assert_called_once_with("salesforce_licenses", {})

    def test_custom_license_threshold_constant(self, mock_sf):
        import sfmon.core.overall_sf_org as overall_sf_org

        user_lic = [
            {"Name": "Salesforce", "Status": "Active", "TotalLicenses": 100, "UsedLicenses": 55}
        ]

        with (
            patch("sfmon.core.overall_sf_org.query_records_all", side_effect=[user_lic, [], []]),
            patch.object(overall_sf_org, "LICENSE_ALERT_THRESHOLD_PERCENT", 50),
            patch.object(overall_sf_org, "total_user_licenses_gauge"),
            patch.object(overall_sf_org, "used_user_licenses_gauge"),
            patch.object(overall_sf_org, "percent_user_licenses_used_gauge"),
            patch.object(overall_sf_org, "total_permissionset_licenses_gauge"),
            patch.object(overall_sf_org, "used_permissionset_licenses_gauge"),
            patch.object(overall_sf_org, "percent_permissionset_used_gauge"),
            patch.object(overall_sf_org, "total_usage_based_entitlements_licenses_gauge"),
            patch.object(overall_sf_org, "used_usage_based_entitlements_licenses_gauge"),
            patch.object(overall_sf_org, "percent_usage_based_entitlements_used_gauge"),
            patch.object(overall_sf_org, "sync_alerts") as mock_sync,
        ):
            overall_sf_org.get_salesforce_licenses(mock_sf)

        _, breached = mock_sync.call_args.args
        assert set(breached) == {"user_license:Salesforce"}


class TestFetchPod:
    def test_returns_instance_name(self, mock_sf):
        from sfmon.core.overall_sf_org import fetch_pod

        records = [{"InstanceName": "NA1"}]
        with patch("sfmon.core.overall_sf_org.query_records_all", return_value=records):
            result = fetch_pod(mock_sf)
        assert result == "NA1"


class TestGetSalesforceIncidents:
    @responses_lib.activate
    def test_no_incidents_sets_ok_gauge(self):
        from sfmon.core.overall_sf_org import get_salesforce_incidents

        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/incidents/active",
            json=[],
            status=200,
        )
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.incident_gauge", mock_gauge):
            get_salesforce_incidents("Production", "NA1")
        mock_gauge.labels.assert_called_once_with(
            environment="Production", pod="NA1", severity="ok", incident_id=None
        )
        mock_gauge.labels().set.assert_called_once_with(0)

    @responses_lib.activate
    def test_matching_incident_sets_gauge_to_one(self):
        from sfmon.core.overall_sf_org import get_salesforce_incidents

        incidents = [
            {
                "id": "INC-001",
                "instanceKeys": ["NA1", "NA2"],
                "IncidentImpacts": [{"severity": "major"}],
            }
        ]
        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/incidents/active",
            json=incidents,
            status=200,
        )
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.incident_gauge", mock_gauge):
            get_salesforce_incidents("Production", "NA1")
        mock_gauge.labels.assert_called_once_with(
            environment="Production", pod="NA1", severity="major", incident_id="INC-001"
        )
        mock_gauge.labels().set.assert_called_once_with(1)

    @responses_lib.activate
    def test_non_matching_pod_sets_ok(self):
        from sfmon.core.overall_sf_org import get_salesforce_incidents

        incidents = [
            {
                "id": "INC-002",
                "instanceKeys": ["EU1"],
                "IncidentImpacts": [{"severity": "minor"}],
            }
        ]
        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/incidents/active",
            json=incidents,
            status=200,
        )
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.incident_gauge", mock_gauge):
            get_salesforce_incidents("Production", "NA1")
        mock_gauge.labels.assert_called_with(
            environment="Production", pod="NA1", severity="ok", incident_id=None
        )

    @responses_lib.activate
    def test_handles_request_error(self):
        import requests as req_lib

        from sfmon.core.overall_sf_org import get_salesforce_incidents

        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/incidents/active",
            body=req_lib.exceptions.ConnectionError("network error"),
        )
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.incident_gauge", mock_gauge):
            get_salesforce_incidents("Production", "NA1")  # Should not raise

    @responses_lib.activate
    def test_matching_incident_syncs_alert(self):
        from sfmon.core.overall_sf_org import get_salesforce_incidents

        incidents = [
            {
                "id": "INC-001",
                "instanceKeys": ["NA1"],
                "IncidentImpacts": [{"severity": "major"}],
            }
        ]
        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/incidents/active",
            json=incidents,
            status=200,
        )
        with (
            patch("sfmon.core.overall_sf_org.incident_gauge"),
            patch("sfmon.core.overall_sf_org.sync_alerts") as mock_sync,
        ):
            get_salesforce_incidents("Production", "NA1")
        mock_sync.assert_called_once()
        category, active = mock_sync.call_args.args
        assert category == "salesforce_incidents"
        assert set(active) == {"INC-001"}
        assert active["INC-001"]["severity"] == "critical"
        assert "NA1" in active["INC-001"]["title"]

    @responses_lib.activate
    def test_minor_severity_maps_to_warning(self):
        from sfmon.core.overall_sf_org import get_salesforce_incidents

        incidents = [
            {
                "id": "INC-003",
                "instanceKeys": ["NA1"],
                "IncidentImpacts": [{"severity": "minor"}],
            }
        ]
        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/incidents/active",
            json=incidents,
            status=200,
        )
        with (
            patch("sfmon.core.overall_sf_org.incident_gauge"),
            patch("sfmon.core.overall_sf_org.sync_alerts") as mock_sync,
        ):
            get_salesforce_incidents("Production", "NA1")
        _, active = mock_sync.call_args.args
        assert active["INC-003"]["severity"] == "warning"

    @responses_lib.activate
    def test_no_matching_incidents_syncs_empty_alerts(self):
        from sfmon.core.overall_sf_org import get_salesforce_incidents

        incidents = [
            {
                "id": "INC-002",
                "instanceKeys": ["EU1"],
                "IncidentImpacts": [{"severity": "minor"}],
            }
        ]
        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/incidents/active",
            json=incidents,
            status=200,
        )
        with (
            patch("sfmon.core.overall_sf_org.incident_gauge"),
            patch("sfmon.core.overall_sf_org.sync_alerts") as mock_sync,
        ):
            get_salesforce_incidents("Production", "NA1")
        mock_sync.assert_called_once_with("salesforce_incidents", {})

    @responses_lib.activate
    def test_request_error_does_not_sync_alerts(self):
        import requests as req_lib

        from sfmon.core.overall_sf_org import get_salesforce_incidents

        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/incidents/active",
            body=req_lib.exceptions.ConnectionError("network error"),
        )
        with (
            patch("sfmon.core.overall_sf_org.incident_gauge"),
            patch("sfmon.core.overall_sf_org.sync_alerts") as mock_sync,
        ):
            get_salesforce_incidents("Production", "NA1")
        mock_sync.assert_not_called()


class TestGetSalesforceMaintenances:
    @responses_lib.activate
    def test_scheduled_maintenance_sets_gauge(self):
        from sfmon.core.overall_sf_org import get_salesforce_maintenances

        maintenance_data = [
            {
                "id": "MAINT-001",
                "instanceKeys": ["NA1"],
                "message": {"eventStatus": "Scheduled"},
                "plannedStartTime": "2024-02-01T02:00:00Z",
                "plannedEndTime": "2024-02-01T04:00:00Z",
            }
        ]
        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/maintenances",
            json=maintenance_data,
            status=200,
        )
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.maintenance_gauge", mock_gauge):
            get_salesforce_maintenances({"Production": "NA1"})
        mock_gauge.labels.assert_called_once()
        mock_gauge.labels().set.assert_called_once_with(1)

    @responses_lib.activate
    def test_completed_maintenance_skipped(self):
        from sfmon.core.overall_sf_org import get_salesforce_maintenances

        maintenance_data = [
            {
                "id": "MAINT-002",
                "instanceKeys": ["NA1"],
                "message": {"eventStatus": "Completed"},
                "plannedStartTime": "2024-01-01T02:00:00Z",
                "plannedEndTime": "2024-01-01T04:00:00Z",
            }
        ]
        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/maintenances",
            json=maintenance_data,
            status=200,
        )
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.maintenance_gauge", mock_gauge):
            get_salesforce_maintenances({"Production": "NA1"})
        mock_gauge.labels.assert_not_called()

    @responses_lib.activate
    def test_non_matching_pod_skipped(self):
        from sfmon.core.overall_sf_org import get_salesforce_maintenances

        maintenance_data = [
            {
                "id": "MAINT-003",
                "instanceKeys": ["EU1"],
                "message": {"eventStatus": "Scheduled"},
            }
        ]
        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/maintenances",
            json=maintenance_data,
            status=200,
        )
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.maintenance_gauge", mock_gauge):
            get_salesforce_maintenances({"Production": "NA1"})
        mock_gauge.labels.assert_not_called()


class TestGetSalesforcePermSetAndUsageEntitlements:
    def test_perm_set_licenses_processed(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_licenses

        user_lic = []
        perm_lic = [
            {
                "MasterLabel": "Sales Cloud",
                "Status": "Active",
                "TotalLicenses": 50,
                "UsedLicenses": 20,
                "ExpirationDate": "2025-01-01",
            }
        ]
        usage_lic = []
        with (
            patch(
                "sfmon.core.overall_sf_org.query_records_all",
                side_effect=[user_lic, perm_lic, usage_lic],
            ),
            patch("sfmon.core.overall_sf_org.total_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_user_licenses_used_gauge"),
            patch("sfmon.core.overall_sf_org.total_permissionset_licenses_gauge") as m_total_ps,
            patch("sfmon.core.overall_sf_org.used_permissionset_licenses_gauge") as m_used_ps,
            patch("sfmon.core.overall_sf_org.percent_permissionset_used_gauge") as m_pct_ps,
            patch("sfmon.core.overall_sf_org.total_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_usage_based_entitlements_used_gauge"),
        ):
            get_salesforce_licenses(mock_sf)
        m_total_ps.labels.assert_called_once()
        m_used_ps.labels.assert_called_once()
        m_pct_ps.labels.assert_called_once()

    def test_usage_based_entitlements_processed(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_licenses

        usage_lic = [
            {
                "MasterLabel": "API Calls",
                "CurrentAmountAllowed": 1000,
                "AmountUsed": 300,
                "EndDate": "2025-12-31",
            }
        ]
        with (
            patch("sfmon.core.overall_sf_org.query_records_all", side_effect=[[], [], usage_lic]),
            patch("sfmon.core.overall_sf_org.total_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_user_licenses_used_gauge"),
            patch("sfmon.core.overall_sf_org.total_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_permissionset_used_gauge"),
            patch(
                "sfmon.core.overall_sf_org.total_usage_based_entitlements_licenses_gauge"
            ) as m_total_ube,
            patch(
                "sfmon.core.overall_sf_org.used_usage_based_entitlements_licenses_gauge"
            ) as m_used_ube,
            patch(
                "sfmon.core.overall_sf_org.percent_usage_based_entitlements_used_gauge"
            ) as m_pct_ube,
        ):
            get_salesforce_licenses(mock_sf)
        m_total_ube.labels.assert_called_once()
        m_used_ube.labels.assert_called_once()
        m_pct_ube.labels.assert_called_once()

    def test_zero_usage_entitlement_skips_percent(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_licenses

        usage_lic = [
            {
                "MasterLabel": "API Calls",
                "CurrentAmountAllowed": 0,
                "AmountUsed": None,
                "EndDate": "2025-12-31",
            }
        ]
        with (
            patch("sfmon.core.overall_sf_org.query_records_all", side_effect=[[], [], usage_lic]),
            patch("sfmon.core.overall_sf_org.total_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_user_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_user_licenses_used_gauge"),
            patch("sfmon.core.overall_sf_org.total_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_permissionset_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.percent_permissionset_used_gauge"),
            patch("sfmon.core.overall_sf_org.total_usage_based_entitlements_licenses_gauge"),
            patch("sfmon.core.overall_sf_org.used_usage_based_entitlements_licenses_gauge"),
            patch(
                "sfmon.core.overall_sf_org.percent_usage_based_entitlements_used_gauge"
            ) as m_pct_ube,
        ):
            get_salesforce_licenses(mock_sf)
        m_pct_ube.labels.assert_not_called()


class TestLicenseGaugeLabels:
    """Used, total and expiration date used to be labels on the percent gauges,
    so every change in seat usage started a new series."""

    def test_percent_gauges_carry_only_name_and_status(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_licenses

        user_lic = [
            {"Name": "Salesforce", "Status": "Active", "TotalLicenses": 10, "UsedLicenses": 4}
        ]
        perm_lic = [
            {
                "MasterLabel": "Sales Cloud",
                "Status": "Active",
                "TotalLicenses": 50,
                "UsedLicenses": 20,
                "ExpirationDate": "2027-01-01",
            }
        ]
        usage_lic = [
            {
                "MasterLabel": "API Calls",
                "CurrentAmountAllowed": 1000,
                "AmountUsed": 300,
                "EndDate": "2026-12-31",
            }
        ]
        with (
            patch(
                "sfmon.core.overall_sf_org.query_records_all",
                side_effect=[user_lic, perm_lic, usage_lic],
            ),
            patch("sfmon.core.overall_sf_org.percent_user_licenses_used_gauge") as m_user,
            patch("sfmon.core.overall_sf_org.percent_permissionset_used_gauge") as m_ps,
            patch("sfmon.core.overall_sf_org.percent_usage_based_entitlements_used_gauge") as m_ube,
            patch("sfmon.core.overall_sf_org.permissionset_license_expiration_gauge") as m_ps_exp,
            patch(
                "sfmon.core.overall_sf_org.usage_based_entitlement_expiration_gauge"
            ) as m_ube_exp,
            patch("sfmon.core.overall_sf_org.sync_alerts"),
        ):
            get_salesforce_licenses(mock_sf)
        m_user.labels.assert_called_once_with(license_name="Salesforce", status="Active")
        m_user.labels().set.assert_called_once_with(40.0)
        m_ps.labels.assert_called_once_with(license_name="Sales Cloud", status="Active")
        m_ube.labels.assert_called_once_with(license_name="API Calls")
        m_ps_exp.labels.assert_called_once_with(license_name="Sales Cloud", status="Active")
        m_ps_exp.labels().set.assert_called_once_with(1798761600.0)  # 2027-01-01T00:00Z
        m_ube_exp.labels.assert_called_once_with(license_name="API Calls")
        m_ube_exp.labels().set.assert_called_once_with(1798675200.0)  # 2026-12-31T00:00Z
        m_ps_exp.clear.assert_called_once()
        m_ube_exp.clear.assert_called_once()

    def test_no_expiration_date_has_no_series(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_licenses

        perm_lic = [
            {
                "MasterLabel": "Sales Cloud",
                "Status": "Active",
                "TotalLicenses": 50,
                "UsedLicenses": 20,
                "ExpirationDate": None,
            }
        ]
        with (
            patch("sfmon.core.overall_sf_org.query_records_all", side_effect=[[], perm_lic, []]),
            patch("sfmon.core.overall_sf_org.permissionset_license_expiration_gauge") as m_ps_exp,
            patch("sfmon.core.overall_sf_org.sync_alerts"),
        ):
            get_salesforce_licenses(mock_sf)
        m_ps_exp.labels.assert_not_called()


class TestGetSalesforceInstance:
    def test_successful_instance_fetch(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_instance

        with (
            patch("sfmon.core.overall_sf_org.fetch_pod", return_value="NA1") as m_pod,
            patch("sfmon.core.overall_sf_org.get_salesforce_incidents") as m_inc,
            patch("sfmon.core.overall_sf_org.get_salesforce_maintenances") as m_maint,
        ):
            get_salesforce_instance(mock_sf)
        m_pod.assert_called_once_with(mock_sf)
        m_inc.assert_called_once_with("Production", "NA1")
        m_maint.assert_called_once_with({"Production": "NA1"})

    def test_handles_exception(self, mock_sf):
        from sfmon.core.overall_sf_org import get_salesforce_instance

        with patch("sfmon.core.overall_sf_org.fetch_pod", side_effect=RuntimeError("fail")):
            get_salesforce_instance(mock_sf)  # Should not raise

    def test_handles_requests_exception(self, mock_sf):
        import requests

        from sfmon.core.overall_sf_org import get_salesforce_instance

        with patch(
            "sfmon.core.overall_sf_org.fetch_pod",
            side_effect=requests.RequestException("conn error"),
        ):
            get_salesforce_instance(mock_sf)  # Should not raise


class TestGetSalesforceIncidentsEdgeCases:
    @responses_lib.activate
    def test_malformed_incident_element_skipped(self):
        from sfmon.core.overall_sf_org import get_salesforce_incidents

        # Element missing IncidentImpacts → KeyError → logged and skipped
        incidents = [{"id": "INC-BAD", "instanceKeys": ["NA1"]}]
        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/incidents/active",
            json=incidents,
            status=200,
        )
        mock_gauge = MagicMock()
        with patch("sfmon.core.overall_sf_org.incident_gauge", mock_gauge):
            get_salesforce_incidents("Production", "NA1")  # Should not raise
        # Falls through to ok gauge since incident_cnt == 0
        mock_gauge.labels.assert_called_with(
            environment="Production", pod="NA1", severity="ok", incident_id=None
        )


class TestGetSalesforceMaintenancesRequestError:
    @responses_lib.activate
    def test_handles_request_error(self):
        import requests as req_lib

        from sfmon.core.overall_sf_org import get_salesforce_maintenances

        responses_lib.add(
            responses_lib.GET,
            f"{TRUST_API}/v1/maintenances",
            body=req_lib.exceptions.ConnectionError("down"),
        )
        with patch("sfmon.core.overall_sf_org.maintenance_gauge"):
            get_salesforce_maintenances({"Production": "NA1"})  # Should not raise
