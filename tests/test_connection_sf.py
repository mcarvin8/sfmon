"""Unit tests for connection_sf.py – requests is mocked, no sf CLI involved."""

from unittest.mock import MagicMock, patch

import pytest
import requests

VERSIONS_RESPONSE = [
    {"version": "58.0", "label": "Winter '24", "url": "/services/data/v58.0"},
    {"version": "60.0", "label": "Summer '24", "url": "/services/data/v60.0"},
    {"version": "59.0", "label": "Spring '24", "url": "/services/data/v59.0"},
]


def _mock_versions_response():
    mock_response = MagicMock()
    mock_response.json.return_value = VERSIONS_RESPONSE
    mock_response.raise_for_status.return_value = None
    return mock_response


class TestGetSalesforceConnectionUrl:
    def test_raises_on_empty_url(self):
        from sfmon import connection_sf

        with pytest.raises(ValueError, match="SFDX authentication URL"):
            connection_sf.get_salesforce_connection_url("")

    def test_raises_on_none_url(self):
        from sfmon import connection_sf

        with pytest.raises(ValueError):
            connection_sf.get_salesforce_connection_url(None)

    def test_raises_on_malformed_url(self):
        from sfmon import connection_sf

        with pytest.raises(ValueError, match="Invalid SFDX auth URL format"):
            connection_sf.get_salesforce_connection_url("not-a-valid-sfdx-url")

    def test_http_url_is_upgraded_to_https(self):
        from sfmon import connection_sf

        assert connection_sf._https_url("http://login.salesforce.com") == (
            "https://login.salesforce.com"
        )

    def test_successful_connection(self):
        mock_token_response = MagicMock()
        mock_token_response.json.return_value = {
            "access_token": "test_token_abc123",
            "instance_url": "https://myorg.my.salesforce.com",
        }

        mock_sf_instance = MagicMock()

        with (
            patch("requests.post", return_value=mock_token_response) as mock_post,
            patch("requests.get", return_value=_mock_versions_response()) as mock_get,
            patch("sfmon.connection_sf.Salesforce", return_value=mock_sf_instance) as mock_sf_cls,
        ):
            from sfmon import connection_sf

            result = connection_sf.get_salesforce_connection_url(
                "force://clientid:clientsecret:refreshtoken@https://login.salesforce.com"
            )

            assert result is mock_sf_instance
            mock_post.assert_called_once_with(
                "https://login.salesforce.com/services/oauth2/token",
                data={
                    "grant_type": "refresh_token",
                    "client_id": "clientid",
                    "refresh_token": "refreshtoken",
                    "client_secret": "clientsecret",
                },
                timeout=30,
            )
            mock_sf_cls.assert_called_once_with(
                instance_url="https://myorg.my.salesforce.com",
                session_id="test_token_abc123",
                domain="login",
                version="60.0",
            )
            mock_get.assert_called_once_with(
                "https://myorg.my.salesforce.com/services/data/",
                headers={"Authorization": "Bearer test_token_abc123"},
                timeout=30,
            )

    def test_platform_cli_url_with_empty_secret(self):
        mock_token_response = MagicMock()
        mock_token_response.json.return_value = {
            "access_token": "test_token_abc123",
            "instance_url": "https://myorg.my.salesforce.com",
        }

        with (
            patch("requests.post", return_value=mock_token_response) as mock_post,
            patch("requests.get", return_value=_mock_versions_response()),
            patch("sfmon.connection_sf.Salesforce", return_value=MagicMock()),
        ):
            from sfmon import connection_sf

            connection_sf.get_salesforce_connection_url(
                "force://PlatformCLI::refreshtoken@login.salesforce.com"
            )

            _, kwargs = mock_post.call_args
            assert mock_post.call_args.args[0] == (
                "https://login.salesforce.com/services/oauth2/token"
            )
            assert "client_secret" not in kwargs["data"]
            assert kwargs["data"]["client_id"] == "PlatformCLI"

    def test_sandbox_url_uses_test_domain(self):
        mock_token_response = MagicMock()
        mock_token_response.json.return_value = {
            "access_token": "sandbox_token",
            "instance_url": "https://myorg--sandbox.sandbox.my.salesforce.com",
        }

        with (
            patch("requests.post", return_value=mock_token_response),
            patch("requests.get", return_value=_mock_versions_response()),
            patch("sfmon.connection_sf.Salesforce") as mock_sf_cls,
        ):
            mock_sf_cls.return_value = MagicMock()
            from sfmon import connection_sf

            connection_sf.get_salesforce_connection_url(
                "force://clientid:clientsecret:refreshtoken@https://test.salesforce.com"
            )

            _, kwargs = mock_sf_cls.call_args
            assert kwargs["domain"] == "test"

    def test_http_error_propagates(self):
        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = requests.HTTPError("Auth failed")
        mock_response.text = "Auth failed"

        with patch("requests.post", return_value=mock_response):
            from sfmon import connection_sf

            with pytest.raises(requests.HTTPError):
                connection_sf.get_salesforce_connection_url(
                    "force://clientid:clientsecret:badtoken@https://login.salesforce.com"
                )

    def test_http_error_carries_salesforce_reason(self):
        # Seen in a fleet soak: the per-org log line said only "400 Client
        # Error: Bad Request", and the reason sat on a line with no org name.
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.raise_for_status.side_effect = requests.HTTPError(
            "400 Client Error: Bad Request for url: https://x/services/oauth2/token"
        )
        mock_response.json.return_value = {
            "error": "invalid_app_access",
            "error_description": "user is not admin approved to access this app",
        }

        with (
            patch("requests.post", return_value=mock_response),
            patch("sfmon.connection_sf.logger") as mock_logger,
        ):
            from sfmon import connection_sf

            with pytest.raises(requests.HTTPError) as err:
                connection_sf.get_salesforce_connection_url(
                    "force://clientid:clientsecret:token@https://login.salesforce.com"
                )
        assert str(err.value) == (
            "Salesforce refused the login (400): "
            "invalid_app_access: user is not admin approved to access this app"
        )
        assert err.value.response is mock_response
        mock_logger.error.assert_not_called()  # the caller logs it, with the org

    @pytest.mark.parametrize(
        ("body", "text", "expected"),
        [
            ({"error": "invalid_grant"}, "", "invalid_grant"),
            (
                ValueError("not json"),
                "<html>Down for maintenance</html>",
                "<html>Down for maintenance</html>",
            ),
            (ValueError("not json"), "", "no response body"),
        ],
    )
    def test_http_error_without_description(self, body, text, expected):
        mock_response = MagicMock()
        mock_response.status_code = 503
        mock_response.raise_for_status.side_effect = requests.HTTPError("503")
        if isinstance(body, Exception):
            mock_response.json.side_effect = body
        else:
            mock_response.json.return_value = body
        mock_response.text = text

        with patch("requests.post", return_value=mock_response):
            from sfmon import connection_sf

            with pytest.raises(requests.HTTPError) as err:
                connection_sf.get_salesforce_connection_url(
                    "force://clientid:clientsecret:token@https://login.salesforce.com"
                )
        assert str(err.value) == f"Salesforce refused the login (503): {expected}"

    def test_missing_key_propagates(self):
        mock_response = MagicMock()
        mock_response.json.return_value = {}

        with patch("requests.post", return_value=mock_response):
            from sfmon import connection_sf

            with pytest.raises(KeyError):
                connection_sf.get_salesforce_connection_url(
                    "force://clientid:clientsecret:refreshtoken@https://login.salesforce.com"
                )


