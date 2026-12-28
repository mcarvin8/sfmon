"""Unit tests for ops/apex_jobs.py – parse_logs and Salesforce calls are mocked."""

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest


class TestAsyncApexJobStatus:
    def test_aggregates_matching_records(self, mock_sf):
        from sfmon.ops.apex_jobs import async_apex_job_status

        records = [
            {
                "Status": "Completed",
                "JobType": "BatchApex",
                "MethodName": "run",
                "NumberOfErrors": 0,
            },
            {
                "Status": "Completed",
                "JobType": "BatchApex",
                "MethodName": "run",
                "NumberOfErrors": 0,
            },
            {"Status": "Failed", "JobType": "BatchApex", "MethodName": "run", "NumberOfErrors": 1},
        ]
        mock_gauge = MagicMock()
        with (
            patch("sfmon.ops.apex_jobs.query_records_all", return_value=records),
            patch("sfmon.ops.apex_jobs.async_job_status_gauge", mock_gauge),
        ):
            async_apex_job_status(mock_sf)
        # 2 unique (status, method, job_type) combos
        assert mock_gauge.labels.call_count == 2

    def test_errors_are_a_gauge_not_a_label(self, mock_sf):
        """NumberOfErrors used to be a label, so every new error count started a
        new series. Jobs now group by status, method and job type only."""
        from sfmon.ops.apex_jobs import async_apex_job_status

        records = [
            {
                "Status": "Completed",
                "JobType": "BatchApex",
                "MethodName": "run",
                "NumberOfErrors": 0,
            },
            {
                "Status": "Completed",
                "JobType": "BatchApex",
                "MethodName": "run",
                "NumberOfErrors": 3,
            },
            {
                "Status": "Completed",
                "JobType": "BatchApex",
                "MethodName": "run",
                "NumberOfErrors": 4,
            },
            {
                "Status": "Failed",
                "JobType": "Queueable",
                "MethodName": None,
                "NumberOfErrors": None,
            },
        ]
        mock_jobs = MagicMock()
        mock_errors = MagicMock()
        with (
            patch("sfmon.ops.apex_jobs.query_records_all", return_value=records),
            patch("sfmon.ops.apex_jobs.async_job_status_gauge", mock_jobs),
            patch("sfmon.ops.apex_jobs.async_job_errors_gauge", mock_errors),
        ):
            async_apex_job_status(mock_sf)

        def values(mock):
            return {
                tuple(sorted(c.kwargs.items())): v.args[0]
                for c, v in zip(
                    mock.labels.call_args_list,
                    mock.labels.return_value.set.call_args_list,
                    strict=True,
                )
            }

        completed = (("job_type", "BatchApex"), ("method", "run"), ("status", "Completed"))
        failed = (("job_type", "Queueable"), ("method", None), ("status", "Failed"))
        assert values(mock_jobs) == {completed: 3, failed: 1}
        assert values(mock_errors) == {completed: 7, failed: 0}
        mock_errors.clear.assert_called_once()

    def test_sets_count_per_unique_key(self, mock_sf):
        from sfmon.ops.apex_jobs import async_apex_job_status

        records = [
            {
                "Status": "Completed",
                "JobType": "BatchApex",
                "MethodName": "execute",
                "NumberOfErrors": 0,
            },
        ]
        captured = {}
        mock_gauge = MagicMock()
        mock_gauge.labels.return_value.set.side_effect = lambda v: captured.update({"count": v})
        with (
            patch("sfmon.ops.apex_jobs.query_records_all", return_value=records),
            patch("sfmon.ops.apex_jobs.async_job_status_gauge", mock_gauge),
        ):
            async_apex_job_status(mock_sf)
        assert captured["count"] == 1

    def test_empty_results(self, mock_sf):
        from sfmon.ops.apex_jobs import async_apex_job_status

        mock_gauge = MagicMock()
        with (
            patch("sfmon.ops.apex_jobs.query_records_all", return_value=[]),
            patch("sfmon.ops.apex_jobs.async_job_status_gauge", mock_gauge),
        ):
            async_apex_job_status(mock_sf)
        mock_gauge.labels.assert_not_called()
        mock_gauge.clear.assert_called_once()


