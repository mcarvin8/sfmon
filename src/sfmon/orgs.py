"""Org registry: resolves which Salesforce orgs to monitor and connects to each.

Each org logs in with the JWT bearer flow (recommended) or an auth URL:

- JWT: when SALESFORCE_JWT_CLIENT_ID[_<NAME>] is set, the org logs in with an
  External Client App's consumer key, a username and a private key. It wins
  over an auth URL set for the same org. See docs/ENVIRONMENT.md.
- Auth URL: otherwise SALESFORCE_AUTH_URL[_<NAME>] holds an SFDX auth URL.

Fleet mode (config.json has a non-empty "orgs" list): each name suffixes those
variables (SALESFORCE_JWT_CLIENT_ID_PROD, SALESFORCE_AUTH_URL_PROD), keeping
credentials out of the mounted config file.

Single-org mode (no "orgs" configured): one org, named by ORG_NAME (or
"default" if unset), using the unsuffixed variables.

Secrets backend (optional): set SECRETS_BACKEND=aws to fetch the auth URL
from AWS Secrets Manager instead of the environment, using the same
SALESFORCE_AUTH_URL[_<NAME>] name (optionally prefixed via AWS_SECRETS_PREFIX)
as the secret name. See docs/ENVIRONMENT.md.
"""

import os
import re
import threading
import time

from . import self_metrics
from .connection_sf import get_salesforce_connection_jwt, get_salesforce_connection_url
from .logger import logger

SUPPORTED_SECRETS_BACKENDS = {"aws"}

# Live connection registry: org_name -> Salesforce connection. Lives here
# rather than in salesforce_monitoring.py because that module runs as
# __main__ under `python -m`, so importing it from elsewhere would load a
# second copy with an empty registry.
_connections = {}
_connections_lock = threading.Lock()
# Serializes logins in reconnect() without holding _connections_lock during
# the network call, so other orgs' jobs can still look up their connection.
_reconnect_lock = threading.Lock()


def _sanitize_env_suffix(org_name):
    return re.sub(r"[^A-Z0-9_]", "_", org_name.upper())


def get_org_names():
    """Return the list of org names to monitor.

    Reads "orgs" from config.json (fleet mode). Falls back to a single
    legacy org named by ORG_NAME (or "default") when "orgs" is absent/empty.
    """
    from .config import load_config

    orgs = load_config().get("orgs") or []
    if orgs:
        return list(orgs)
    return [os.getenv("ORG_NAME", "default")]


def is_fleet_mode():
    from .config import load_config

    return bool(load_config().get("orgs"))


def org_env_var(base, org_name):
    """Return the environment variable name for setting base on org_name.

    Fleet mode suffixes the org name (SALESFORCE_AUTH_URL_PROD); single-org
    mode uses base as is (SALESFORCE_AUTH_URL).
    """
    if is_fleet_mode():
        return f"{base}_{_sanitize_env_suffix(org_name)}"
    return base


def auth_url_env_var(org_name):
    """Return the environment variable name holding org_name's SFDX auth URL."""
    return org_env_var("SALESFORCE_AUTH_URL", org_name)


def uses_jwt(org_name):
    """True if org_name is configured for the JWT bearer flow."""
    return bool(os.getenv(org_env_var("SALESFORCE_JWT_CLIENT_ID", org_name), "").strip())


def credential_source(org_name):
    """Name the variable that identifies how org_name logs in, for log lines."""
    if uses_jwt(org_name):
        return f"JWT bearer flow ({org_env_var('SALESFORCE_JWT_CLIENT_ID', org_name)})"
    return auth_url_env_var(org_name)


def resolve_auth_url(org_name):
    """Resolve org_name's SFDX auth URL from the configured source.

    Defaults to the plain environment variable (SALESFORCE_AUTH_URL or
    SALESFORCE_AUTH_URL_<NAME>). If SECRETS_BACKEND is set, fetches from that
    backend instead, using the same name (optionally prefixed via
    AWS_SECRETS_PREFIX for the "aws" backend) as the secret identifier.
    """
    return _resolve_secret(auth_url_env_var(org_name))


def resolve_jwt_key(org_name):
    """Resolve org_name's PEM private key for the JWT bearer flow.

    SALESFORCE_JWT_KEY_FILE[_<NAME>] (a path) wins when set. Otherwise the key
    comes from SALESFORCE_JWT_KEY[_<NAME>], read from SECRETS_BACKEND when one
    is configured, like an auth URL. Literal "\\n" sequences become newlines
    so a PEM fits in a one-line environment variable.
    """
    key_file = os.getenv(org_env_var("SALESFORCE_JWT_KEY_FILE", org_name), "").strip()
    if key_file:
        try:
            with open(key_file, encoding="utf-8") as f:
                return f.read()
        except OSError as e:
            raise ValueError(f"Could not read JWT private key file '{key_file}': {e}") from e

    key = _resolve_secret(org_env_var("SALESFORCE_JWT_KEY", org_name))
    if key and "\\n" in key and "\n" not in key.strip():
        key = key.replace("\\n", "\n")
    return key


