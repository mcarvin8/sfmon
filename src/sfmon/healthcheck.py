"""
Container health check for the metrics endpoint: python3 -m sfmon.healthcheck

Exits 0 when the endpoint on 127.0.0.1:METRICS_PORT answers, 1 otherwise.
Follows the same METRICS_TLS_* variables as the server:

    - Plain HTTP: GET /metrics.
    - HTTPS: GET /metrics without verifying the certificate. The check only
      asks "is it up"; the cert usually isn't issued for 127.0.0.1.
    - mTLS: the health check has no client certificate, so it only checks
      that the port accepts TCP connections.

Kept free of sfmon's heavier imports (pandas, Salesforce clients) so it runs fast every
interval.
"""

import os
import socket
import ssl
import sys
import urllib.request

TIMEOUT_SECONDS = 2


def check():
    """Return True if the metrics endpoint is reachable."""
    port = int(os.getenv("METRICS_PORT", "").strip() or 9001)
    tls = bool(os.getenv("METRICS_TLS_CERT_FILE", "").strip())
    mtls = tls and bool(os.getenv("METRICS_TLS_CLIENT_CA_FILE", "").strip())
    try:
        if mtls:
            with socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT_SECONDS):
                return True
        if tls:
            context = ssl.create_default_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
            url = f"https://127.0.0.1:{port}/metrics"
        else:
            context = None
            url = f"http://127.0.0.1:{port}/metrics"
        with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS, context=context) as response:
            return response.status == 200
    except OSError:
        return False


def main():
    sys.exit(0 if check() else 1)


if __name__ == "__main__":
    main()