class TestMonitorApexExecutionTime:
    def _make_log_row(self, entry_point="EP.run", quiddity="S"):
        return {
            "ENTRY_POINT": entry_point,
            "QUIDDITY": quiddity,
            "RUN_TIME": "1500",
            "CPU_TIME": "200",
            "EXEC_TIME": "100",
            "DB_TOTAL_TIME": "50",
            "CALLOUT_TIME": "0",
        }

    def test_sets_all_time_metrics(self, mock_sf):
        from sfmon.ops.apex_jobs import monitor_apex_execution_time

        logs = [self._make_log_row()]
        with (
            patch("sfmon.ops.apex_jobs.parse_logs", return_value=iter(logs)),
            patch("sfmon.ops.apex_jobs.run_time_metric") as m_run,
            patch("sfmon.ops.apex_jobs.cpu_time_metric") as m_cpu,
            patch("sfmon.ops.apex_jobs.exec_time_metric") as m_exec,
            patch("sfmon.ops.apex_jobs.db_total_time_metric") as m_db,
            patch("sfmon.ops.apex_jobs.callout_time_metric") as m_callout,
        ):
            monitor_apex_execution_time(mock_sf)
        m_run.labels.assert_called_once()
        m_cpu.labels.assert_called_once()
        m_exec.labels.assert_called_once()
        m_db.labels.assert_called_once()
        m_callout.labels.assert_called_once()

    def test_handles_none_logs(self, mock_sf):
        from sfmon.ops.apex_jobs import monitor_apex_execution_time

        with (
            patch("sfmon.ops.apex_jobs.parse_logs", return_value=None),
            patch("sfmon.ops.apex_jobs.run_time_metric") as m_run,
        ):
            monitor_apex_execution_time(mock_sf)  # Should not raise
        m_run.labels.assert_not_called()

    def test_handles_exception(self, mock_sf):
        from sfmon.ops.apex_jobs import monitor_apex_execution_time

        with patch("sfmon.ops.apex_jobs.parse_logs", side_effect=RuntimeError("fail")):
            monitor_apex_execution_time(mock_sf)  # Should not raise


class TestExposeApexExceptionMetrics:
    def _make_exception_row(
        self,
        category="ApexException",
        exception_type="System.NullPointerException",
        message="Attempt to de-reference a null object",
    ):
        return {
            "EXCEPTION_CATEGORY": category,
            "REQUEST_ID": "req-001",
            "EXCEPTION_TYPE": exception_type,
            "EXCEPTION_MESSAGE": message,
            "STACK_TRACE": "Class.run: line 42",
            "TIMESTAMP_DERIVED": "2024-01-15T10:00:00.000Z",
        }

    def _run(self, mock_sf, logs):
        from sfmon.ops.apex_jobs import expose_apex_exception_metrics

        mock_exceptions = MagicMock()
        mock_category = MagicMock()
        with (
            patch("sfmon.ops.apex_jobs.parse_logs", return_value=logs),
            patch("sfmon.ops.apex_jobs.apex_exceptions_gauge", mock_exceptions),
            patch("sfmon.ops.apex_jobs.apex_exception_category_count_gauge", mock_category),
        ):
            expose_apex_exception_metrics(mock_sf)
        return mock_exceptions, mock_category

    def test_counts_exceptions_by_category_type_and_kind(self, mock_sf):
        logs = [
            self._make_exception_row(),
            self._make_exception_row(),
            self._make_exception_row(
                exception_type="System.LimitException",
                message="Apex CPU time limit exceeded",
            ),
            self._make_exception_row(
                exception_type="System.DmlException",
                message="Update failed. UNABLE_TO_LOCK_ROW, unable to obtain exclusive access",
            ),
        ]
        mock_exceptions, _ = self._run(mock_sf, iter(logs))
        calls = {tuple(sorted(c.kwargs.items())): c for c in mock_exceptions.labels.call_args_list}
        assert set(calls) == {
            (
                ("exception_category", "ApexException"),
                ("exception_kind", "other"),
                ("exception_type", "System.NullPointerException"),
            ),
            (
                ("exception_category", "ApexException"),
                ("exception_kind", "cpu_timeout"),
                ("exception_type", "System.LimitException"),
            ),
            (
                ("exception_category", "ApexException"),
                ("exception_kind", "row_lock"),
                ("exception_type", "System.DmlException"),
            ),
        }
        set_values = sorted(
            c.args[0] for c in mock_exceptions.labels.return_value.set.call_args_list
        )
        assert set_values == [1, 1, 2]

    def test_no_message_stack_trace_or_request_id_labels(self, mock_sf):
        mock_exceptions, _ = self._run(mock_sf, iter([self._make_exception_row()]))
        labels = mock_exceptions.labels.call_args.kwargs
        assert set(labels) == {"exception_category", "exception_type", "exception_kind"}

    def test_counts_exception_categories(self, mock_sf):
        logs = [
            self._make_exception_row("ApexException"),
            self._make_exception_row("ApexException"),
            self._make_exception_row("DatabaseError"),
        ]
        _, mock_category = self._run(mock_sf, iter(logs))
        assert mock_category.labels.call_count == 2

    def test_handles_empty_logs(self, mock_sf):
        mock_exceptions, mock_category = self._run(mock_sf, iter([]))
        mock_exceptions.labels.assert_not_called()
        mock_exceptions.clear.assert_called_once()
        mock_category.labels.assert_not_called()

    def test_handles_no_log_file(self, mock_sf):
        """parse_logs returns None when the org has no ApexUnexpectedException log."""
        mock_exceptions, mock_category = self._run(mock_sf, None)
        mock_exceptions.labels.assert_not_called()
        mock_category.labels.assert_not_called()

    def test_handles_missing_key_gracefully(self, mock_sf):
        # Row missing required keys should not crash, and is skipped
        mock_exceptions, _ = self._run(mock_sf, iter([{"EXCEPTION_CATEGORY": "ApexException"}]))
        mock_exceptions.labels.assert_not_called()


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        ("Apex CPU time limit exceeded", "cpu_timeout"),
        ("Update failed. first error: UNABLE_TO_LOCK_ROW, unable to obtain", "row_lock"),
        ("Attempt to de-reference a null object", "other"),
        ("", "other"),
        (None, "other"),
    ],
)
def test_exception_kind(message, kind):
    from sfmon.ops.apex_jobs import exception_kind

    assert exception_kind(message) == kind


