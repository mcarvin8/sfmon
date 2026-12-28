"""Unit tests for org_gauge.OrgAwareGauge"""

import os
from unittest.mock import patch

import prometheus_client


def make_gauge(name, documentation, labelnames=None):
    from sfmon.org_gauge import OrgAwareGauge

    if labelnames is not None:
        return OrgAwareGauge(name, documentation, labelnames)
    return OrgAwareGauge(name, documentation)


class TestOrgAwareGaugeLabels:
    def test_original_labelnames_stored(self):
        gauge = make_gauge("g_lbl_1", "doc", ["foo", "bar"])
        assert gauge._original_labelnames == ["foo", "bar"]

    def test_no_labelnames_defaults_to_empty(self):
        gauge = make_gauge("g_lbl_2", "doc")
        assert gauge._original_labelnames == []

    def test_empty_labelnames_stays_empty(self):
        gauge = make_gauge("g_lbl_3", "doc", [])
        assert gauge._original_labelnames == []

    def test_labels_injects_org_from_env(self):
        gauge = make_gauge("g_lbl_4", "doc", ["foo"])
        with patch.dict(os.environ, {"ORG_NAME": "prod-org"}):
            child = gauge.labels(foo="v")
            child.set(5)
        assert gauge._values[child._key] == 5
        assert dict(child._key)["org"] == "prod-org"
        assert dict(child._key)["foo"] == "v"

    def test_labels_defaults_org_to_empty_string_when_env_unset(self):
        gauge = make_gauge("g_lbl_5", "doc", ["foo"])
        env = {k: v for k, v in os.environ.items() if k != "ORG_NAME"}
        with patch.dict(os.environ, env, clear=True):
            child = gauge.labels(foo="bar")
            child.set(3)
        assert dict(child._key)["org"] == ""

    def test_caller_provided_org_is_not_overridden(self):
        gauge = make_gauge("g_lbl_6", "doc", ["foo"])
        with patch.dict(os.environ, {"ORG_NAME": "env-org"}):
            child = gauge.labels(foo="val", org="custom-org")
            child.set(9)
        assert dict(child._key)["org"] == "custom-org"


class TestGetCurrentOrg:
    def test_returns_contextvar_value_when_set(self):
        from sfmon.org_gauge import get_current_org, set_current_org

        set_current_org("sandbox-uat")
        assert get_current_org() == "sandbox-uat"

    def test_falls_back_to_org_name_env_when_unset(self):
        from sfmon.org_gauge import get_current_org

        with patch.dict(os.environ, {"ORG_NAME": "prod-org"}):
            assert get_current_org() == "prod-org"

    def test_falls_back_to_empty_string_when_nothing_set(self):
        from sfmon.org_gauge import get_current_org

        env = {k: v for k, v in os.environ.items() if k != "ORG_NAME"}
        with patch.dict(os.environ, env, clear=True):
            assert get_current_org() == ""


class TestOrgAwareGaugePositionalArgs:
    def test_positional_args_converted_to_kwargs(self):
        gauge = make_gauge("g_pos_1", "doc", ["entry_point", "quiddity"])
        with patch.dict(os.environ, {"ORG_NAME": "myorg"}):
            child = gauge.labels("MyApex.method", "future")
            child.set(7)
        key = dict(child._key)
        assert key["entry_point"] == "MyApex.method"
        assert key["quiddity"] == "future"
        assert key["org"] == "myorg"

    def test_mixed_positional_and_keyword_args(self):
        gauge = make_gauge("g_pos_2", "doc", ["a", "b", "c"])
        with patch.dict(os.environ, {"ORG_NAME": "org1"}):
            child = gauge.labels("x", "y", c="z")
            child.set(2)
        key = dict(child._key)
        assert key["a"] == "x"
        assert key["b"] == "y"
        assert key["c"] == "z"
        assert key["org"] == "org1"


class TestOrgAwareGaugeDirectSet:
    def test_set_on_unlabeled_gauge_uses_org(self):
        gauge = make_gauge("g_set_1", "doc")
        with patch.dict(os.environ, {"ORG_NAME": "myorg"}):
            gauge.set(42)
        assert list(gauge._values.values()) == [42]
        (key,) = gauge._values.keys()
        assert dict(key)["org"] == "myorg"

    def test_set_on_empty_labelnames_uses_org(self):
        gauge = make_gauge("g_set_2", "doc", [])
        with patch.dict(os.environ, {"ORG_NAME": "another-org"}):
            gauge.set(99)
        assert list(gauge._values.values()) == [99]


