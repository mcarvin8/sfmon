"""
Salesforce Connection Module

This module handles authentication and connection establishment to Salesforce
organizations using Simple Salesforce, with no dependency on the Salesforce CLI.
Two OAuth 2.0 flows are supported:

    - Refresh token flow, from an SFDX auth URL (force://...)
    - JWT bearer flow, from a connected app's consumer key, a username and the
      private key whose certificate is uploaded to the connected app

Functions:
    - get_salesforce_connection_url: Authenticates with an SFDX auth URL
    - get_salesforce_connection_jwt: Authenticates with the JWT bearer flow
"""

import re
import time

import jwt
import requests
from simple_salesforce import Salesforce
from simple_salesforce.api import DEFAULT_API_VERSION

from .logger import logger

# SFDX auth URL format: force://<clientId>:<clientSecret>:<refreshToken>@<instanceUrl>
# clientSecret is empty for public/PKCE connected apps (e.g. force://PlatformCLI::<token>@...)
SFDX_URL_RE = re.compile(r"^force://([^:]+):([^:]*):([^@]+)@(.+)$")

JWT_BEARER_GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"
DEFAULT_JWT_LOGIN_URL = "https://login.salesforce.com"
# Salesforce rejects assertions that expire more than a few minutes out.
JWT_LIFETIME_SECONDS = 180


def _https_url(url):
    if url.startswith("https://"):
        return url
    if url.startswith("http://"):
        url = url[len("http://") :]
    return f"https://{url}"


def get_salesforce_connection_url(url):
    """
    Connect to Salesforce via the OAuth2 refresh token flow using an SFDX auth URL.

    Args:
        url: SFDX authentication URL (must be a valid URL string)

    Returns:
        Salesforce connection object

    Raises:
        ValueError: If URL is None, empty, or not a valid SFDX auth URL
        requests.HTTPError: If the OAuth token request fails
        KeyError: If expected data is missing from the OAuth response
    """
    if not url:
        raise ValueError(
            "SFDX authentication URL is required but was not provided. "
            "Ensure environment variable is set."
        )

    match = SFDX_URL_RE.match(url)
    if not match:
        raise ValueError(
            "Invalid SFDX auth URL format. Expected "
            "force://<clientId>:<clientSecret>:<refreshToken>@<instanceUrl>"
        )

    client_id, client_secret, refresh_token, instance_url = match.groups()

    token_payload = {
        "grant_type": "refresh_token",
        "client_id": client_id,
        "refresh_token": refresh_token,
    }
    if client_secret:
        token_payload["client_secret"] = client_secret

    return _connect(f"{_https_url(instance_url)}/services/oauth2/token", token_payload)


def _jwt_audience(login_url):
    """Return the aud claim Salesforce expects for a JWT sent to login_url.

    Salesforce only accepts login.salesforce.com or test.salesforce.com as the
    audience, even when the token request goes to a My Domain URL, so sandbox
    and scratch org login URLs map to test.salesforce.com and everything else
    to login. Sandbox My Domains look like acme--uat.sandbox.my.salesforce.com
    (or acme--uat.my.salesforce.com before enhanced domains); scratch orgs
    look like name-dev-ed.scratch.my.salesforce.com.
    """
    host = login_url.split("://", 1)[-1].split("/", 1)[0].lower()
    if host == "test.salesforce.com" or ".sandbox." in host or ".scratch." in host or "--" in host:
        return "https://test.salesforce.com"
    return DEFAULT_JWT_LOGIN_URL


def get_salesforce_connection_jwt(client_id, username, private_key, login_url=None, audience=None):
    """
    Connect to Salesforce via the OAuth 2.0 JWT bearer flow.

    Args:
        client_id: Consumer key of the connected app (or External Client App)
            that holds the certificate matching private_key.
        username: Salesforce username to log in as. The user must be
            pre-authorized for the app (admin-approved users, via profile or
            permission set).
        private_key: PEM-encoded RSA private key that signs the assertion.
        login_url: Where the token request goes: https://login.salesforce.com
            (default), https://test.salesforce.com, or the org's My Domain URL.
        audience: The assertion's aud claim. Derived from login_url when
            omitted (test.salesforce.com for sandboxes, login otherwise).

    Returns:
        Salesforce connection object

    Raises:
        ValueError: If a required argument is missing or the key can't sign
        requests.HTTPError: If Salesforce rejects the assertion
        KeyError: If expected data is missing from the OAuth response
    """
    missing = [
        name
        for name, value in (
            ("client_id", client_id),
            ("username", username),
            ("private_key", private_key),
        )
        if not value
    ]
    if missing:
        raise ValueError(f"JWT bearer login is missing: {', '.join(missing)}")

    login_url = _https_url((login_url or DEFAULT_JWT_LOGIN_URL).strip().rstrip("/"))
    claims = {
        "iss": client_id,
        "sub": username,
        "aud": audience or _jwt_audience(login_url),
        "exp": int(time.time()) + JWT_LIFETIME_SECONDS,
    }
    try:
        assertion = jwt.encode(claims, private_key, algorithm="RS256")
    except (ValueError, TypeError, jwt.PyJWTError) as e:
        # Don't chain: the original exception can echo key material.
        raise ValueError(
            f"Could not sign the JWT with the private key (expected a PEM RSA key): {e}"
        ) from None

    return _connect(
        f"{login_url}/services/oauth2/token",
        {"grant_type": JWT_BEARER_GRANT, "assertion": assertion},
    )


def _connect(token_url, token_payload):
    """POST token_payload to token_url and build a connection from the result."""
    try:
        response = requests.post(token_url, data=token_payload, timeout=30)
        response.raise_for_status()
        token_data = response.json()

        access_token = token_data["access_token"]
        actual_instance_url = token_data["instance_url"]
        domain = "test" if "sandbox" in actual_instance_url else "login"
        api_version = _get_latest_api_version(actual_instance_url, access_token)

        return Salesforce(
            instance_url=actual_instance_url,
            session_id=access_token,
            domain=domain,
            version=api_version,
        )

    except requests.HTTPError as e:
        # The caller logs this once with the org's name, so the message has to
        # carry Salesforce's reason ("user is not admin approved ...") rather
        # than requests' bare "400 Client Error: Bad Request for url ...".
        raise requests.HTTPError(
            f"Salesforce refused the login ({response.status_code}): {_oauth_error(response)}",
            response=response,
        ) from e
    except KeyError as e:
        logger.error("Missing expected key in OAuth response: %s", e)
        raise


def _oauth_error(response):
    """Salesforce's reason for refusing a token request, e.g.
    "invalid_app_access: user is not admin approved to access this app"."""
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and body.get("error"):
        description = body.get("error_description")
        return f"{body['error']}: {description}" if description else str(body["error"])
    return (response.text or "").strip()[:300] or "no response body"


def _get_latest_api_version(instance_url, access_token):
    """
    Look up the highest REST API version the org's instance supports.

    Falls back to simple_salesforce's bundled default if the discovery
    call fails, so a transient error here never blocks the connection.
    """
    try:
        response = requests.get(
            f"{_https_url(instance_url)}/services/data/",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
        )
        response.raise_for_status()
        versions = response.json()
        return max(versions, key=lambda v: float(v["version"]))["version"]
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        logger.warning(
            "Could not determine org API version, using simple_salesforce default: %s",
            e,
        )
        return DEFAULT_API_VERSION