class TestExposeLongRunningRequestMetrics:
    GAUGES = (
        "long_running_requests_gauge",
        "long_running_avg_run_time_gauge",
        "long_running_avg_exec_time_gauge",
        "long_running_avg_db_time_gauge",
    )

    def _run(self, df):
        from sfmon.ops.apex_jobs import expose_long_running_request_metrics

        mocks = {name: MagicMock() for name in self.GAUGES}
        patches = [patch(f"sfmon.ops.apex_jobs.{name}", m) for name, m in mocks.items()]
        for p in patches:
            p.start()
        try:
            expose_long_running_request_metrics(df)
        finally:
            for p in patches:
                p.stop()
        return mocks

    @staticmethod
    def _values(mock):
        return {
            c.kwargs["entry_point"]: v.args[0]
            for c, v in zip(
                mock.labels.call_args_list,
                mock.labels.return_value.set.call_args_list,
                strict=True,
            )
        }

    def test_sets_count_and_averages_per_entry_point(self):
        df = pd.DataFrame(
            {
                "ENTRY_POINT": ["EP1", "EP1", "EP2"],
                "RUN_TIME": [6000.0, 7000.0, 8000.0],
                "EXEC_TIME": [100.0, 200.0, 300.0],
                "DB_TOTAL_TIME": [50.0, 60.0, 70.0],
            }
        )
        mocks = self._run(df)
        assert self._values(mocks["long_running_requests_gauge"]) == {"EP1": 2, "EP2": 1}
        assert self._values(mocks["long_running_avg_run_time_gauge"]) == {
            "EP1": 6500.0,
            "EP2": 8000.0,
        }
        assert self._values(mocks["long_running_avg_exec_time_gauge"]) == {
            "EP1": 150.0,
            "EP2": 300.0,
        }
        assert self._values(mocks["long_running_avg_db_time_gauge"]) == {"EP1": 55.0, "EP2": 70.0}

    def test_only_entry_point_labels(self):
        df = pd.DataFrame(
            {
                "ENTRY_POINT": ["EP1"],
                "RUN_TIME": [6000.0],
                "EXEC_TIME": [100.0],
                "DB_TOTAL_TIME": [50.0],
            }
        )
        mocks = self._run(df)
        for mock in mocks.values():
            assert mock.labels.call_args.kwargs == {"entry_point": "EP1"}

    def test_keeps_union_of_top_5_by_average_and_by_count(self):
        # EP0..EP4 are the slowest on average (one request each); EP5..EP9 are
        # faster but have the most requests. EP10 is neither and is dropped.
        entry_points, run_times = [], []
        for i in range(5):
            entry_points.append(f"EP{i}")
            run_times.append(50000.0 + i)
        for i in range(5, 10):
            entry_points += [f"EP{i}"] * 3
            run_times += [6000.0] * 3
        entry_points.append("EP10")
        run_times.append(5500.0)
        df = pd.DataFrame(
            {
                "ENTRY_POINT": entry_points,
                "RUN_TIME": run_times,
                "EXEC_TIME": [1.0] * len(run_times),
                "DB_TOTAL_TIME": [1.0] * len(run_times),
            }
        )
        mocks = self._run(df)
        assert set(self._values(mocks["long_running_requests_gauge"])) == {
            f"EP{i}" for i in range(10)
        }

    def test_handles_empty_dataframe(self):
        df = pd.DataFrame(columns=["ENTRY_POINT", "RUN_TIME", "EXEC_TIME", "DB_TOTAL_TIME"])
        mocks = self._run(df)
        for mock in mocks.values():
            mock.labels.assert_not_called()

    def test_handles_key_error(self):
        df = pd.DataFrame({"ENTRY_POINT": ["EP1"], "MISSING": [1.0]})
        mocks = self._run(df)  # Should not raise
        mocks["long_running_requests_gauge"].labels.assert_not_called()

    def test_handles_exception(self):
        from sfmon.ops.apex_jobs import expose_long_running_request_metrics

        df = pd.DataFrame(
            {"ENTRY_POINT": ["EP1"], "RUN_TIME": [1.0], "EXEC_TIME": [0.5], "DB_TOTAL_TIME": [0.2]}
        )
        mock_gauge = MagicMock()
        mock_gauge.labels.side_effect = RuntimeError("gauge error")
        with patch("sfmon.ops.apex_jobs.long_running_requests_gauge", mock_gauge):
            expose_long_running_request_metrics(df)  # Should not raise


