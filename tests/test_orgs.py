"""Unit tests for orgs.py - org registry and multi-org connection building."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest


class TestGetOrgNames:
    def test_legacy_mode_uses_org_name_env(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CONFIG_FILE_PATH", str(tmp_path / "missing.json"))
        monkeypatch.setenv("ORG_NAME", "my-org")
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        assert orgs.get_org_names() == ["my-org"]

    def test_legacy_mode_defaults_to_default_when_org_name_unset(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CONFIG_FILE_PATH", str(tmp_path / "missing.json"))
        monkeypatch.delenv("ORG_NAME", raising=False)
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        assert orgs.get_org_names() == ["default"]

    def test_fleet_mode_uses_orgs_from_config(self, tmp_path, monkeypatch):
        cfg = {"orgs": ["prod", "sandbox-uat"]}
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps(cfg))
        monkeypatch.setenv("CONFIG_FILE_PATH", str(cfg_file))
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        assert orgs.get_org_names() == ["prod", "sandbox-uat"]


class TestIsFleetMode:
    def test_false_without_orgs(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CONFIG_FILE_PATH", str(tmp_path / "missing.json"))
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        assert orgs.is_fleet_mode() is False

    def test_true_with_orgs(self, tmp_path, monkeypatch):
        cfg = {"orgs": ["prod"]}
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps(cfg))
        monkeypatch.setenv("CONFIG_FILE_PATH", str(cfg_file))
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        assert orgs.is_fleet_mode() is True


class TestAuthUrlEnvVar:
    def test_legacy_mode_uses_plain_var(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CONFIG_FILE_PATH", str(tmp_path / "missing.json"))
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        assert orgs.auth_url_env_var("default") == "SALESFORCE_AUTH_URL"

    def test_fleet_mode_builds_suffixed_var(self, tmp_path, monkeypatch):
        cfg = {"orgs": ["prod", "sandbox-uat"]}
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps(cfg))
        monkeypatch.setenv("CONFIG_FILE_PATH", str(cfg_file))
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        assert orgs.auth_url_env_var("prod") == "SALESFORCE_AUTH_URL_PROD"
        assert orgs.auth_url_env_var("sandbox-uat") == "SALESFORCE_AUTH_URL_SANDBOX_UAT"


class TestBuildConnections:
    def test_connects_to_every_configured_org(self, tmp_path, monkeypatch):
        cfg = {"orgs": ["prod", "sandbox"]}
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps(cfg))
        monkeypatch.setenv("CONFIG_FILE_PATH", str(cfg_file))
        monkeypatch.setenv(
            "SALESFORCE_AUTH_URL_PROD", "force://id:secret:token@prod.my.salesforce.com"
        )
        monkeypatch.setenv(
            "SALESFORCE_AUTH_URL_SANDBOX", "force://id:secret:token@sandbox.my.salesforce.com"
        )
        from sfmon import config, orgs

        config.load_config(force_reload=True)

        fake_conn = object()
        with patch(
            "sfmon.orgs.get_salesforce_connection_url", return_value=fake_conn
        ) as mock_connect:
            connections = orgs.build_connections()

        assert connections == {"prod": fake_conn, "sandbox": fake_conn}
        assert mock_connect.call_count == 2

    def test_skips_org_that_fails_to_authenticate_without_raising(self, tmp_path, monkeypatch):
        cfg = {"orgs": ["prod", "broken"]}
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps(cfg))
        monkeypatch.setenv("CONFIG_FILE_PATH", str(cfg_file))
        monkeypatch.setenv(
            "SALESFORCE_AUTH_URL_PROD", "force://id:secret:token@prod.my.salesforce.com"
        )
        monkeypatch.delenv("SALESFORCE_AUTH_URL_BROKEN", raising=False)
        from sfmon import config, orgs

        config.load_config(force_reload=True)

        fake_conn = object()

        def fake_connect(url):
            if not url:
                raise ValueError("SFDX authentication URL is required")
            return fake_conn

        with patch("sfmon.orgs.get_salesforce_connection_url", side_effect=fake_connect):
            connections = orgs.build_connections()

        assert connections == {"prod": fake_conn}

    def test_legacy_single_org_connects_via_plain_auth_url(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CONFIG_FILE_PATH", str(tmp_path / "missing.json"))
        monkeypatch.setenv("ORG_NAME", "prod")
        monkeypatch.setenv("SALESFORCE_AUTH_URL", "force://id:secret:token@my.salesforce.com")
        from sfmon import config, orgs

        config.load_config(force_reload=True)

        fake_conn = object()
        with patch(
            "sfmon.orgs.get_salesforce_connection_url", return_value=fake_conn
        ) as mock_connect:
            connections = orgs.build_connections()

        assert connections == {"prod": fake_conn}
        mock_connect.assert_called_once_with(url="force://id:secret:token@my.salesforce.com")


class TestResolveAuthUrl:
    def test_no_backend_falls_back_to_env_var(self, monkeypatch):
        monkeypatch.delenv("SECRETS_BACKEND", raising=False)
        monkeypatch.setenv("SALESFORCE_AUTH_URL", "force://id:secret:token@my.salesforce.com")
        from sfmon import orgs

        assert orgs.resolve_auth_url("default") == "force://id:secret:token@my.salesforce.com"

    def test_unsupported_backend_raises(self, monkeypatch):
        monkeypatch.setenv("SECRETS_BACKEND", "vault")
        from sfmon import orgs

        with pytest.raises(ValueError, match="Unsupported SECRETS_BACKEND 'vault'"):
            orgs.resolve_auth_url("default")

    def test_aws_backend_fetches_secret_by_env_var_name(self, monkeypatch):
        monkeypatch.setenv("SECRETS_BACKEND", "aws")
        monkeypatch.delenv("AWS_SECRETS_PREFIX", raising=False)
        monkeypatch.setenv("ORG_NAME", "prod")
        from sfmon import orgs

        with patch(
            "sfmon.secrets_manager.get_secret_aws", return_value="force://a:b:c@x.salesforce.com"
        ) as mock_get:
            result = orgs.resolve_auth_url("prod")

        assert result == "force://a:b:c@x.salesforce.com"
        mock_get.assert_called_once_with("SALESFORCE_AUTH_URL")

    def test_aws_backend_honors_secrets_prefix(self, tmp_path, monkeypatch):
        cfg = {"orgs": ["prod"]}
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps(cfg))
        monkeypatch.setenv("CONFIG_FILE_PATH", str(cfg_file))
        monkeypatch.setenv("SECRETS_BACKEND", "aws")
        monkeypatch.setenv("AWS_SECRETS_PREFIX", "sfmon/")
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        with patch(
            "sfmon.secrets_manager.get_secret_aws", return_value="force://a:b:c@x.salesforce.com"
        ) as mock_get:
            orgs.resolve_auth_url("prod")

        mock_get.assert_called_once_with("sfmon/SALESFORCE_AUTH_URL_PROD")

    def test_aws_backend_missing_boto3_raises_clear_error(self, monkeypatch):
        monkeypatch.setenv("SECRETS_BACKEND", "aws")
        from sfmon import orgs

        with patch.dict(sys.modules, {"sfmon.secrets_manager": None}):
            with pytest.raises(RuntimeError, match="requires the boto3 package"):
                orgs.resolve_auth_url("default")

    def test_build_connections_skips_org_on_unsupported_backend(self, tmp_path, monkeypatch):
        cfg = {"orgs": ["prod"]}
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps(cfg))
        monkeypatch.setenv("CONFIG_FILE_PATH", str(cfg_file))
        monkeypatch.setenv("SECRETS_BACKEND", "azure")
        from sfmon import config, orgs

        config.load_config(force_reload=True)

        connections = orgs.build_connections()

        assert connections == {}


class TestConnectionRegistry:
    @pytest.fixture
    def legacy_org(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CONFIG_FILE_PATH", str(tmp_path / "missing.json"))
        monkeypatch.setenv("ORG_NAME", "prod")
        monkeypatch.setenv("SALESFORCE_AUTH_URL", "force://id:secret:token@my.salesforce.com")
        monkeypatch.delenv("SECRETS_BACKEND", raising=False)
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        return orgs

    def test_build_connections_populates_registry(self, legacy_org):
        orgs = legacy_org
        fake_conn = object()
        with patch("sfmon.orgs.get_salesforce_connection_url", return_value=fake_conn):
            orgs.build_connections()

        assert orgs.get_connection("prod") is fake_conn
        assert orgs.get_connection("missing") is None

    def test_reconnect_replaces_registry_entry(self, legacy_org):
        orgs = legacy_org
        old_conn, new_conn = object(), object()
        with patch("sfmon.orgs.get_salesforce_connection_url", return_value=old_conn):
            orgs.build_connections()

        with patch(
            "sfmon.orgs.get_salesforce_connection_url", return_value=new_conn
        ) as mock_connect:
            result = orgs.reconnect("prod", stale=old_conn)

        assert result is new_conn
        assert orgs.get_connection("prod") is new_conn
        mock_connect.assert_called_once_with(url="force://id:secret:token@my.salesforce.com")

    def test_reconnect_skips_login_when_already_refreshed(self, legacy_org):
        orgs = legacy_org
        old_conn, refreshed_conn = object(), object()
        with patch("sfmon.orgs.get_salesforce_connection_url", return_value=refreshed_conn):
            orgs.build_connections()

        with patch("sfmon.orgs.get_salesforce_connection_url") as mock_connect:
            result = orgs.reconnect("prod", stale=old_conn)

        assert result is refreshed_conn
        mock_connect.assert_not_called()

    def test_reconnect_failure_keeps_existing_connection(self, legacy_org):
        orgs = legacy_org
        old_conn = object()
        with patch("sfmon.orgs.get_salesforce_connection_url", return_value=old_conn):
            orgs.build_connections()

        with (
            patch(
                "sfmon.orgs.get_salesforce_connection_url", side_effect=RuntimeError("bad token")
            ),
            pytest.raises(RuntimeError),
        ):
            orgs.reconnect("prod", stale=old_conn)

        assert orgs.get_connection("prod") is old_conn


JWT_VARS = (
    "SALESFORCE_JWT_CLIENT_ID",
    "SALESFORCE_JWT_USERNAME",
    "SALESFORCE_JWT_KEY",
    "SALESFORCE_JWT_KEY_FILE",
    "SALESFORCE_JWT_LOGIN_URL",
    "SALESFORCE_JWT_AUDIENCE",
)


class TestJwtBearerFlow:
    @pytest.fixture
    def legacy(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CONFIG_FILE_PATH", str(tmp_path / "missing.json"))
        monkeypatch.setenv("ORG_NAME", "prod")
        monkeypatch.delenv("SECRETS_BACKEND", raising=False)
        monkeypatch.delenv("SALESFORCE_AUTH_URL", raising=False)
        for var in JWT_VARS:
            monkeypatch.delenv(var, raising=False)
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        return orgs

    def test_auth_url_used_when_no_jwt_client_id(self, legacy, monkeypatch):
        monkeypatch.setenv("SALESFORCE_AUTH_URL", "force://id:secret:token@my.salesforce.com")
        with (
            patch("sfmon.orgs.get_salesforce_connection_url") as mock_url,
            patch("sfmon.orgs.get_salesforce_connection_jwt") as mock_jwt,
        ):
            legacy.connect_org("prod")

        mock_url.assert_called_once()
        mock_jwt.assert_not_called()
        assert legacy.credential_source("prod") == "SALESFORCE_AUTH_URL"

    def test_jwt_used_when_client_id_set(self, legacy, monkeypatch):
        monkeypatch.setenv("SALESFORCE_AUTH_URL", "force://ignored")
        monkeypatch.setenv("SALESFORCE_JWT_CLIENT_ID", "consumer-key")
        monkeypatch.setenv("SALESFORCE_JWT_USERNAME", "monitor@example.com")
        monkeypatch.setenv("SALESFORCE_JWT_KEY", "-----BEGIN PRIVATE KEY-----\nabc\n-----END")
        monkeypatch.setenv("SALESFORCE_JWT_LOGIN_URL", "https://test.salesforce.com")
        fake_conn = object()
        with (
            patch("sfmon.orgs.get_salesforce_connection_url") as mock_url,
            patch("sfmon.orgs.get_salesforce_connection_jwt", return_value=fake_conn) as mock_jwt,
        ):
            assert legacy.connect_org("prod") is fake_conn

        mock_url.assert_not_called()
        mock_jwt.assert_called_once_with(
            client_id="consumer-key",
            username="monitor@example.com",
            private_key="-----BEGIN PRIVATE KEY-----\nabc\n-----END",
            login_url="https://test.salesforce.com",
            audience=None,
        )
        assert "SALESFORCE_JWT_CLIENT_ID" in legacy.credential_source("prod")

    def test_escaped_newlines_in_key_are_expanded(self, legacy, monkeypatch):
        monkeypatch.setenv("SALESFORCE_JWT_KEY", "-----BEGIN-----\\nabc\\n-----END-----")
        assert legacy.resolve_jwt_key("prod") == "-----BEGIN-----\nabc\n-----END-----"

    def test_key_file_wins_over_key(self, legacy, monkeypatch, tmp_path):
        key_file = tmp_path / "server.key"
        key_file.write_text("from-file")
        monkeypatch.setenv("SALESFORCE_JWT_KEY", "from-env")
        monkeypatch.setenv("SALESFORCE_JWT_KEY_FILE", str(key_file))
        assert legacy.resolve_jwt_key("prod") == "from-file"

    def test_unreadable_key_file_raises(self, legacy, monkeypatch, tmp_path):
        monkeypatch.setenv("SALESFORCE_JWT_KEY_FILE", str(tmp_path / "nope.key"))
        with pytest.raises(ValueError, match="Could not read JWT private key file"):
            legacy.resolve_jwt_key("prod")

    def test_missing_username_raises(self, legacy, monkeypatch):
        monkeypatch.setenv("SALESFORCE_JWT_CLIENT_ID", "consumer-key")
        monkeypatch.setenv("SALESFORCE_JWT_KEY", "key")
        with pytest.raises(ValueError, match="SALESFORCE_JWT_USERNAME is required"):
            legacy.connect_org("prod")

    def test_missing_key_raises(self, legacy, monkeypatch):
        monkeypatch.setenv("SALESFORCE_JWT_CLIENT_ID", "consumer-key")
        monkeypatch.setenv("SALESFORCE_JWT_USERNAME", "monitor@example.com")
        with pytest.raises(ValueError, match="SALESFORCE_JWT_KEY or SALESFORCE_JWT_KEY_FILE"):
            legacy.connect_org("prod")

    def test_aws_backend_fetches_jwt_key(self, legacy, monkeypatch):
        monkeypatch.setenv("SECRETS_BACKEND", "aws")
        monkeypatch.setenv("AWS_SECRETS_PREFIX", "sfmon/")
        with patch("sfmon.secrets_manager.get_secret_aws", return_value="pem") as mock_get:
            assert legacy.resolve_jwt_key("prod") == "pem"
        mock_get.assert_called_once_with("sfmon/SALESFORCE_JWT_KEY")

    def test_fleet_mode_mixes_flows_per_org(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps({"orgs": ["prod", "sandbox-uat"]}))
        monkeypatch.setenv("CONFIG_FILE_PATH", str(cfg_file))
        monkeypatch.delenv("SECRETS_BACKEND", raising=False)
        for var in JWT_VARS:
            monkeypatch.delenv(var, raising=False)
        monkeypatch.setenv("SALESFORCE_JWT_CLIENT_ID_PROD", "prod-key")
        monkeypatch.setenv("SALESFORCE_JWT_USERNAME_PROD", "monitor@prod.example.com")
        monkeypatch.setenv("SALESFORCE_JWT_KEY_PROD", "prod-pem")
        monkeypatch.setenv(
            "SALESFORCE_AUTH_URL_SANDBOX_UAT", "force://id::token@uat.sandbox.my.salesforce.com"
        )
        from sfmon import config, orgs

        config.load_config(force_reload=True)
        jwt_conn, url_conn = object(), object()
        with (
            patch("sfmon.orgs.get_salesforce_connection_jwt", return_value=jwt_conn) as mock_jwt,
            patch("sfmon.orgs.get_salesforce_connection_url", return_value=url_conn) as mock_url,
        ):
            connections = orgs.build_connections()

        assert connections == {"prod": jwt_conn, "sandbox-uat": url_conn}
        assert mock_jwt.call_args.kwargs["client_id"] == "prod-key"
        mock_url.assert_called_once_with(url="force://id::token@uat.sandbox.my.salesforce.com")

    def test_reconnect_uses_jwt(self, legacy, monkeypatch):
        monkeypatch.setenv("SALESFORCE_JWT_CLIENT_ID", "consumer-key")
        monkeypatch.setenv("SALESFORCE_JWT_USERNAME", "monitor@example.com")
        monkeypatch.setenv("SALESFORCE_JWT_KEY", "pem")
        old_conn, new_conn = object(), object()
        with patch("sfmon.orgs.get_salesforce_connection_jwt", return_value=old_conn):
            legacy.build_connections()
        with patch("sfmon.orgs.get_salesforce_connection_jwt", return_value=new_conn) as mock_jwt:
            assert legacy.reconnect("prod", stale=old_conn) is new_conn
        mock_jwt.assert_called_once()


class TestRetryMissingOrgs:
    @pytest.fixture
    def fleet(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps({"orgs": ["prod", "late"]}))
        monkeypatch.setenv("CONFIG_FILE_PATH", str(cfg_file))
        monkeypatch.setenv(
            "SALESFORCE_AUTH_URL_PROD", "force://id:secret:token@prod.my.salesforce.com"
        )
        monkeypatch.setenv(
            "SALESFORCE_AUTH_URL_LATE", "force://id:secret:token@late.my.salesforce.com"
        )
        from sfmon import config, orgs, self_metrics

        config.load_config(force_reload=True)
        self_metrics.org_connected_gauge.clear_all()
        yield orgs
        self_metrics.org_connected_gauge.clear_all()

    @staticmethod
    def _connected(org):
        from sfmon import self_metrics

        return self_metrics.org_connected_gauge._values.get((("org", org),))

    def _start_with_late_failing(self, orgs):
        prod_conn = object()

        def fake_connect(url):
            if "late" in url:
                raise ValueError("invalid_client_id")
            return prod_conn

        with patch("sfmon.orgs.get_salesforce_connection_url", side_effect=fake_connect):
            orgs.build_connections()
        return prod_conn

    def test_failed_org_is_missing_and_marked_not_connected(self, fleet):
        self._start_with_late_failing(fleet)

        assert fleet.missing_orgs() == ["late"]
        assert self._connected("prod") == 1
        assert self._connected("late") == 0

    def test_connect_missing_registers_org_once_login_works(self, fleet):
        prod_conn = self._start_with_late_failing(fleet)
        late_conn = object()

        with patch(
            "sfmon.orgs.get_salesforce_connection_url", return_value=late_conn
        ) as mock_connect:
            connected = fleet.connect_missing()

        assert connected == {"late": late_conn}
        mock_connect.assert_called_once_with(url="force://id:secret:token@late.my.salesforce.com")
        assert fleet.get_connection("late") is late_conn
        assert fleet.get_connection("prod") is prod_conn
        assert fleet.missing_orgs() == []
        assert self._connected("late") == 1

    def test_connect_missing_keeps_retrying_an_org_that_still_fails(self, fleet):
        self._start_with_late_failing(fleet)

        with patch(
            "sfmon.orgs.get_salesforce_connection_url", side_effect=ValueError("still broken")
        ):
            assert fleet.connect_missing() == {}

        assert fleet.missing_orgs() == ["late"]
        assert self._connected("late") == 0


class TestLoginMetrics:
    @pytest.fixture
    def legacy(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CONFIG_FILE_PATH", str(tmp_path / "missing.json"))
        monkeypatch.setenv("ORG_NAME", "prod")
        monkeypatch.setenv("SALESFORCE_AUTH_URL", "force://id:secret:token@my.salesforce.com")
        from sfmon import config, orgs, self_metrics

        config.load_config(force_reload=True)
        gauges = (
            self_metrics.org_connected_gauge,
            self_metrics.org_reauthentications_gauge,
            self_metrics.org_login_failures_gauge,
            self_metrics.org_last_login_gauge,
            self_metrics.org_info_gauge,
        )
        for g in gauges:
            g.clear_all()
        yield orgs
        for g in gauges:
            g.clear_all()

    @staticmethod
    def _value(name, org="prod"):
        from sfmon import self_metrics

        return getattr(self_metrics, name)._values.get((("org", org),))

    def test_startup_login_sets_last_login_not_reauth(self, legacy):
        with patch("sfmon.orgs.get_salesforce_connection_url", return_value=object()):
            legacy.build_connections()

        assert self._value("org_last_login_gauge") > 0
        assert self._value("org_reauthentications_gauge") is None
        assert self._value("org_login_failures_gauge") is None

    def test_login_publishes_instance_url(self, legacy):
        from sfmon import self_metrics

        conn = SimpleNamespace(sf_instance="acme.my.salesforce.com")
        with patch("sfmon.orgs.get_salesforce_connection_url", return_value=conn):
            legacy.build_connections()

        assert self_metrics.org_info_gauge._values == {
            (("instance_url", "https://acme.my.salesforce.com"), ("org", "prod")): 1.0
        }

    def test_reconnect_replaces_instance_url(self, legacy):
        from sfmon import self_metrics

        old = SimpleNamespace(sf_instance="old.my.salesforce.com")
        new = SimpleNamespace(sf_instance="new.my.salesforce.com")
        with patch("sfmon.orgs.get_salesforce_connection_url", side_effect=[old, new]):
            legacy.build_connections()
            legacy.reconnect("prod")

        assert list(self_metrics.org_info_gauge._values) == [
            (("instance_url", "https://new.my.salesforce.com"), ("org", "prod"))
        ]

    def test_startup_failure_counts_a_failed_login(self, legacy):
        with patch("sfmon.orgs.get_salesforce_connection_url", side_effect=ValueError("bad")):
            legacy.build_connections()

        assert self._value("org_login_failures_gauge") == 1
        assert self._value("org_last_login_gauge") is None

    def test_reconnect_counts_reauthentications(self, legacy):
        with patch("sfmon.orgs.get_salesforce_connection_url", return_value=object()):
            legacy.build_connections()
            first = self._value("org_last_login_gauge")
            legacy.reconnect("prod")
            legacy.reconnect("prod")

        assert self._value("org_reauthentications_gauge") == 2
        assert self._value("org_last_login_gauge") >= first

    def test_failed_reconnect_counts_a_failure_and_still_raises(self, legacy):
        with patch("sfmon.orgs.get_salesforce_connection_url", return_value=object()):
            legacy.build_connections()
        with (
            patch("sfmon.orgs.get_salesforce_connection_url", side_effect=ValueError("revoked")),
            pytest.raises(ValueError),
        ):
            legacy.reconnect("prod")

        assert self._value("org_login_failures_gauge") == 1
        assert self._value("org_reauthentications_gauge") is None

    def test_reconnect_that_reuses_a_fresh_session_is_not_counted(self, legacy):
        with patch("sfmon.orgs.get_salesforce_connection_url", return_value=object()):
            legacy.build_connections()
        stale = object()
        legacy.reconnect("prod", stale=stale)

        assert self._value("org_reauthentications_gauge") is None

    def test_retry_records_failure_then_login(self, legacy):
        with patch("sfmon.orgs.get_salesforce_connection_url", side_effect=ValueError("bad")):
            legacy.build_connections()
            legacy.connect_missing()
        with patch("sfmon.orgs.get_salesforce_connection_url", return_value=object()):
            legacy.connect_missing()

        assert self._value("org_login_failures_gauge") == 2
        assert self._value("org_last_login_gauge") > 0
        assert self._value("org_reauthentications_gauge") is None