class TestOrgAwareGaugeInc:
    def test_inc_defaults_to_one(self):
        gauge = make_gauge("g_inc_1", "doc", ["foo"])
        with patch.dict(os.environ, {"ORG_NAME": "org1"}):
            gauge.labels(foo="x").inc()
            gauge.labels(foo="x").inc()
        assert list(gauge._values.values()) == [2]

    def test_inc_accepts_amount(self):
        gauge = make_gauge("g_inc_2", "doc", ["foo"])
        with patch.dict(os.environ, {"ORG_NAME": "org1"}):
            gauge.labels(foo="x").inc(5)
        assert list(gauge._values.values()) == [5]


class TestOrgAwareGaugeClear:
    def test_clear_removes_current_orgs_values(self):
        gauge = make_gauge("g_clr_1", "doc", ["foo"])
        with patch.dict(os.environ, {"ORG_NAME": "org1"}):
            gauge.labels(foo="x").set(1)
            gauge.labels(foo="y").set(2)
            gauge.clear()
        assert gauge._values == {}

    def test_clear_leaves_other_orgs_values(self):
        from sfmon.org_gauge import set_current_org

        gauge = make_gauge("g_clr_2", "doc", ["foo"])
        set_current_org("prod")
        gauge.labels(foo="x").set(1)
        set_current_org("uat")
        gauge.labels(foo="x").set(2)
        gauge.clear()
        assert [dict(k)["org"] for k in gauge._values] == ["prod"]

    def test_clear_with_explicit_org(self):
        gauge = make_gauge("g_clr_3", "doc", ["foo"])
        gauge.labels(foo="x", org="prod").set(1)
        gauge.labels(foo="x", org="uat").set(2)
        gauge.clear(org="uat")
        assert [dict(k)["org"] for k in gauge._values] == ["prod"]

    def test_clear_all_removes_every_org(self):
        gauge = make_gauge("g_clr_4", "doc", ["foo"])
        gauge.labels(foo="x", org="prod").set(1)
        gauge.labels(foo="x", org="uat").set(2)
        gauge.clear_all()
        assert gauge._values == {}


class TestOrgAwareGaugeContextVar:
    """Fleet mode: set_current_org() takes priority over ORG_NAME for the
    duration it's set, letting the scheduler label each org's jobs correctly
    without threading org through every collector call site."""

    def test_context_org_takes_priority_over_env(self):
        from sfmon.org_gauge import set_current_org

        gauge = make_gauge("g_ctx_1", "doc", ["foo"])
        with patch.dict(os.environ, {"ORG_NAME": "env-org"}):
            set_current_org("fleet-org")
            child = gauge.labels(foo="v")
            child.set(1)
        assert dict(child._key)["org"] == "fleet-org"

    def test_sequential_org_contexts_do_not_bleed_into_each_other(self):
        from sfmon.org_gauge import set_current_org

        gauge = make_gauge("g_ctx_2", "doc", ["foo"])
        set_current_org("org-a")
        child_a = gauge.labels(foo="a")
        child_a.set(1)
        set_current_org("org-b")
        child_b = gauge.labels(foo="b")
        child_b.set(2)

        assert dict(child_a._key)["org"] == "org-a"
        assert dict(child_b._key)["org"] == "org-b"

    def test_falls_back_to_env_when_context_unset(self):
        from sfmon.org_gauge import _current_org

        gauge = make_gauge("g_ctx_3", "doc", ["foo"])
        token = _current_org.set(None)
        try:
            with patch.dict(os.environ, {"ORG_NAME": "legacy-org"}):
                child = gauge.labels(foo="v")
                child.set(1)
        finally:
            _current_org.reset(token)
        assert dict(child._key)["org"] == "legacy-org"


class TestOrgAwareGaugePrometheusExport:
    """Confirms the gauges reach prometheus_client's default registry in the
    exposition format /metrics scrapers expect."""

    def test_gauge_appears_in_prometheus_exposition_format(self):
        gauge = make_gauge("g_export_1", "A test gauge", ["foo"])
        with patch.dict(os.environ, {"ORG_NAME": "export-org"}):
            gauge.labels(foo="bar").set(123)
        output = prometheus_client.generate_latest(prometheus_client.REGISTRY).decode()
        assert "# TYPE g_export_1 gauge" in output
        assert 'g_export_1{foo="bar",org="export-org"} 123.0' in output

    def test_cleared_gauge_disappears_from_exposition_format(self):
        gauge = make_gauge("g_export_2", "A test gauge", ["foo"])
        with patch.dict(os.environ, {"ORG_NAME": "export-org"}):
            gauge.labels(foo="bar").set(1)
            gauge.clear()
        output = prometheus_client.generate_latest(prometheus_client.REGISTRY).decode()
        assert "g_export_2" not in output

    def test_nan_value_is_left_out(self):
        gauge = make_gauge("g_export_3", "A test gauge", ["foo"])
        with patch.dict(os.environ, {"ORG_NAME": "export-org"}):
            gauge.labels(foo="nan").set(float("nan"))
            gauge.labels(foo="ok").set(2)
        output = prometheus_client.generate_latest(prometheus_client.REGISTRY).decode()
        assert 'g_export_3{foo="ok",org="export-org"} 2.0' in output
        assert 'foo="nan"' not in output

    def test_label_values_that_change_every_run_do_not_pile_up(self):
        """A label whose value changes each run (like the limits gauge's
        limit_utilized) must not build up state. With a scrape after each
        run, 3,000 runs is past the 2,000 label sets after which the
        OpenTelemetry SDK sfmon used before 5.0 put every series under
        otel_metric_overflow="true"."""
        gauge = make_gauge("g_export_4", "A test gauge", ["used"])
        with patch.dict(os.environ, {"ORG_NAME": "export-org"}):
            for used in range(3000):
                gauge.clear()
                gauge.labels(used=used).set(used)
                prometheus_client.generate_latest(prometheus_client.REGISTRY)
        output = prometheus_client.generate_latest(prometheus_client.REGISTRY).decode()
        lines = [line for line in output.splitlines() if line.startswith("g_export_4{")]
        assert lines == ['g_export_4{org="export-org",used="2999"} 2999.0']
        assert "overflow" not in output