class TestConcurrentApexErrors:
    def _make_logs(self):
        return [
            {
                "ENTRY_POINT": "EP1",
                "RUN_TIME": "6000",
                "IS_LONG_RUNNING_REQUEST": "1",
                "EXEC_TIME": "100",
                "DB_TOTAL_TIME": "50",
            },
            {
                "ENTRY_POINT": "EP2",
                "RUN_TIME": "100",
                "IS_LONG_RUNNING_REQUEST": "0",
                "EXEC_TIME": "10",
                "DB_TOTAL_TIME": "5",
            },
        ]

    def test_no_long_running_requests_returns_early(self, mock_sf):
        from sfmon.ops.apex_jobs import concurrent_apex_errors

        logs = [
            {
                "ENTRY_POINT": "EP1",
                "RUN_TIME": "100",
                "IS_LONG_RUNNING_REQUEST": "0",
                "EXEC_TIME": "10",
                "DB_TOTAL_TIME": "5",
            }
        ]
        with patch("sfmon.ops.apex_jobs.parse_logs", return_value=iter(logs)):
            concurrent_apex_errors(mock_sf)  # Should not raise

    def test_long_running_requests_invoke_sub_functions(self, mock_sf):
        from sfmon.ops.apex_jobs import concurrent_apex_errors

        logs = self._make_logs()
        with (
            patch("sfmon.ops.apex_jobs.parse_logs", return_value=iter(logs)),
            patch("sfmon.ops.apex_jobs.expose_long_running_request_metrics") as m_expose,
        ):
            concurrent_apex_errors(mock_sf)
        m_expose.assert_called_once()
        # Only the long-running EP1 request is passed on
        assert list(m_expose.call_args.args[0]["ENTRY_POINT"]) == ["EP1"]

    def test_clears_gauges_even_without_long_running_requests(self, mock_sf):
        """A quiet hour must not leave the previous hour's entry points behind."""
        from sfmon.ops.apex_jobs import concurrent_apex_errors

        logs = [self._make_logs()[1]]
        mock_gauge = MagicMock()
        with (
            patch("sfmon.ops.apex_jobs.parse_logs", return_value=iter(logs)),
            patch("sfmon.ops.apex_jobs.long_running_requests_gauge", mock_gauge),
        ):
            concurrent_apex_errors(mock_sf)
        mock_gauge.clear.assert_called_once()

    def test_handles_none_logs(self, mock_sf):
        from sfmon.ops.apex_jobs import concurrent_apex_errors

        with patch("sfmon.ops.apex_jobs.parse_logs", return_value=None):
            concurrent_apex_errors(mock_sf)  # Should not raise

    def test_handles_exception(self, mock_sf):
        from sfmon.ops.apex_jobs import concurrent_apex_errors

        with patch("sfmon.ops.apex_jobs.parse_logs", side_effect=RuntimeError("fail")):
            concurrent_apex_errors(mock_sf)  # Should not raise