class TestGetLatestApiVersion:
    def test_returns_highest_version(self):
        from sfmon import connection_sf

        with patch("requests.get", return_value=_mock_versions_response()):
            result = connection_sf._get_latest_api_version(
                "https://myorg.my.salesforce.com", "token"
            )
        assert result == "60.0"

    def test_falls_back_on_request_exception(self):
        from sfmon import connection_sf

        with patch("requests.get", side_effect=requests.ConnectionError("network down")):
            result = connection_sf._get_latest_api_version(
                "https://myorg.my.salesforce.com", "token"
            )
        assert result == connection_sf.DEFAULT_API_VERSION

    def test_falls_back_on_malformed_json(self):
        from sfmon import connection_sf

        mock_response = MagicMock()
        mock_response.raise_for_status.return_value = None
        mock_response.json.return_value = "not-a-list"
        with patch("requests.get", return_value=mock_response):
            result = connection_sf._get_latest_api_version(
                "https://myorg.my.salesforce.com", "token"
            )
        assert result == connection_sf.DEFAULT_API_VERSION

    def test_falls_back_on_missing_version_key(self):
        from sfmon import connection_sf

        mock_response = MagicMock()
        mock_response.raise_for_status.return_value = None
        mock_response.json.return_value = [{"label": "no version key here"}]
        with patch("requests.get", return_value=mock_response):
            result = connection_sf._get_latest_api_version(
                "https://myorg.my.salesforce.com", "token"
            )
        assert result == connection_sf.DEFAULT_API_VERSION


