"""Tests for metrics_server.py and healthcheck.py, against real HTTP/HTTPS servers.

Certificates are generated per test session: a CA, a server cert for
localhost, a client cert signed by the CA and one signed by an unrelated CA.
"""

import datetime
import ipaddress
import ssl
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

TLS_VARS = ("METRICS_TLS_CERT_FILE", "METRICS_TLS_KEY_FILE", "METRICS_TLS_CLIENT_CA_FILE")


def _key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _cert(subject_key, cn, issuer_key=None, issuer_cn=None, ca=False, usage=None, sans=None):
    now = datetime.datetime.now(datetime.UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(_name(cn))
        .issuer_name(_name(issuer_cn or cn))
        .public_key(subject_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(subject_key.public_key()), critical=False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(
                (issuer_key or subject_key).public_key()
            ),
            critical=False,
        )
    )
    if ca:
        builder = builder.add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_cert_sign=True,
                crl_sign=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
    if usage:
        builder = builder.add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
    if sans:
        builder = builder.add_extension(x509.SubjectAlternativeName(sans), critical=False)
    return builder.sign(issuer_key or subject_key, hashes.SHA256())


def _write(path, *objs):
    data = b""
    for obj in objs:
        if isinstance(obj, x509.Certificate):
            data += obj.public_bytes(serialization.Encoding.PEM)
        else:
            data += obj.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
    path.write_bytes(data)
    return str(path)


@pytest.fixture(scope="session")
def pki(tmp_path_factory):
    d = tmp_path_factory.mktemp("pki")
    ca_key, other_ca_key = _key(), _key()
    ca = _cert(ca_key, "test-ca", ca=True)
    other_ca = _cert(other_ca_key, "other-ca", ca=True)
    server_key, client_key, rogue_key = _key(), _key(), _key()
    server = _cert(
        server_key,
        "localhost",
        ca_key,
        "test-ca",
        usage=ExtendedKeyUsageOID.SERVER_AUTH,
        sans=[x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))],
    )
    client = _cert(
        client_key, "prometheus", ca_key, "test-ca", usage=ExtendedKeyUsageOID.CLIENT_AUTH
    )
    rogue = _cert(
        rogue_key, "rogue", other_ca_key, "other-ca", usage=ExtendedKeyUsageOID.CLIENT_AUTH
    )
    return {
        "ca": _write(d / "ca.crt", ca),
        "other_ca": _write(d / "other-ca.crt", other_ca),
        "server_cert": _write(d / "server.crt", server),
        "server_key": _write(d / "server.key", server_key),
        "server_combined": _write(d / "server.pem", server, server_key),
        "client_cert": _write(d / "client.crt", client),
        "client_key": _write(d / "client.key", client_key),
        "rogue_cert": _write(d / "rogue.crt", rogue),
        "rogue_key": _write(d / "rogue.key", rogue_key),
        "garbage": str((d / "garbage.pem").write_text("not a cert") and d / "garbage.pem"),
    }


@pytest.fixture
def env(monkeypatch):
    for var in TLS_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("METRICS_PORT", "0")
    return monkeypatch


@pytest.fixture
def serve():
    """Start the metrics server from the current env; shut it down after."""
    from sfmon import metrics_server

    started = []

    def _serve():
        server, _thread = metrics_server.start_metrics_server()
        started.append(server)
        return server.server_port

    yield _serve
    for server in started:
        server.shutdown()
        server.server_close()


def _get(url, context=None):
    with urllib.request.urlopen(url, timeout=5, context=context) as response:
        return response.status, response.read().decode()


def _client_context(pki, cert=None, key=None):
    context = ssl.create_default_context(cafile=pki["ca"])
    if cert:
        context.load_cert_chain(cert, key)
    return context