def connect_org(org_name):
    """Log in to org_name with whichever flow it's configured for."""
    if not uses_jwt(org_name):
        return get_salesforce_connection_url(url=resolve_auth_url(org_name))

    def env(base):
        return os.getenv(org_env_var(base, org_name), "").strip() or None

    username = env("SALESFORCE_JWT_USERNAME")
    if not username:
        raise ValueError(
            f"{org_env_var('SALESFORCE_JWT_USERNAME', org_name)} is required for the "
            "JWT bearer flow"
        )
    private_key = resolve_jwt_key(org_name)
    if not private_key:
        raise ValueError(
            f"Set {org_env_var('SALESFORCE_JWT_KEY', org_name)} or "
            f"{org_env_var('SALESFORCE_JWT_KEY_FILE', org_name)} for the JWT bearer flow"
        )
    return get_salesforce_connection_jwt(
        client_id=env("SALESFORCE_JWT_CLIENT_ID"),
        username=username,
        private_key=private_key,
        login_url=env("SALESFORCE_JWT_LOGIN_URL"),
        audience=env("SALESFORCE_JWT_AUDIENCE"),
    )


def _resolve_secret(env_var):
    """Read env_var from the environment, or from SECRETS_BACKEND if set."""
    backend = os.getenv("SECRETS_BACKEND", "").strip().lower()
    if not backend:
        return os.getenv(env_var)

    if backend not in SUPPORTED_SECRETS_BACKENDS:
        raise ValueError(
            f"Unsupported SECRETS_BACKEND '{backend}'. Supported: "
            f"{', '.join(sorted(SUPPORTED_SECRETS_BACKENDS))}"
        )

    try:
        from .secrets_manager import get_secret_aws
    except ImportError as e:
        raise RuntimeError(
            'SECRETS_BACKEND=aws requires the boto3 package. Install with: pip install "sfmon[aws]"'
        ) from e

    secret_name = os.getenv("AWS_SECRETS_PREFIX", "") + env_var
    return get_secret_aws(secret_name)


def build_connections():
    """Authenticate to every configured org.

    Returns a dict of org_name -> Salesforce connection. An org whose
    credentials are missing or invalid is logged and skipped rather than
    aborting the whole fleet. The result also becomes the live connection
    registry read by get_connection() and refreshed by reconnect().
    """
    connections = {}
    for org_name in get_org_names():
        source = credential_source(org_name)
        try:
            connections[org_name] = connect_org(org_name)
            logger.info("Connected to org '%s' (%s)", org_name, source)
            _record_instance(org_name, connections[org_name])
        except Exception as e:
            logger.error(
                "Failed to connect to org '%s' via %s: %s. Skipping this org for now.",
                org_name,
                source,
                e,
            )
        _set_connected(org_name, org_name in connections)
        _record_login(org_name, org_name in connections)
    with _connections_lock:
        _connections.clear()
        _connections.update(connections)
    return connections


def _set_connected(org_name, connected):
    self_metrics.org_connected_gauge.labels(org=org_name).set(1 if connected else 0)


def _record_instance(org_name, connection):
    """Publish the instance URL of org_name's connection in sfmon_org_info.

    Dashboards join on it to build record links that open in the right org.
    A connection without a host string (as in tests) leaves the gauge alone.
    """
    host = getattr(connection, "sf_instance", None)
    if not isinstance(host, str) or not host:
        return
    self_metrics.org_info_gauge.replace_org(
        [({"instance_url": f"https://{host}"}, 1)], org=org_name
    )


def _record_login(org_name, ok, reauth=False):
    """Count one login attempt for org_name in the sfmon_org_* gauges."""
    if ok:
        self_metrics.org_last_login_gauge.labels(org=org_name).set(time.time())
        if reauth:
            self_metrics.org_reauthentications_gauge.labels(org=org_name).inc()
    else:
        self_metrics.org_login_failures_gauge.labels(org=org_name).inc()


def missing_orgs():
    """Configured orgs that have no connection, because their login failed."""
    with _connections_lock:
        return [o for o in get_org_names() if o not in _connections]


def connect_missing():
    """Try again to log in to every configured org that has no connection.

    Returns a dict of org_name -> connection for the orgs that connected
    this time; those are also added to the registry. An org that still
    fails is logged and left for the next try.
    """
    connected = {}
    for org_name in missing_orgs():
        source = credential_source(org_name)
        try:
            connection = connect_org(org_name)
        except Exception as e:
            logger.error("Still can't connect to org '%s' via %s: %s", org_name, source, e)
            _set_connected(org_name, False)
            _record_login(org_name, False)
            continue
        with _connections_lock:
            _connections[org_name] = connection
        _set_connected(org_name, True)
        _record_login(org_name, True)
        _record_instance(org_name, connection)
        logger.info("Connected to org '%s' (%s) after an earlier failed login", org_name, source)
        connected[org_name] = connection
    return connected


def get_connection(org_name):
    """Return org_name's current Salesforce connection, or None if not connected.

    Scheduled jobs call this on every run instead of holding on to the
    connection they were scheduled with, so a reconnect() is picked up by
    every later run.
    """
    with _connections_lock:
        return _connections.get(org_name)


def reconnect(org_name, stale=None):
    """Re-authenticate org_name and store the new connection in the registry.

    If stale is given and the registry already holds a different connection
    (another job refreshed this org first), that connection is returned
    without logging in again — so jobs that hit the same expired session at
    the same time trigger one token refresh, not one each.

    Raises whatever connect_org raises if login fails.
    """
    with _reconnect_lock:
        current = get_connection(org_name)
        if stale is not None and current is not None and current is not stale:
            return current
        try:
            connection = connect_org(org_name)
        except Exception:
            _record_login(org_name, False)
            raise
        with _connections_lock:
            _connections[org_name] = connection
        _record_login(org_name, True, reauth=True)
        _record_instance(org_name, connection)
        logger.info("Re-authenticated to org '%s'.", org_name)
        return connection