@pytest.mark.parametrize("func_name", ["concurrent_apex_errors", "async_apex_execution_summary"])
@pytest.mark.parametrize("logs", [None, iter([])], ids=["no_log_file", "log_without_rows"])
def test_no_apex_execution_log_is_not_an_error(mock_sf, func_name, logs):
    """An org with no ApexExecution log (none this hour, or no Event Monitoring)
    has nothing to report; it used to log a KeyError on the missing columns."""
    from sfmon.ops import apex_jobs

    with (
        patch("sfmon.ops.apex_jobs.parse_logs", return_value=logs),
        patch("sfmon.ops.apex_jobs.logger") as mock_logger,
    ):
        getattr(apex_jobs, func_name)(mock_sf)
    mock_logger.error.assert_not_called()


class TestExposeConcurrentLongRunningApexErrors:
    def test_no_logs_returns_early(self, mock_sf):
        from sfmon.ops.apex_jobs import expose_concurrent_long_running_apex_errors

        mock_gauge = MagicMock()
        with (
            patch("sfmon.ops.apex_jobs.parse_logs", return_value=None),
            patch("sfmon.ops.apex_jobs.concurrent_errors_count_gauge", mock_gauge),
        ):
            expose_concurrent_long_running_apex_errors(mock_sf)
        mock_gauge.labels.assert_not_called()

    def test_counts_request_ids(self, mock_sf):
        from sfmon.ops.apex_jobs import expose_concurrent_long_running_apex_errors

        logs = [
            {"REQUEST_ID": "req-001", "EVENT_TYPE": "ConcurrentLongRunningApexLimit"},
            {"REQUEST_ID": "req-002", "EVENT_TYPE": "ConcurrentLongRunningApexLimit"},
        ]
        mock_gauge = MagicMock()
        with (
            patch("sfmon.ops.apex_jobs.parse_logs", return_value=iter(logs)),
            patch("sfmon.ops.apex_jobs.concurrent_errors_count_gauge", mock_gauge),
        ):
            expose_concurrent_long_running_apex_errors(mock_sf)
        mock_gauge.labels.assert_called_once()
        mock_gauge.labels().set.assert_called_once_with(2)

    def test_handles_exception(self, mock_sf):
        from sfmon.ops.apex_jobs import expose_concurrent_long_running_apex_errors

        with patch("sfmon.ops.apex_jobs.parse_logs", side_effect=RuntimeError("fail")):
            expose_concurrent_long_running_apex_errors(mock_sf)  # Should not raise


