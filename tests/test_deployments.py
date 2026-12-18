"""Unit tests for audit/deployments.py"""

from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from sfmon.org_gauge import set_current_org

ORG = "deployments-test"


class TestParseDatetime:
    def test_parses_valid_datetime(self):
        from sfmon.audit.deployments import parse_datetime

        result = parse_datetime("2024-01-15T10:30:00.000+0000")
        assert isinstance(result, datetime)

    def test_returns_none_for_none_input(self):
        from sfmon.audit.deployments import parse_datetime

        assert parse_datetime(None) is None

    def test_returns_none_for_empty_string(self):
        from sfmon.audit.deployments import parse_datetime

        assert parse_datetime("") is None


class TestCalculateMinutesDifference:
    def test_calculates_minutes(self):
        from sfmon.audit.deployments import calculate_minutes_difference

        start = datetime(2024, 1, 1, 10, 0, 0, tzinfo=UTC)
        end = datetime(2024, 1, 1, 10, 30, 0, tzinfo=UTC)
        result = calculate_minutes_difference(start, end)
        assert result == pytest.approx(30.0)

    def test_returns_zero_when_start_is_none(self):
        from sfmon.audit.deployments import calculate_minutes_difference

        end = datetime(2024, 1, 1, 10, 30, 0, tzinfo=UTC)
        assert calculate_minutes_difference(None, end) == 0.0

    def test_returns_zero_when_end_is_none(self):
        from sfmon.audit.deployments import calculate_minutes_difference

        start = datetime(2024, 1, 1, 10, 0, 0, tzinfo=UTC)
        assert calculate_minutes_difference(start, None) == 0.0

    def test_returns_zero_when_both_none(self):
        from sfmon.audit.deployments import calculate_minutes_difference

        assert calculate_minutes_difference(None, None) == 0.0


def series(gauge, org=ORG):
    """{(deployed_by, status): value} for one org of a gauge."""
    out = {}
    for key, value in gauge._values.items():
        labels = dict(key)
        if labels.pop("org") == org:
            out[(labels["deployed_by"], labels["status"])] = value
    return out


def make_record(
    status="Succeeded",
    check_only=False,
    by="Admin",
    created="2024-01-15T09:55:00.000+0000",
    start="2024-01-15T10:00:00.000+0000",
    completed="2024-01-15T10:30:00.000+0000",
):
    return {
        "Id": "dep01",
        "Status": status,
        "StartDate": start,
        "CompletedDate": completed,
        "CreatedDate": created,
        "CreatedBy": {"Name": by},
        "CheckOnly": check_only,
    }


class TestProcessDeploymentRecord:
    def test_returns_calculated_times(self):
        from sfmon.audit.deployments import process_deployment_record

        deployment_time, pending_time = process_deployment_record(make_record())
        assert deployment_time == pytest.approx(30.0)
        assert pending_time == pytest.approx(5.0)

    def test_logs_structured_event(self):
        from sfmon.audit.deployments import process_deployment_record

        with patch("sfmon.audit.deployments.logger") as m_logger:
            process_deployment_record(make_record(check_only=True), is_validation=True)
        message = m_logger.info.call_args.args[0]
        event = m_logger.info.call_args.kwargs["extra"]["event"]
        assert message == "Validation record processed"
        assert event["deployment_id"] == "dep01"
        assert event["deployment_time_minutes"] == pytest.approx(30.0)
        assert event["is_validation"] is True


class TestGetDeploymentStatus:
    def _run(self, mock_sf, records):
        from sfmon.audit.deployments import get_deployment_status

        set_current_org(ORG)
        with patch("sfmon.audit.deployments.tooling_query_records_all", return_value=records):
            get_deployment_status(mock_sf)

    def test_counts_every_deployment(self, mock_sf):
        from sfmon.audit.gauges import deployment_count_gauge

        records = [
            make_record("Succeeded"),
            make_record("Succeeded"),
            make_record("Succeeded"),
            make_record("Failed"),
            make_record("Succeeded", by="Release Bot"),
        ]
        self._run(mock_sf, records)
        assert series(deployment_count_gauge) == {
            ("Admin", "Succeeded"): 3,
            ("Admin", "Failed"): 1,
            ("Release Bot", "Succeeded"): 1,
        }

    def test_times_are_averaged_not_overwritten(self, mock_sf):
        from sfmon.audit.gauges import deployment_time_gauge, pending_time_gauge

        records = [
            make_record(completed="2024-01-15T10:10:00.000+0000"),
            make_record(
                created="2024-01-15T09:45:00.000+0000", completed="2024-01-15T10:30:00.000+0000"
            ),
        ]
        self._run(mock_sf, records)
        assert series(deployment_time_gauge)[("Admin", "Succeeded")] == pytest.approx(20.0)
        assert series(pending_time_gauge)[("Admin", "Succeeded")] == pytest.approx(10.0)

    def test_status_gauge_keeps_status_mapping(self, mock_sf):
        from sfmon.audit.gauges import deployment_details_gauge

        self._run(
            mock_sf, [make_record("Succeeded"), make_record("Failed"), make_record("Canceled")]
        )
        assert series(deployment_details_gauge) == {
            ("Admin", "Succeeded"): 1,
            ("Admin", "Failed"): 0,
            ("Admin", "Canceled"): -1,
        }

    def test_validations_use_their_own_gauges(self, mock_sf):
        from sfmon.audit.gauges import deployment_count_gauge, validation_count_gauge

        records = [make_record(check_only=True), make_record(check_only=True), make_record()]
        self._run(mock_sf, records)
        assert series(validation_count_gauge) == {("Admin", "Succeeded"): 2}
        assert series(deployment_count_gauge) == {("Admin", "Succeeded"): 1}

    def test_skips_in_progress_records(self, mock_sf):
        from sfmon.audit.gauges import deployment_count_gauge

        self._run(mock_sf, [make_record("InProgress"), make_record("Succeeded")])
        assert series(deployment_count_gauge) == {("Admin", "Succeeded"): 1}

    def test_drops_series_no_longer_in_history(self, mock_sf):
        from sfmon.audit.gauges import deployment_count_gauge

        self._run(mock_sf, [make_record(by="Former Admin")])
        self._run(mock_sf, [make_record()])
        assert series(deployment_count_gauge) == {("Admin", "Succeeded"): 1}

    def test_handles_exception(self, mock_sf):
        from sfmon.audit.deployments import get_deployment_status
        from sfmon.audit.gauges import deployment_count_gauge

        self._run(mock_sf, [make_record()])
        with patch(
            "sfmon.audit.deployments.tooling_query_records_all", side_effect=RuntimeError("fail")
        ):
            get_deployment_status(mock_sf)  # Should not raise
        # A failed query keeps the last good numbers rather than zeroing them.
        assert series(deployment_count_gauge) == {("Admin", "Succeeded"): 1}