class TestReplaceOrg:
    def test_replaces_only_that_orgs_series(self):
        gauge = make_gauge("g_replace_1", "doc", ["foo"])
        gauge.labels(foo="a", org="prod").set(1)
        gauge.labels(foo="b", org="prod").set(2)
        gauge.labels(foo="a", org="uat").set(3)
        gauge.replace_org([({"foo": "c"}, 4)], org="prod")
        values = {tuple(sorted(dict(k).items())): v for k, v in gauge._values.items()}
        assert values == {
            (("foo", "c"), ("org", "prod")): 4.0,
            (("foo", "a"), ("org", "uat")): 3.0,
        }

    def test_defaults_to_current_org_and_empty_clears(self):
        from sfmon.org_gauge import set_current_org

        gauge = make_gauge("g_replace_2", "doc")
        set_current_org("prod")
        gauge.set(5)
        gauge.replace_org([])
        assert gauge._values == {}


def _series(gauge):
    """{(org, foo): value} from what a scrape would see right now."""
    return {(dict(k)["org"], dict(k).get("foo")): v for k, v in gauge._snapshot()}


class TestGaugeTransaction:
    def test_scrape_sees_old_series_until_run_ends(self):
        from sfmon.org_gauge import gauge_transaction

        gauge = make_gauge("g_tx_1", "doc", ["foo"])
        gauge.labels(foo="old", org="prod").set(1)
        with gauge_transaction():
            gauge.clear(org="prod")
            assert _series(gauge) == {("prod", "old"): 1.0}
            gauge.labels(foo="new", org="prod").set(2)
            assert _series(gauge) == {("prod", "old"): 1.0}
        assert _series(gauge) == {("prod", "new"): 2.0}

    def test_other_orgs_untouched(self):
        from sfmon.org_gauge import gauge_transaction

        gauge = make_gauge("g_tx_2", "doc", ["foo"])
        gauge.labels(foo="a", org="uat").set(5)
        with gauge_transaction():
            gauge.clear(org="prod")
            gauge.labels(foo="a", org="prod").set(1)
        assert _series(gauge) == {("prod", "a"): 1.0, ("uat", "a"): 5.0}

    def test_inc_reads_live_value_unless_cleared(self):
        from sfmon.org_gauge import gauge_transaction

        kept = make_gauge("g_tx_3", "doc", ["foo"])
        cleared = make_gauge("g_tx_4", "doc", ["foo"])
        for gauge in (kept, cleared):
            gauge.labels(foo="a", org="prod").set(10)
        with gauge_transaction():
            kept.labels(foo="a", org="prod").inc()
            kept.labels(foo="a", org="prod").inc(2)
            cleared.clear(org="prod")
            cleared.labels(foo="a", org="prod").inc()
        assert _series(kept) == {("prod", "a"): 13.0}
        assert _series(cleared) == {("prod", "a"): 1.0}

    def test_clear_after_set_in_same_run_drops_staged_values(self):
        from sfmon.org_gauge import gauge_transaction

        gauge = make_gauge("g_tx_5", "doc", ["foo"])
        with gauge_transaction():
            gauge.labels(foo="a", org="prod").set(1)
            gauge.labels(foo="a", org="uat").set(2)
            gauge.clear(org="prod")
        assert _series(gauge) == {("uat", "a"): 2.0}

    def test_replace_org_is_staged(self):
        from sfmon.org_gauge import gauge_transaction

        gauge = make_gauge("g_tx_6", "doc", ["foo"])
        gauge.labels(foo="old", org="prod").set(1)
        with gauge_transaction():
            gauge.replace_org([({"foo": "new"}, 2)], org="prod")
            assert _series(gauge) == {("prod", "old"): 1.0}
        assert _series(gauge) == {("prod", "new"): 2.0}

    def test_changes_applied_when_run_raises(self):
        import pytest

        from sfmon.org_gauge import gauge_transaction

        gauge = make_gauge("g_tx_7", "doc", ["foo"])
        with pytest.raises(RuntimeError), gauge_transaction():
            gauge.labels(foo="a", org="prod").set(1)
            raise RuntimeError("boom")
        assert _series(gauge) == {("prod", "a"): 1.0}

    def test_nested_transaction_joins_outer(self):
        from sfmon.org_gauge import gauge_transaction

        gauge = make_gauge("g_tx_8", "doc", ["foo"])
        with gauge_transaction():
            with gauge_transaction():
                gauge.labels(foo="a", org="prod").set(1)
            assert _series(gauge) == {}
        assert _series(gauge) == {("prod", "a"): 1.0}


