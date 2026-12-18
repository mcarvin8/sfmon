"""
Metrics endpoint: serves the Prometheus registry over HTTP, HTTPS or mutual TLS.

Plain HTTP stays the default. Setting METRICS_TLS_CERT_FILE serves HTTPS;
adding METRICS_TLS_CLIENT_CA_FILE also requires every scraper to present a
client certificate signed by that CA (mTLS), so only trusted scrapers can read
the metrics, some of which carry usernames and emails.

prometheus_client loads the certificate once at startup: after rotating it,
restart SFMon (e.g. roll the pod) to serve the new one.

Environment variables:
    - METRICS_PORT: Port to listen on (default: 9001)
    - METRICS_TLS_CERT_FILE: PEM server certificate (chain). Enables HTTPS.
    - METRICS_TLS_KEY_FILE: PEM private key for the certificate. Optional when
      the key is in METRICS_TLS_CERT_FILE.
    - METRICS_TLS_CLIENT_CA_FILE: PEM CA bundle for client certificates.
      Enables mTLS; requires METRICS_TLS_CERT_FILE.
"""

import os
import ssl

from prometheus_client import start_http_server

from .logger import logger

DEFAULT_METRICS_PORT = 9001


class MetricsServerConfigError(ValueError):
    """The METRICS_* environment variables can't be used as given."""


def metrics_port():
    """Return the port from METRICS_PORT, or the default."""
    raw = os.getenv("METRICS_PORT", "").strip()
    if not raw:
        return DEFAULT_METRICS_PORT
    try:
        port = int(raw)
    except ValueError:
        raise MetricsServerConfigError(f"METRICS_PORT must be a number, got '{raw}'") from None
    if not 0 <= port <= 65535:
        raise MetricsServerConfigError(f"METRICS_PORT must be 0-65535, got {port}")
    return port


def _env_file(name):
    path = os.getenv(name, "").strip()
    if path and not os.path.isfile(path):
        raise MetricsServerConfigError(f"{name} points to '{path}', which isn't a readable file")
    return path or None


def tls_options():
    """Build start_http_server()'s TLS keyword arguments from the environment.

    Returns an empty dict for plain HTTP. Raises MetricsServerConfigError when
    a file is missing or the variables don't make sense together, so a typo
    fails at startup instead of silently serving plain HTTP.
    """
    certfile = _env_file("METRICS_TLS_CERT_FILE")
    keyfile = _env_file("METRICS_TLS_KEY_FILE")
    client_cafile = _env_file("METRICS_TLS_CLIENT_CA_FILE")

    if not certfile:
        if keyfile or client_cafile:
            raise MetricsServerConfigError(
                "METRICS_TLS_KEY_FILE and METRICS_TLS_CLIENT_CA_FILE need "
                "METRICS_TLS_CERT_FILE to be set"
            )
        return {}

    # Load once here so a bad cert, key or CA fails with a clear message
    # before the server thread starts, not as an opaque ssl error inside it.
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    try:
        context.load_cert_chain(certfile, keyfile)
    except (ssl.SSLError, OSError) as e:
        raise MetricsServerConfigError(
            f"Could not load the metrics TLS certificate/key ({certfile}"
            f"{', ' + keyfile if keyfile else ''}): {e}"
        ) from None
    if client_cafile:
        try:
            context.load_verify_locations(cafile=client_cafile)
        except (ssl.SSLError, OSError) as e:
            raise MetricsServerConfigError(
                f"Could not load METRICS_TLS_CLIENT_CA_FILE ({client_cafile}): {e}"
            ) from None

    options = {"certfile": certfile, "keyfile": keyfile}
    if client_cafile:
        options.update(client_cafile=client_cafile, client_auth_required=True)
    return options


def describe(options):
    """Name the serving mode for log lines: http, https or https+mtls."""
    if not options:
        return "http"
    return "https+mtls" if options.get("client_auth_required") else "https"


def start_metrics_server():
    """Start the metrics endpoint in a background thread.

    Returns prometheus_client's (server, thread) tuple. Raises
    MetricsServerConfigError if the METRICS_* configuration is invalid.
    """
    port = metrics_port()
    options = tls_options()
    server, thread = start_http_server(port, **options)
    logger.info("Serving metrics on port %s (%s)", server.server_port, describe(options))
    return server, thread
