---
name: azure-keyvault-secret-access
description: Read secrets from Azure Key Vault at runtime with OAuth2 client credentials (REST API, no SDK) or Azure CLI, without pasting secret values into chat, logs, or files. Use when an AI agent (Pickle, Grokbot, Claude Duet, Muse, Claude Code, Codex, etc.) needs an API key or token stored in Azure Key Vault, or when debugging Key Vault auth/RBAC errors (ForbiddenByRbac, AADSTS7000215).
---

# Azure Key Vault Secret Access — Runbook for AI Agents

A concise procedure for reading secrets from Azure Key Vault **only at runtime** with a Microsoft Entra ID service principal. For the full background, see [`README.md`](README.md); for runnable examples, see [`examples/`](examples/).

## 1. When to use this

- The user keeps an API key, token, or password in Azure Key Vault and the agent must call an external service with it.
- The agent must authenticate safely without pasting secret values into the chat window, prompts, or commits.
- The agent must fetch a secret using only the standard library, in a sandbox where the `az` CLI is unavailable.

## 2. Never do this (security rules)

1. **Never print, log, or store the raw secret.** Do not leave the value in `print`, `echo`, `console.log`, debug logs, error messages, temporary files, or conversation history. Verification output is limited to presence, string length, and version.
2. **Never ask the user for the secret value or accept it through chat.** All you need are the settings `<TENANT_ID>`, `<CLIENT_ID>`, `<CLIENT_SECRET>`, `<VAULT_NAME>`, and `<SECRET_NAME>`. Take `<CLIENT_SECRET>` only through an environment variable or a secret-injection mechanism.
3. **Use placeholders only** in documents, code, and responses. Never hardcode real tenant, client, vault, or secret identifiers in examples or commits.
4. **Never request or grant excessive permissions.** The `Key Vault Secrets User` role on the target Key Vault is all that is needed. Do not ask for `Key Vault Administrator`, `Owner`, or `Contributor`.
5. **A token is a credential too.** Never expose `access_token` in logs, files, or responses.
6. **Never pass secrets as command-line arguments** (they may end up in the process list or shell history). Use environment variables or standard input.

## 3. Environment variable contract

| Variable | Meaning | Example (placeholder) |
| --- | --- | --- |
| `AZURE_TENANT_ID` | Entra ID directory (tenant) ID | `<TENANT_ID>` |
| `AZURE_CLIENT_ID` | App registration (client) ID | `<CLIENT_ID>` |
| `AZURE_CLIENT_SECRET` | Client secret **Value** — not the secret ID | `<CLIENT_SECRET>` |
| `AZURE_KEYVAULT_NAME` | Key Vault name (`<VAULT_NAME>.vault.azure.net`) | `<VAULT_NAME>` |
| `AZURE_SECRET_NAME` | Name of the secret to read (letters, digits, hyphens) | `<SECRET_NAME>` |

If a variable is missing, do not guess: tell the user or operator only which variables are missing.

## 4. Procedure

1. **Check prerequisites**
   - Verify that all five environment variables above are set. If any is missing, stop and report the list of missing names.
   - Choose Method A (REST) or Method B (`az`) using the table in section 5. The default is **Method A**.
2. **Obtain an access token (Method A)**
   - `POST https://login.microsoftonline.com/<TENANT_ID>/oauth2/v2.0/token`
   - `Content-Type: application/x-www-form-urlencoded`
   - Body: `grant_type=client_credentials&client_id=<CLIENT_ID>&client_secret=<CLIENT_SECRET>&scope=https://vault.azure.net/.default`
   - Keep `access_token` from the JSON response in memory only. It is valid for about 1 hour (`expires_in` ≈ 3599 seconds).
3. **Read the secret (Method A)**
   - `GET https://<VAULT_NAME>.vault.azure.net/secrets/<SECRET_NAME>?api-version=7.4`
   - Header: `Authorization: Bearer <access_token>`
   - Read `value` from the JSON response into memory. Log only `bool(value)`, `len(value)`, `attributes.enabled`, and the version (the last segment of `id`).
4. **Validate the result**
   - Treat an empty value as an error.
   - Report only non-secret information to the user, such as "fetched successfully, N characters long".
5. **Clean up**
   - Release shell variables and temporary objects immediately (`unset`, drop the reference) and leave no value in files or the conversation.
   - Runnable examples: `python3 examples/fetch_secret.py`, `bash examples/fetch_secret_cli.sh`

## 5. Choosing a method (REST vs Azure CLI)