class TestSeriesCap:
    """MAX_SERIES_PER_GAUGE caps how many series one gauge holds per org."""

    def test_default_cap(self, monkeypatch):
        from sfmon.org_gauge import DEFAULT_MAX_SERIES_PER_GAUGE, max_series_per_gauge

        monkeypatch.delenv("MAX_SERIES_PER_GAUGE", raising=False)
        assert max_series_per_gauge() == DEFAULT_MAX_SERIES_PER_GAUGE == 10_000

    def test_zero_turns_the_cap_off(self, monkeypatch):
        from sfmon.org_gauge import max_series_per_gauge

        monkeypatch.setenv("MAX_SERIES_PER_GAUGE", "0")
        assert max_series_per_gauge() is None

    def test_bad_value_falls_back_to_default(self, monkeypatch):
        from sfmon.org_gauge import max_series_per_gauge

        monkeypatch.setenv("MAX_SERIES_PER_GAUGE", "lots")
        assert max_series_per_gauge() == 10_000

    def test_transaction_drops_new_series_past_cap_and_logs(self, monkeypatch):
        from sfmon.org_gauge import gauge_transaction

        monkeypatch.setenv("MAX_SERIES_PER_GAUGE", "3")
        gauge = make_gauge("g_cap_1", "doc", ["foo"])
        with patch("sfmon.org_gauge.logger") as log, gauge_transaction():
            for i in range(5):
                gauge.labels(foo=str(i), org="prod").set(i)
        assert len(_series(gauge)) == 3
        log.error.assert_called_once()
        assert log.error.call_args.args[1:] == ("g_cap_1", 3, "prod", 2)

    def test_cap_is_per_org(self, monkeypatch):
        from sfmon.org_gauge import gauge_transaction

        monkeypatch.setenv("MAX_SERIES_PER_GAUGE", "2")
        gauge = make_gauge("g_cap_2", "doc", ["foo"])
        with gauge_transaction():
            for org in ("prod", "uat"):
                for i in range(2):
                    gauge.labels(foo=str(i), org=org).set(1)
        assert len(_series(gauge)) == 4

    def test_existing_series_still_update_at_cap(self, monkeypatch):
        monkeypatch.setenv("MAX_SERIES_PER_GAUGE", "2")
        gauge = make_gauge("g_cap_3", "doc", ["foo"])
        gauge.labels(foo="a", org="prod").set(1)
        gauge.labels(foo="b", org="prod").set(1)
        with patch("sfmon.org_gauge.logger") as log:
            gauge.labels(foo="a", org="prod").set(7)
            gauge.labels(foo="b", org="prod").inc()
            gauge.labels(foo="c", org="prod").set(1)
        assert _series(gauge) == {("prod", "a"): 7.0, ("prod", "b"): 2.0}
        log.error.assert_called_once()

    def test_clear_makes_room_for_the_next_run(self, monkeypatch):
        from sfmon.org_gauge import gauge_transaction

        monkeypatch.setenv("MAX_SERIES_PER_GAUGE", "2")
        gauge = make_gauge("g_cap_4", "doc", ["foo"])
        gauge.replace_org([({"foo": "a"}, 1), ({"foo": "b"}, 1)], org="prod")
        with gauge_transaction():
            gauge.clear(org="prod")
            gauge.labels(foo="c", org="prod").set(1)
            gauge.labels(foo="d", org="prod").set(1)
        assert _series(gauge) == {("prod", "c"): 1.0, ("prod", "d"): 1.0}

    def test_no_cap_when_disabled(self, monkeypatch):
        monkeypatch.setenv("MAX_SERIES_PER_GAUGE", "0")
        gauge = make_gauge("g_cap_5", "doc", ["foo"])
        gauge.replace_org([({"foo": str(i)}, 1) for i in range(50)], org="prod")
        assert len(_series(gauge)) == 50