class TestAsyncApexExecutionSummary:
    def _make_logs(self):
        return [
            {"ENTRY_POINT": "EP1", "QUIDDITY": "S", "RUN_TIME": "6000", "CPU_TIME": "500"},
            {"ENTRY_POINT": "EP1", "QUIDDITY": "S", "RUN_TIME": "11000", "CPU_TIME": "800"},
            {"ENTRY_POINT": "EP2", "QUIDDITY": "BA", "RUN_TIME": "3000", "CPU_TIME": "200"},
        ]

    def test_sets_summary_gauges(self, mock_sf):
        from sfmon.ops.apex_jobs import async_apex_execution_summary

        logs = self._make_logs()
        mocks = {
            "apex_entry_point_count": MagicMock(),
            "apex_avg_runtime": MagicMock(),
            "apex_max_runtime": MagicMock(),
            "apex_total_runtime": MagicMock(),
            "apex_avg_cputime": MagicMock(),
            "apex_max_cputime": MagicMock(),
            "apex_runtime_gt_5s_count": MagicMock(),
            "apex_runtime_gt_10s_count": MagicMock(),
            "apex_runtime_gt_5s_percentage": MagicMock(),
        }
        patches = {f"ops.apex_jobs.{k}": v for k, v in mocks.items()}
        with patch("sfmon.ops.apex_jobs.parse_logs", return_value=iter(logs)):
            with patch.multiple(
                "sfmon.ops.apex_jobs", **{k.split(".")[-1]: v for k, v in patches.items()}
            ):
                async_apex_execution_summary(mock_sf)

    def test_filters_invalid_quiddities(self, mock_sf):
        from sfmon.ops.apex_jobs import async_apex_execution_summary

        logs = [
            {"ENTRY_POINT": "EP1", "QUIDDITY": "INVALID", "RUN_TIME": "1000", "CPU_TIME": "100"},
        ]
        with (
            patch("sfmon.ops.apex_jobs.parse_logs", return_value=iter(logs)),
            patch("sfmon.ops.apex_jobs.apex_entry_point_count") as m,
        ):
            async_apex_execution_summary(mock_sf)
        m.labels.assert_not_called()

    def test_visualforce_only_log_says_why_it_is_empty(self, mock_sf):
        from sfmon.ops.apex_jobs import async_apex_execution_summary

        logs = [
            {
                "ENTRY_POINT": "VF- /apex/page",
                "QUIDDITY": "V",
                "RUN_TIME": "544",
                "CPU_TIME": "314",
            },
        ]
        with (
            patch("sfmon.ops.apex_jobs.parse_logs", return_value=iter(logs)),
            patch("sfmon.ops.apex_jobs.apex_entry_point_count") as m,
            patch("sfmon.ops.apex_jobs.logger") as log,
        ):
            async_apex_execution_summary(mock_sf)
        m.labels.assert_not_called()
        assert "no async Apex executions" in log.info.call_args.args[0]
        log.error.assert_not_called()

    def test_handles_none_logs(self, mock_sf):
        from sfmon.ops.apex_jobs import async_apex_execution_summary

        with patch("sfmon.ops.apex_jobs.parse_logs", return_value=None):
            async_apex_execution_summary(mock_sf)  # Should not raise

    def test_handles_exception(self, mock_sf):
        from sfmon.ops.apex_jobs import async_apex_execution_summary

        with patch("sfmon.ops.apex_jobs.parse_logs", side_effect=RuntimeError("fail")):
            async_apex_execution_summary(mock_sf)  # Should not raise


class TestExposeApexExceptionMetricsExceptions:
    """Tests for exception branches in expose_apex_exception_metrics."""

    def _run(self, mock_sf, logs, mock_exceptions=None, mock_category=None):
        from sfmon.ops.apex_jobs import expose_apex_exception_metrics

        with (
            patch("sfmon.ops.apex_jobs.parse_logs", return_value=iter(logs)),
            patch("sfmon.ops.apex_jobs.apex_exceptions_gauge", mock_exceptions or MagicMock()),
            patch(
                "sfmon.ops.apex_jobs.apex_exception_category_count_gauge",
                mock_category or MagicMock(),
            ),
        ):
            expose_apex_exception_metrics(mock_sf)  # Should not raise

    def test_handles_type_error_in_row(self, mock_sf):
        # A row that is not a mapping raises TypeError on lookup
        self._run(mock_sf, [None])

    def test_handles_generic_exception_in_row(self, mock_sf):
        class BadRow(dict):
            def __getitem__(self, key):
                raise RuntimeError("unexpected error")

        self._run(mock_sf, [BadRow()])

    def test_handles_category_count_exception(self, mock_sf):
        row = {
            "EXCEPTION_CATEGORY": "ApexException",
            "EXCEPTION_TYPE": "System.NullPointerException",
            "EXCEPTION_MESSAGE": "msg",
        }
        mock_category = MagicMock()
        mock_category.labels.side_effect = RuntimeError("gauge error")
        self._run(mock_sf, [row], mock_category=mock_category)