| Environment | Recommended method |
| --- | --- |
| No `az` CLI, or running lightly in a sandbox, serverless function, or container | **Method A — call the REST API directly** (Python `urllib` or `curl` only) |
| `az` CLI installed and service-principal sign-in possible | **Method B — Azure CLI** (`az login --service-principal`, `az keyvault secret show`) |
| Need only a token and want to send the HTTP request yourself | `az account get-access-token --resource https://vault.azure.net --query accessToken -o tsv` |

### Method A minimal code (Python standard library)

```python
import json, os, urllib.parse, urllib.request

tenant = os.environ["AZURE_TENANT_ID"]
client_id = os.environ["AZURE_CLIENT_ID"]
client_secret = os.environ["AZURE_CLIENT_SECRET"]
vault = os.environ["AZURE_KEYVAULT_NAME"]
name = os.environ["AZURE_SECRET_NAME"]

body = urllib.parse.urlencode({
    "grant_type": "client_credentials",
    "client_id": client_id,
    "client_secret": client_secret,
    "scope": "https://vault.azure.net/.default",
}).encode()
req = urllib.request.Request(
    f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
    data=body,
    headers={"Content-Type": "application/x-www-form-urlencoded"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=30) as r:
    token = json.load(r)["access_token"]

req = urllib.request.Request(
    f"https://{vault}.vault.azure.net/secrets/{urllib.parse.quote(name, safe='')}?api-version=7.4",
    headers={"Authorization": f"Bearer {token}"},
)
with urllib.request.urlopen(req, timeout=30) as r:
    secret = json.load(r)["value"]   # in memory only; never print it
```

### Method B minimal commands

```bash
az login --service-principal --username "$AZURE_CLIENT_ID" \
  --password "$AZURE_CLIENT_SECRET" --tenant "$AZURE_TENANT_ID" \
  --allow-no-subscriptions --output none

# Check the length instead of the raw value
SECRET_VALUE="$(az keyvault secret show --vault-name "$AZURE_KEYVAULT_NAME" \
  --name "$AZURE_SECRET_NAME" --query value -o tsv)"
printf 'length: %d\n' "${#SECRET_VALUE}"
unset SECRET_VALUE
```

## 6. Handling by error code

| Error | Cause | Action |
| --- | --- | --- |
| `403 ForbiddenByRbac` (no `secrets/getSecret/action` permission) | `Key Vault Secrets User` not assigned, RBAC propagation delay (30 seconds to 1 minute), or the vault uses the access policy model | Verify the role assignment at the vault scope → retry after 30 seconds to 1 minute (up to several minutes) → confirm the permission model is Azure RBAC. If it is the access policy model, ask an operator to convert it or grant a secret Get policy |
| `403 ForbiddenByPolicy` | The Key Vault firewall/private endpoint blocks the request IP | Add the executing environment's outbound IP to the allow list, or run from an allowed network |
| `AADSTS7000215` — Invalid client secret provided | The secret ID was used instead of the **Value**, or a typo, whitespace, newline, or an expired secret | In the app registration → Certificates & secrets, create a new secret and copy its **Value** |
| `AADSTS7000222` — client secret expired | The client secret has expired | Issue a new secret and update the environment variable |
| `AADSTS700016` — Application not found in directory | Wrong `CLIENT_ID`, or an app from another tenant | Re-check `CLIENT_ID` and `TENANT_ID` |
| `AADSTS90002` — Tenant not found | Wrong `TENANT_ID` | Re-check the directory (tenant) ID |
| `401 Unauthorized` / `Signature validation failed` | Expired token, or an audience mismatch caused by a wrong `scope` | Confirm `scope=https://vault.azure.net/.default`, reissue the token, and check the `Authorization: Bearer` header format |
| `404 SecretNotFound` | Typo in the secret name, a deleted secret, or the wrong vault | Check `AZURE_KEYVAULT_NAME` and `AZURE_SECRET_NAME` |
| `SecretDisabled` / `403` (`enabled=false`) | The secret version is disabled | Ask an operator to enable the version or add a new version |
| HTTP 200 with an empty value | An empty value was stored, or a different key was read | Check the actual value and version in Key Vault |

## 7. Checklist before finishing

- [ ] The raw secret never appeared in tool output, logs, files, or the final response
- [ ] `<CLIENT_SECRET>` and `access_token` were not exposed
- [ ] No real tenant ID, client ID, vault name, or secret name was hardcoded in documents
- [ ] Only the requested secret was read, and no extra permissions were requested
- [ ] The result was reported only with non-secret information (success/length/version)
