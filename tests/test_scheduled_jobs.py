"""Unit tests for tech_debt/scheduled_jobs.py"""

from unittest.mock import MagicMock, patch


class TestScheduledApexJobsMonitoring:
    def _make_record(self, **overrides):
        base = {
            "Id": "cron01",
            "CronJobDetail": {"Name": "MyScheduledJob", "JobType": "7"},
            "CronExpression": "0 0 * * * ?",
            "State": "WAITING",
            "NextFireTime": "2024-02-01T00:00:00.000Z",
            "PreviousFireTime": "2024-01-01T00:00:00.000Z",
            "TimesTriggered": "5",
            "CreatedBy": {"Name": "Admin"},
            "CreatedDate": "2023-01-01T00:00:00.000Z",
        }
        base.update(overrides)
        return base

    def test_sets_gauge_per_job(self, mock_sf):
        from sfmon.tech_debt.scheduled_jobs import scheduled_apex_jobs_monitoring

        records = [self._make_record(), self._make_record(Id="cron02")]
        mock_gauge = MagicMock()
        with (
            patch("sfmon.tech_debt.scheduled_jobs.query_records_all", return_value=records),
            patch("sfmon.tech_debt.scheduled_jobs.scheduled_apex_jobs_gauge", mock_gauge),
        ):
            scheduled_apex_jobs_monitoring(mock_sf)
        assert mock_gauge.labels.call_count == 2
        mock_gauge.clear.assert_called_once()

    def test_times_triggered_set_correctly(self, mock_sf):
        from sfmon.tech_debt.scheduled_jobs import scheduled_apex_jobs_monitoring

        records = [self._make_record(TimesTriggered="42")]
        mock_gauge = MagicMock()
        with (
            patch("sfmon.tech_debt.scheduled_jobs.query_records_all", return_value=records),
            patch("sfmon.tech_debt.scheduled_jobs.scheduled_apex_jobs_gauge", mock_gauge),
        ):
            scheduled_apex_jobs_monitoring(mock_sf)
        mock_gauge.labels().set.assert_called_once_with(42)

    def _run_with_fire_gauges(self, records):
        from sfmon.tech_debt.scheduled_jobs import scheduled_apex_jobs_monitoring

        mock_gauge = MagicMock()
        mock_next = MagicMock()
        mock_previous = MagicMock()
        with (
            patch("sfmon.tech_debt.scheduled_jobs.query_records_all", return_value=records),
            patch("sfmon.tech_debt.scheduled_jobs.scheduled_apex_jobs_gauge", mock_gauge),
            patch("sfmon.tech_debt.scheduled_jobs.scheduled_apex_job_next_fire_gauge", mock_next),
            patch(
                "sfmon.tech_debt.scheduled_jobs.scheduled_apex_job_previous_fire_gauge",
                mock_previous,
            ),
        ):
            scheduled_apex_jobs_monitoring(MagicMock())
        return mock_gauge, mock_next, mock_previous

    def test_fire_times_are_gauges_not_labels(self):
        """Fire times used to be labels, so every run of a job started a new series."""
        mock_gauge, mock_next, mock_previous = self._run_with_fire_gauges([self._make_record()])
        assert "next_fire_time" not in mock_gauge.labels.call_args.kwargs
        assert "previous_fire_time" not in mock_gauge.labels.call_args.kwargs
        mock_next.labels.assert_called_once_with(job_id="cron01", job_name="MyScheduledJob")
        mock_next.labels().set.assert_called_once_with(1706745600.0)  # 2024-02-01T00:00Z
        mock_previous.labels.assert_called_once_with(job_id="cron01", job_name="MyScheduledJob")
        mock_previous.labels().set.assert_called_once_with(1704067200.0)  # 2024-01-01T00:00Z
        mock_next.clear.assert_called_once()
        mock_previous.clear.assert_called_once()

    def test_null_fire_times_have_no_series(self):
        records = [self._make_record(NextFireTime=None, PreviousFireTime=None)]
        mock_gauge, mock_next, mock_previous = self._run_with_fire_gauges(records)
        mock_gauge.labels.assert_called_once()
        mock_next.labels.assert_not_called()
        mock_previous.labels.assert_not_called()

    def test_null_cron_job_detail_uses_defaults(self, mock_sf):
        from sfmon.tech_debt.scheduled_jobs import scheduled_apex_jobs_monitoring

        records = [self._make_record(CronJobDetail=None, CreatedBy=None)]
        captured = {}
        mock_gauge = MagicMock()
        mock_gauge.labels.side_effect = lambda **kw: captured.update(kw) or MagicMock()
        with (
            patch("sfmon.tech_debt.scheduled_jobs.query_records_all", return_value=records),
            patch("sfmon.tech_debt.scheduled_jobs.scheduled_apex_jobs_gauge", mock_gauge),
        ):
            scheduled_apex_jobs_monitoring(mock_sf)
        assert captured.get("job_name") == "Unknown"
        assert captured.get("created_by") == "Unknown"

    def test_empty_results(self, mock_sf):
        from sfmon.tech_debt.scheduled_jobs import scheduled_apex_jobs_monitoring

        mock_gauge = MagicMock()
        with (
            patch("sfmon.tech_debt.scheduled_jobs.query_records_all", return_value=[]),
            patch("sfmon.tech_debt.scheduled_jobs.scheduled_apex_jobs_gauge", mock_gauge),
        ):
            scheduled_apex_jobs_monitoring(mock_sf)
        mock_gauge.labels.assert_not_called()

    def test_handles_exception(self, mock_sf):
        from sfmon.tech_debt.scheduled_jobs import scheduled_apex_jobs_monitoring

        with patch(
            "sfmon.tech_debt.scheduled_jobs.query_records_all", side_effect=RuntimeError("fail")
        ):
            scheduled_apex_jobs_monitoring(mock_sf)  # Should not raise