class TestTlsOptions:
    def test_plain_http_by_default(self, env):
        from sfmon import metrics_server

        assert metrics_server.tls_options() == {}
        assert metrics_server.describe({}) == "http"

    def test_cert_and_key_enable_https(self, env, pki):
        from sfmon import metrics_server

        env.setenv("METRICS_TLS_CERT_FILE", pki["server_cert"])
        env.setenv("METRICS_TLS_KEY_FILE", pki["server_key"])
        options = metrics_server.tls_options()
        assert options == {"certfile": pki["server_cert"], "keyfile": pki["server_key"]}
        assert metrics_server.describe(options) == "https"

    def test_combined_pem_needs_no_key_file(self, env, pki):
        from sfmon import metrics_server

        env.setenv("METRICS_TLS_CERT_FILE", pki["server_combined"])
        assert metrics_server.tls_options()["keyfile"] is None

    def test_client_ca_enables_mtls(self, env, pki):
        from sfmon import metrics_server

        env.setenv("METRICS_TLS_CERT_FILE", pki["server_cert"])
        env.setenv("METRICS_TLS_KEY_FILE", pki["server_key"])
        env.setenv("METRICS_TLS_CLIENT_CA_FILE", pki["ca"])
        options = metrics_server.tls_options()
        assert options["client_cafile"] == pki["ca"]
        assert options["client_auth_required"] is True
        assert metrics_server.describe(options) == "https+mtls"

    @pytest.mark.parametrize("var", ["METRICS_TLS_KEY_FILE", "METRICS_TLS_CLIENT_CA_FILE"])
    def test_tls_option_without_cert_raises(self, env, pki, var):
        from sfmon import metrics_server

        env.setenv(var, pki["ca"])
        with pytest.raises(metrics_server.MetricsServerConfigError, match="METRICS_TLS_CERT_FILE"):
            metrics_server.tls_options()

    def test_missing_file_raises(self, env, tmp_path):
        from sfmon import metrics_server

        env.setenv("METRICS_TLS_CERT_FILE", str(tmp_path / "nope.crt"))
        with pytest.raises(metrics_server.MetricsServerConfigError, match="isn't a readable file"):
            metrics_server.tls_options()

    def test_cert_without_key_raises(self, env, pki):
        from sfmon import metrics_server

        env.setenv("METRICS_TLS_CERT_FILE", pki["server_cert"])
        with pytest.raises(metrics_server.MetricsServerConfigError, match="certificate/key"):
            metrics_server.tls_options()

    def test_mismatched_key_raises(self, env, pki):
        from sfmon import metrics_server

        env.setenv("METRICS_TLS_CERT_FILE", pki["server_cert"])
        env.setenv("METRICS_TLS_KEY_FILE", pki["client_key"])
        with pytest.raises(metrics_server.MetricsServerConfigError, match="certificate/key"):
            metrics_server.tls_options()

    def test_bad_client_ca_raises(self, env, pki):
        from sfmon import metrics_server

        env.setenv("METRICS_TLS_CERT_FILE", pki["server_combined"])
        env.setenv("METRICS_TLS_CLIENT_CA_FILE", pki["garbage"])
        with pytest.raises(metrics_server.MetricsServerConfigError, match="CLIENT_CA_FILE"):
            metrics_server.tls_options()

    @pytest.mark.parametrize("value", ["abc", "70000", "-1"])
    def test_invalid_port_raises(self, env, value):
        from sfmon import metrics_server

        env.setenv("METRICS_PORT", value)
        with pytest.raises(metrics_server.MetricsServerConfigError, match="METRICS_PORT"):
            metrics_server.metrics_port()

    def test_default_port(self, env):
        from sfmon import metrics_server

        env.delenv("METRICS_PORT")
        assert metrics_server.metrics_port() == 9001


class TestServing:
    def test_plain_http(self, env, serve):
        port = serve()
        status, _ = _get(f"http://127.0.0.1:{port}/metrics")
        assert status == 200

    def test_https_serves_and_refuses_plain_http(self, env, pki, serve):
        env.setenv("METRICS_TLS_CERT_FILE", pki["server_cert"])
        env.setenv("METRICS_TLS_KEY_FILE", pki["server_key"])
        port = serve()

        status, _ = _get(f"https://127.0.0.1:{port}/metrics", _client_context(pki))
        assert status == 200
        with pytest.raises((urllib.error.URLError, ConnectionError)):
            _get(f"http://127.0.0.1:{port}/metrics")

    def test_mtls_requires_trusted_client_cert(self, env, pki, serve):
        env.setenv("METRICS_TLS_CERT_FILE", pki["server_cert"])
        env.setenv("METRICS_TLS_KEY_FILE", pki["server_key"])
        env.setenv("METRICS_TLS_CLIENT_CA_FILE", pki["ca"])
        port = serve()
        url = f"https://127.0.0.1:{port}/metrics"

        trusted = _client_context(pki, pki["client_cert"], pki["client_key"])
        assert _get(url, trusted)[0] == 200

        for context in (
            _client_context(pki),  # no client cert
            _client_context(pki, pki["rogue_cert"], pki["rogue_key"]),  # untrusted CA
        ):
            with pytest.raises((urllib.error.URLError, ConnectionError, ssl.SSLError)):
                _get(url, context)

    def test_invalid_config_fails_before_listening(self, env, tmp_path):
        from sfmon import metrics_server

        env.setenv("METRICS_TLS_CERT_FILE", str(tmp_path / "missing.crt"))
        with (
            patch("sfmon.metrics_server.start_http_server") as mock_start,
            pytest.raises(metrics_server.MetricsServerConfigError),
        ):
            metrics_server.start_metrics_server()
        mock_start.assert_not_called()


class TestHealthcheck:
    def _check(self, env, port):
        from sfmon import healthcheck

        env.setenv("METRICS_PORT", str(port))
        return healthcheck.check()

    def test_http(self, env, serve):
        assert self._check(env, serve()) is True

    def test_https_without_verifying_cert(self, env, pki, serve):
        env.setenv("METRICS_TLS_CERT_FILE", pki["server_cert"])
        env.setenv("METRICS_TLS_KEY_FILE", pki["server_key"])
        assert self._check(env, serve()) is True

    def test_mtls_checks_tcp(self, env, pki, serve):
        env.setenv("METRICS_TLS_CERT_FILE", pki["server_cert"])
        env.setenv("METRICS_TLS_KEY_FILE", pki["server_key"])
        env.setenv("METRICS_TLS_CLIENT_CA_FILE", pki["ca"])
        assert self._check(env, serve()) is True

    def test_down_returns_false(self, env, serve):
        port = serve()
        # Ask for HTTPS from a plain HTTP server: the request fails.
        env.setenv("METRICS_TLS_CERT_FILE", "set")
        assert self._check(env, port) is False

    def test_nothing_listening_returns_false(self, env):
        import socket

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            free_port = s.getsockname()[1]
        assert self._check(env, free_port) is False

    def test_main_exit_code(self, env):
        from sfmon import healthcheck

        with patch("sfmon.healthcheck.check", return_value=False), pytest.raises(SystemExit) as e:
            healthcheck.main()
        assert e.value.code == 1
