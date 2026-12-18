# Azure Key Vault Integration Guide for AI Agents

[![Discord chat](https://img.shields.io/discord/359930650330923008?logo=discord&utm_source=welsonjs)](https://discord.gg/xgW8JZ5Wxj?utm_source=welsonjs)

**English** | [한국어](README.ko.md)

> **Azure Key Vault integration guide for AI agents** (Pickle, Grokbot, Claude Duet, Muse, Claude Code, Codex, and others)

A public guide to reading secrets from **Azure Key Vault at runtime**, so that API keys and tokens never have to be pasted into a chat window.

Every example in this document uses placeholders only (`<TENANT_ID>`, `<CLIENT_ID>`, `<CLIENT_SECRET>`, `<VAULT_NAME>`, `<SECRET_NAME>`). Inject the real values through environment variables or a secret store.

> 🤖 **Runbook for AI agents**: [`SKILL.md`](SKILL.md) is an English-only guide with YAML frontmatter and a checklist, written so that an agent can read it and follow the procedure directly.

---

## 1. Overview and compatible environments

### Why Key Vault?

| Pasting keys into the chat window | Reading them from Key Vault at runtime |
| --- | --- |
| Keys end up in conversation logs, memory, and exports | Secret values never appear in the conversation |
| Keys must be handed over again whenever the agent changes | Each agent only needs the identifiers |
| Rotating a key means editing every place it is used | Rotate once in Key Vault and you are done |
| Hard to tell who read a secret and when | Access is traceable through the audit log (Activity Log) |
| Keys scatter across code, prompts, and files | Access is governed by RBAC |

The key idea: give the agent **only the settings that say where the secret comes from** (tenant ID, client ID, vault name, secret name) — not the secret itself. The actual value is fetched into memory during execution and used only there.

### Compatible environments

As long as you have an Azure subscription, the methods in this guide work unchanged in a wide range of AI agent, assistant, and automation environments:

- **Pickle** — a personal-assistant AI agent
- **Grokbot** — a chat/automation bot
- **Claude Duet** — a collaborative AI agent
- **Muse** — a workflow-assistant agent
- **Claude Code** — a terminal-based coding agent
- **Codex** — a coding agent for software development tasks
- Any other **agent, CI/CD pipeline, serverless function, or internal bot** that can execute shell commands and scripts

It is especially useful for **sandboxed agents that cannot install the `az` CLI or the Azure SDK**: **Method A (calling the REST API directly)** works with the Python standard library alone, so it is the recommended default.

### End-to-end flow

```
[Agent]
   │  1) Read TENANT_ID / CLIENT_ID / CLIENT_SECRET / VAULT_NAME / SECRET_NAME from environment variables
   ▼
[Microsoft Entra ID]  ── OAuth2 client_credentials ──▶  access_token (valid for about 1 hour)
   │
   ▼
[Azure Key Vault]  ── GET /secrets/<SECRET_NAME>?api-version=7.4 ──▶  secret value (used in memory only)
```

---

## 2. Prerequisite 1 — Register a Microsoft Entra ID app (Service Principal)

Create a dedicated **Service Principal** (app registration) for the agent. Do not reuse a person's account or an existing administrator app; keep one app per purpose.

### Create it in the Azure portal

1. Azure portal → **Microsoft Entra ID** → **App registrations** → **New registration**
2. Name: for example `agent-keyvault-reader`
3. Supported account types: **Accounts in this organizational directory only** (single tenant is recommended)
4. Redirect URI: leave empty (daemon/service-to-service authentication needs no redirect)
5. Click **Register**
6. On the overview page, note the values:
   - **Application (client) ID** → `<CLIENT_ID>`
   - **Directory (tenant) ID** → `<TENANT_ID>`
7. **Certificates & secrets** → **New client secret** → set a description and an expiry → **Add**
   - Copy the **Value** shown right after creation → `<CLIENT_SECRET>`
   - ⚠️ Once you close that screen the value cannot be seen again. You must use the **Value**, not the Secret ID.
   - Record the expiry date so you can rotate it before it lapses.

### Create it with the Azure CLI (optional)

```bash
az ad sp create-for-rbac \
  --name "agent-keyvault-reader" \
  --skip-assignment
```

Example output (all values are examples):

```json
{
  "appId": "<CLIENT_ID>",
  "displayName": "agent-keyvault-reader",
  "password": "<CLIENT_SECRET>",
  "tenant": "<TENANT_ID>"
}
```

> Because this uses `--skip-assignment`, grant **least privilege on only the required Key Vault** in step 3 below. Do not grant subscription-wide Contributor.

---

## 3. Prerequisite 2 — Grant least privilege on the Key Vault (RBAC)

Allow the agent app to **read** secrets and nothing more.

### Required role: `Key Vault Secrets User`

- `Key Vault Secrets User` is the minimal built-in role needed to read secret contents (`getSecret/action`).
- Do not grant excessive roles such as `Key Vault Administrator`, `Owner`, or `Contributor`. Creating, deleting, and changing permissions on secrets is the job of a human or operations account.

### Assign it in the Azure portal

1. Open the target **Key Vault** resource
2. Left menu **Access control (IAM)** → **Add role assignment**
3. Role: select **Key Vault Secrets User** → Next
4. Members: **User, group, or service principal** → select the app created above (`agent-keyvault-reader`) → Review + assign
5. **Scope it to that single Key Vault resource.**

### Assign it with the Azure CLI (optional)

```bash
az role assignment create \
  --assignee "<CLIENT_ID>" \
  --role "Key Vault Secrets User" \
  --scope "/subscriptions/<SUBSCRIPTION_ID>/resourceGroups/<RESOURCE_GROUP>/providers/Microsoft.KeyVault/vaults/<VAULT_NAME>"
```

### What to check — permission model

- Confirm that the vault's **permission model** is **Azure RBAC (recommended)**.
- If the vault uses the **Vault access policy** model, the `Key Vault Secrets User` role above does not apply. In that case choose one of:
  - Convert the vault to the **Azure RBAC** permission model (recommended), or
  - Grant the app a **Get / List** access policy for secrets only
- **RBAC propagation delay**: a role assignment may not take effect immediately. It usually takes **30 seconds to 1 minute**, and occasionally several minutes.

### Prepare the secret

Either the secret already exists in Key Vault, or an operator adds a new version through the **Secrets** menu.

- Secret names may contain only letters, digits, and hyphens (`-`) (for example `<SECRET_NAME>`)
- Do not put leading or trailing spaces or newlines in the value.

---

## 4. Method A — Call the REST API directly (recommended for agent sandboxes)

This approach works in lightweight agent environments with no `az` CLI and no Azure SDK: **Python's standard library (`urllib`) or `curl` is all you need**.

### 4.1 Step 1: Get an access token (OAuth2 `client_credentials`)

```http
POST https://login.microsoftonline.com/<TENANT_ID>/oauth2/v2.0/token
Content-Type: application/x-www-form-urlencoded

grant_type=client_credentials
&client_id=<CLIENT_ID>
&client_secret=<CLIENT_SECRET>
&scope=https://vault.azure.net/.default
```

- `scope` must be `https://vault.azure.net/.default` (not `https://vault.azure.net`).
- Use `access_token` from the response as `Authorization: Bearer <access_token>` on subsequent requests.
- The token is valid for about 1 hour (`expires_in`, usually 3599 seconds). Do not request a new one every time: cache it and refresh before it expires.

#### curl example

```bash
# Assumes the environment variables are already set in the shell
ACCESS_TOKEN=$(curl -sS -X POST \
  "https://login.microsoftonline.com/${AZURE_TENANT_ID}/oauth2/v2.0/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  --data-urlencode "grant_type=client_credentials" \
  --data-urlencode "client_id=${AZURE_CLIENT_ID}" \
  --data-urlencode "client_secret=${AZURE_CLIENT_SECRET}" \
  --data-urlencode "scope=https://vault.azure.net/.default" \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])")
```

> Security note: a `client_secret` passed with `--data-urlencode` can briefly appear in the process list. On shared machines, use the Python script (`examples/fetch_secret.py`) or standard input instead of a shell command.

### 4.2 Step 2: Read the secret through the Key Vault Secrets REST API

```http
GET https://<VAULT_NAME>.vault.azure.net/secrets/<SECRET_NAME>?api-version=7.4
Authorization: Bearer <ACCESS_TOKEN>
```

#### curl example (safe check that prints no value)

```bash
curl -sS \
  "https://${AZURE_KEYVAULT_NAME}.vault.azure.net/secrets/${AZURE_SECRET_NAME}?api-version=7.4" \
  -H "Authorization: Bearer ${ACCESS_TOKEN}" \
  | python3 -c "import sys, json; d=json.load(sys.stdin); v=d.get('value',''); print('ok:', bool(v), 'length:', len(v))"
```

Response shape:

```json
{
  "value": "<SECRET_VALUE>",
  "id": "https://<VAULT_NAME>.vault.azure.net/secrets/<SECRET_NAME>",
  "attributes": {
    "enabled": true,
    "created": 1700000000,
    "updated": 1700000000
  }
}
```

- **Never print** the raw `value` to the screen, logs, or files; use it in memory only.
- On failure the response looks like `{"error": {"code": "...", "message": "..."}}`. (See section 7, Troubleshooting.)

### 4.3 Python standard library (`urllib`) example

This needs no external packages. Below are the core parts; the complete, runnable file is [`examples/fetch_secret.py`](examples/fetch_secret.py).

```python
import json
import os
import urllib.parse
import urllib.request


def get_access_token(tenant_id, client_id, client_secret):
    url = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "https://vault.azure.net/.default",
    }).encode()
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)["access_token"]


def get_secret(vault_name, secret_name, access_token):
    url = (f"https://{vault_name}.vault.azure.net/secrets/"
           f"{urllib.parse.quote(secret_name, safe='')}?api-version=7.4")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)["value"]
```

---

## 5. Method B — The Azure CLI (`az`) alternative

If the agent's environment **has the Azure CLI (`az`) installed and can sign in**, integration is simpler.

### 5.1 Sign in with the service principal

```bash
az login --service-principal \
  --username "<CLIENT_ID>" \
  --password "<CLIENT_SECRET>" \
  --tenant "<TENANT_ID>"
```

> Putting `--password` directly on the command line can leave it in shell history and the process list. Prefer reading it from an environment variable or injecting it through a secret tool, or omit `--password` and type it at the prompt when the CLI supports that. Avoid patterns that expose the value in a plain command line.

### 5.2 Read the secret

```bash
# Check metadata only, instead of the raw value (safe)
az keyvault secret show \
  --vault-name "<VAULT_NAME>" \
  --name "<SECRET_NAME>" \
  --query 'attributes.enabled'

# Check only the length of the value (avoids printing it)
az keyvault secret show \
  --vault-name "<VAULT_NAME>" \
  --name "<SECRET_NAME>" \
  --query 'value' -o tsv | wc -c

# Take it into a variable in a script and use it in memory only (never print it)
SECRET_VALUE="$(az keyvault secret show \
  --vault-name "<VAULT_NAME>" \
  --name "<SECRET_NAME>" \
  --query value -o tsv)"
```

### 5.3 Get only a token with `az account get-access-token` and call REST

You can also take a token from the CLI and use it for the REST calls in Method A.

```bash
ACCESS_TOKEN="$(az account get-access-token \
  --resource https://vault.azure.net \
  --query accessToken -o tsv)"

curl -sS \
  "https://${AZURE_KEYVAULT_NAME}.vault.azure.net/secrets/${AZURE_SECRET_NAME}?api-version=7.4" \
  -H "Authorization: Bearer ${ACCESS_TOKEN}" \
  | python3 -c "import sys, json; v=json.load(sys.stdin).get('value',''); print('length:', len(v))"
```

- `az keyvault secret show` is a convenience command that obtains the token and makes the REST call for you.
- `az account get-access-token --resource https://vault.azure.net` only takes the token out, which is useful when you must send the HTTP request yourself.

### 5.4 How to choose between Method A and Method B

| Aspect | Method A — call the REST API directly | Method B — Azure CLI (`az`) |
| --- | --- | --- |
| What you need | Python 3 (standard library) or `curl` | Azure CLI installed plus a shell that can sign in |
| Dependencies | None (dependency-free) | The `az` binary, CLI cache/config directory |
| Speed / startup cost | Light (two requests) | Heavier, because the `az` process must start |
| Token handling | You cache and refresh it (about 1 hour) | The CLI manages the cache |
| Sandbox/container suitability | ★★★ High | ★ Moderate (CLI must be installed) |
| Debugging convenience | You see requests and responses directly | One command line |
| Recommended for | Agent runtimes, serverless, constrained sandboxes | Developer machines, operational check scripts |

**Default recommendation: Method A.** Use Method B when `az` is already available or when you just need a quick check.

---

## 6. Security practices

1. **Never print, log, or store the raw secret**
   - Do not put the value into `print(secret)`, `echo $SECRET`, `console.log`, debug logs, or error messages.
   - Log only masked information such as length, presence (`ok: true`, `length: 42`), or the leading part of a hash.
   - Do not leave secrets in temporary files, shell history, or conversation history.
2. **Never paste secret values into the chat window, prompts, or commits**
   - Tell the agent only identifiers such as `<TENANT_ID>` and `<CLIENT_ID>`, and which secret to read.
   - Pass `<CLIENT_SECRET>` at runtime through an environment variable or a secret-injection tool.
3. **Least privilege**
   - Create a dedicated Service Principal per app and grant only `Key Vault Secrets User` on one target Key Vault.
   - Do not grant subscription `Contributor`/`Owner` or `Key Vault Administrator`.
4. **Credential management**
   - Give client secrets a short expiry and a rotation schedule; if a leak is suspected, create a new version immediately and delete the old one.
   - Where possible, use passwordless Managed Identity in environments that support it (Azure VMs, Functions, Container Apps, and so on).
5. **Secret rotation and versioning**
   - Adding a new version in Key Vault keeps the same name, so the agent reads the latest version without any code change.
   - Right after a rotation, verify that the connected service picks up the new value.
6. **Handling tokens**
   - An access token is also a credential. Do not leave it in logs or error messages, and cache it with its expiry (about 1 hour) in mind.
   - Pin `scope` to `https://vault.azure.net/.default`.
7. **Network and auditing**
   - If the Key Vault uses a firewall or private endpoint, verify that the agent's outbound IP is allowed.
   - Keep a history of secret reads with Key Vault diagnostic settings (audit logs).

---

## 7. Troubleshooting

| Symptom / error code | Main cause | Resolution |
| --- | --- | --- |
| `403 ForbiddenByRbac` (`Caller is not authorized to perform action on resource ... secrets/getSecret/action`) | The app has no RBAC role, the assignment is still **propagating**, or the vault uses the access policy model | Verify `Key Vault Secrets User` on the Key Vault scope → **wait 30 seconds to 1 minute (up to several minutes) and retry** → check that the vault's permission model is Azure RBAC (if it is the access policy model, convert it or grant a policy) |
| `AADSTS7000215` — Invalid client secret provided | The **Secret ID** was used instead of the client secret **Value**, or a typo, leading/trailing whitespace or newline, or an expired secret | In the app registration → Certificates & secrets, create a new secret and copy its **Value**; check the expiry date |
| `AADSTS7000222` — client secret expired | The client secret has expired | Issue a new secret and update the environment variable or secret store |
| `AADSTS700016` — Application not found in directory | Typo in `CLIENT_ID`, or an app from another tenant | Re-check the tenant ID and client ID |
| `AADSTS90002` — Tenant not found | Typo or malformed `TENANT_ID` | Copy the Directory (tenant) ID from the Entra ID overview |
| `401 Unauthorized` / `Signature validation failed` | Expired token, or a wrong `scope` produced a token for another audience | Confirm `scope=https://vault.azure.net/.default`, issue a new token, and check the `Authorization: Bearer <token>` header format |
| `404 SecretNotFound` (`Secret not found`) | Typo in the secret name, a deleted secret, or the wrong vault | Check `VAULT_NAME` and `SECRET_NAME`, and confirm the name in the vault's secret list |
| `403 ForbiddenByPolicy` | The Key Vault firewall/private endpoint blocks the request IP | Allow the executing environment's IP in the Key Vault networking settings, or run from an allowed network |
| `SecretDisabled` / `403` (enabled=false) | The secret is disabled | Ask an operator to enable that version or add a new version |
| HTTP 200 but the value is empty | The secret value is an empty string, or a different key was read | Check the actual value and version in Key Vault |
| Sudden 403/401 | Client secret expired or a secret was rotated | Check expiry, rotate the secret, and confirm the new secret version |

### Quick diagnostic order

1. Did you get a token? (HTTP 200 plus an `access_token`)
2. Is the token's audience (`aud`) `https://vault.azure.net`?
3. Is `Key Vault Secrets User` assigned **at that vault's scope** to the app's **object ID**? (The assignment goes to the service principal's object ID, not the app registration's client ID.)
4. Is the vault's permission model Azure RBAC?
5. Has at least a minute passed since the role assignment?
6. Are the vault name and secret name exact? (Secret names are case-insensitive, lowercase letters, digits, and hyphens.)

---

## 8. Repository layout

```
agent-azure-keyvault-guide/
├── README.md                       # This guide (English)
├── README.ko.md                    # Korean translation of this guide
├── SKILL.md                        # Runbook for AI agents (English, with YAML frontmatter)
├── examples/
│   ├── fetch_secret.py             # Dependency-free Python example (never prints the raw value)
│   └── fetch_secret_cli.sh         # Example script built on the Azure CLI (az)
└── LICENSE                         # MIT License
```

### Using `examples/fetch_secret.py`

```bash
export AZURE_TENANT_ID="<TENANT_ID>"
export AZURE_CLIENT_ID="<CLIENT_ID>"
export AZURE_CLIENT_SECRET="<CLIENT_SECRET>"
export AZURE_KEYVAULT_NAME="<VAULT_NAME>"
export AZURE_SECRET_NAME="<SECRET_NAME>"

python3 examples/fetch_secret.py
```

- Default behavior: it fetches the secret and then shows only presence, length, version, and update time — **never the raw value**.
- To use it from your own code, import `get_secret_value()` and keep the value in memory only.

### Using `examples/fetch_secret_cli.sh`

```bash
export AZURE_TENANT_ID="<TENANT_ID>"
export AZURE_CLIENT_ID="<CLIENT_ID>"
export AZURE_CLIENT_SECRET="<CLIENT_SECRET>"
export AZURE_KEYVAULT_NAME="<VAULT_NAME>"
export AZURE_SECRET_NAME="<SECRET_NAME>"

bash examples/fetch_secret_cli.sh
```

- It runs `az login --service-principal` and then `az keyvault secret show`; it prints only the length, not the value.

---

## 9. License

[MIT License](LICENSE)

---

## Contact

If you have any questions or need help, email **gnh1201@catswords.re.kr**.