@pytest.fixture(scope="module")
def rsa_keypair():
    """A throwaway RSA key pair: (private PEM, public key object)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return pem, key.public_key()


def _mock_token_response(instance_url="https://myorg.my.salesforce.com"):
    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {
        "access_token": "jwt_access_token",
        "instance_url": instance_url,
    }
    return mock_response


class TestGetSalesforceConnectionJwt:
    def _connect(self, rsa_keypair, **kwargs):
        from sfmon import connection_sf

        pem, _ = rsa_keypair
        args = {"client_id": "consumer-key", "username": "monitor@example.com", "private_key": pem}
        args.update(kwargs)
        with (
            patch("requests.post", return_value=_mock_token_response()) as mock_post,
            patch("requests.get", return_value=_mock_versions_response()),
            patch("sfmon.connection_sf.Salesforce", return_value=MagicMock()) as mock_sf_cls,
        ):
            result = connection_sf.get_salesforce_connection_jwt(**args)
        return result, mock_post, mock_sf_cls

    def _claims(self, rsa_keypair, mock_post, audience):
        import jwt

        _, public_key = rsa_keypair
        assertion = mock_post.call_args.kwargs["data"]["assertion"]
        return jwt.decode(assertion, public_key, algorithms=["RS256"], audience=audience)

    def test_posts_signed_assertion_to_login_url(self, rsa_keypair):
        result, mock_post, mock_sf_cls = self._connect(rsa_keypair)

        assert result is mock_sf_cls.return_value
        assert mock_post.call_args.args[0] == "https://login.salesforce.com/services/oauth2/token"
        data = mock_post.call_args.kwargs["data"]
        assert data["grant_type"] == "urn:ietf:params:oauth:grant-type:jwt-bearer"
        claims = self._claims(rsa_keypair, mock_post, "https://login.salesforce.com")
        assert claims["iss"] == "consumer-key"
        assert claims["sub"] == "monitor@example.com"
        mock_sf_cls.assert_called_once_with(
            instance_url="https://myorg.my.salesforce.com",
            session_id="jwt_access_token",
            domain="login",
            version="60.0",
        )

    def test_assertion_expires_within_minutes(self, rsa_keypair):
        import time

        _, mock_post, _ = self._connect(rsa_keypair)
        claims = self._claims(rsa_keypair, mock_post, "https://login.salesforce.com")
        assert 0 < claims["exp"] - time.time() <= 180

    def test_sandbox_login_url_uses_test_audience(self, rsa_keypair):
        _, mock_post, _ = self._connect(rsa_keypair, login_url="test.salesforce.com/")

        assert mock_post.call_args.args[0] == "https://test.salesforce.com/services/oauth2/token"
        self._claims(rsa_keypair, mock_post, "https://test.salesforce.com")

    def test_my_domain_sandbox_url_uses_test_audience(self, rsa_keypair):
        url = "https://acme--uat.sandbox.my.salesforce.com"
        _, mock_post, _ = self._connect(rsa_keypair, login_url=url)

        assert mock_post.call_args.args[0] == f"{url}/services/oauth2/token"
        self._claims(rsa_keypair, mock_post, "https://test.salesforce.com")

    @pytest.mark.parametrize(
        "url",
        [
            "https://name-dev-ed.scratch.my.salesforce.com",
            "https://acme--uat.my.salesforce.com",
        ],
    )
    def test_scratch_and_legacy_sandbox_urls_use_test_audience(self, rsa_keypair, url):
        _, mock_post, _ = self._connect(rsa_keypair, login_url=url)
        self._claims(rsa_keypair, mock_post, "https://test.salesforce.com")

    def test_my_domain_production_url_uses_login_audience(self, rsa_keypair):
        url = "https://acme.my.salesforce.com"
        _, mock_post, _ = self._connect(rsa_keypair, login_url=url)

        assert mock_post.call_args.args[0] == f"{url}/services/oauth2/token"
        self._claims(rsa_keypair, mock_post, "https://login.salesforce.com")

    def test_explicit_audience_wins(self, rsa_keypair):
        _, mock_post, _ = self._connect(rsa_keypair, audience="https://custom.example.com")
        self._claims(rsa_keypair, mock_post, "https://custom.example.com")

    @pytest.mark.parametrize("missing", ["client_id", "username", "private_key"])
    def test_missing_argument_raises(self, rsa_keypair, missing):
        from sfmon import connection_sf

        args = {"client_id": "id", "username": "user", "private_key": rsa_keypair[0]}
        args[missing] = ""
        with pytest.raises(ValueError, match=missing):
            connection_sf.get_salesforce_connection_jwt(**args)

    def test_invalid_key_raises_value_error_without_key_material(self):
        from sfmon import connection_sf

        with pytest.raises(ValueError, match="Could not sign the JWT") as excinfo:
            connection_sf.get_salesforce_connection_jwt("id", "user", "not-a-pem-key")
        assert excinfo.value.__cause__ is None

    def test_rejected_assertion_propagates_http_error(self, rsa_keypair):
        from sfmon import connection_sf

        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = requests.HTTPError("400")
        mock_response.text = '{"error":"invalid_grant"}'
        with patch("requests.post", return_value=mock_response):
            with pytest.raises(requests.HTTPError):
                connection_sf.get_salesforce_connection_jwt("id", "user", rsa_keypair[0])
