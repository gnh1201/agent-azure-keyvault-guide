#!/usr/bin/env python3
"""Fetch an Azure Key Vault secret at runtime using only the Python standard library.

Required environment variables:
    AZURE_TENANT_ID       - Entra ID tenant (directory) ID
    AZURE_CLIENT_ID       - App registration (client) ID
    AZURE_CLIENT_SECRET   - Client secret VALUE (not the secret ID)
    AZURE_KEYVAULT_NAME   - Key Vault name (e.g. my-vault -> my-vault.vault.azure.net)
    AZURE_SECRET_NAME     - Name of the secret to read

Security notes:
    * This script NEVER prints the secret value. It prints only metadata such as
      whether the secret was fetched and its character length.
    * Secrets stay in memory only. Do not log, echo, or persist them.
    * Use the get_secret_value() function from your own code if you need the value.

Usage:
    export AZURE_TENANT_ID="<TENANT_ID>"
    export AZURE_CLIENT_ID="<CLIENT_ID>"
    export AZURE_CLIENT_SECRET="<CLIENT_SECRET>"
    export AZURE_KEYVAULT_NAME="<VAULT_NAME>"
    export AZURE_SECRET_NAME="<SECRET_NAME>"
    python3 fetch_secret.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

TOKEN_URL_TEMPLATE = "https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
VAULT_SCOPE = "https://vault.azure.net/.default"
KEYVAULT_API_VERSION = "7.4"
HTTP_TIMEOUT_SECONDS = 30

REQUIRED_ENV = (
    "AZURE_TENANT_ID",
    "AZURE_CLIENT_ID",
    "AZURE_CLIENT_SECRET",
    "AZURE_KEYVAULT_NAME",
    "AZURE_SECRET_NAME",
)


class KeyVaultError(RuntimeError):
    """Error raised for token or Key Vault request failures (no secret values included)."""

    def __init__(self, message: str, *, status: Optional[int] = None,
                 error_code: Optional[str] = None) -> None:
        super().__init__(message)
        self.status = status
        self.error_code = error_code


def _read_json_response(resp: Any) -> Dict[str, Any]:
    raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw) if raw else {}


def _parse_error_body(body: bytes) -> Dict[str, Any]:
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except (ValueError, UnicodeDecodeError):
        return {}
    if isinstance(data, dict):
        if isinstance(data.get("error"), dict):
            return data["error"]
        if "error" in data:
            return data
    return {}


def request_access_token(tenant_id: str, client_id: str, client_secret: str) -> str:
    """Obtain an OAuth2 access token for Azure Key Vault via client_credentials."""
    url = TOKEN_URL_TEMPLATE.format(tenant_id=urllib.parse.quote(tenant_id, safe=""))
    payload = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": VAULT_SCOPE,
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            data = _read_json_response(resp)
    except urllib.error.HTTPError as exc:
        err = _parse_error_body(exc.read())
        code = err.get("error") or "token_request_failed"
        desc = err.get("error_description") or ""
        hint = _auth_hint(code, desc)
        raise KeyVaultError(
            f"Token request failed (HTTP {exc.code}, {code}).{hint}",
            status=exc.code,
            error_code=code,
        ) from None
    except urllib.error.URLError as exc:
        raise KeyVaultError(f"Token request failed (network error): {exc.reason}") from None

    token = data.get("access_token")
    if not token:
        raise KeyVaultError("Token response did not include an access_token.")
    return token


def get_secret(access_token: str, vault_name: str, secret_name: str) -> Dict[str, Any]:
    """Read a secret object from Key Vault (returns 'value' plus metadata)."""
    url = (
        f"https://{vault_name}.vault.azure.net/secrets/"
        f"{urllib.parse.quote(secret_name, safe='')}?api-version={KEYVAULT_API_VERSION}"
    )
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            return _read_json_response(resp)
    except urllib.error.HTTPError as exc:
        err = _parse_error_body(exc.read())
        code = err.get("code") or "keyvault_request_failed"
        message = err.get("message") or ""
        hint = _vault_hint(code)
        raise KeyVaultError(
            f"Key Vault request failed (HTTP {exc.code}, {code}).{hint}",
            status=exc.code,
            error_code=code,
        ) from None
    except urllib.error.URLError as exc:
        raise KeyVaultError(f"Key Vault request failed (network error): {exc.reason}") from None


def _auth_hint(code: str, description: str) -> str:
    """Return a short troubleshooting hint without echoing sensitive data."""
    text = f"{code} {description}".upper()
    if "AADSTS7000215" in text:
        return (" Hint: use the client secret VALUE (not the secret ID), check for "
                "typos/trailing whitespace, and confirm it has not expired.")
    if "AADSTS7000222" in text:
        return " Hint: the client secret has expired; rotate it in the app registration."
    if "AADSTS700016" in text:
        return " Hint: verify AZURE_CLIENT_ID and AZURE_TENANT_ID."
    if "AADSTS90002" in text or "AADSTS900023" in text:
        return " Hint: verify AZURE_TENANT_ID."
    return ""


def _vault_hint(code: str) -> str:
    if code == "ForbiddenByRbac":
        return (" Hint: assign the 'Key Vault Secrets User' role at the vault scope and "
                "wait 30s-1min for propagation; also confirm the vault uses Azure RBAC "
                "permission model.")
    if code == "ForbiddenByPolicy":
        return " Hint: check Key Vault firewall / private endpoint network rules."
    if code == "SecretNotFound":
        return " Hint: verify AZURE_KEYVAULT_NAME and AZURE_SECRET_NAME."
    return ""


def get_secret_value(tenant_id: str, client_id: str, client_secret: str,
                     vault_name: str, secret_name: str) -> str:
    """Convenience helper: return only the secret value (keep it in memory)."""
    token = request_access_token(tenant_id, client_id, client_secret)
    data = get_secret(token, vault_name, secret_name)
    value = data.get("value")
    if not isinstance(value, str) or value == "":
        raise KeyVaultError("Secret was fetched but its value is empty.")
    return value


def load_env() -> Dict[str, str]:
    missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
    if missing:
        raise KeyVaultError(
            "Missing required environment variable(s): " + ", ".join(missing)
        )
    return {name: os.environ[name] for name in REQUIRED_ENV}


def main() -> int:
    try:
        env = load_env()
        token = request_access_token(
            env["AZURE_TENANT_ID"], env["AZURE_CLIENT_ID"], env["AZURE_CLIENT_SECRET"]
        )
        data = get_secret(token, env["AZURE_KEYVAULT_NAME"], env["AZURE_SECRET_NAME"])
    except KeyVaultError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1

    value = data.get("value")
    attributes = data.get("attributes") if isinstance(data.get("attributes"), dict) else {}
    print("[ok] Secret fetched successfully (value intentionally not printed).")
    print(f"     vault         : {env['AZURE_KEYVAULT_NAME']}")
    print(f"     secret name   : {env['AZURE_SECRET_NAME']}")
    print(f"     value present : {bool(value)}")
    print(f"     value length  : {len(value) if isinstance(value, str) else 0} chars")
    print(f"     enabled       : {attributes.get('enabled')}")
    print(f"     version       : {str(data.get('id', '')).rsplit('/', 1)[-1] or '(unknown)'}")
    print(f"     updated (unix): {attributes.get('updated')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
