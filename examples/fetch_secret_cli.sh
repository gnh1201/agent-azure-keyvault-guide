#!/usr/bin/env bash
# Fetch an Azure Key Vault secret using the Azure CLI (az).
#
# Required environment variables:
#   AZURE_TENANT_ID       - Entra ID tenant (directory) ID
#   AZURE_CLIENT_ID       - App registration (client) ID
#   AZURE_CLIENT_SECRET   - Client secret VALUE (not the secret ID)
#   AZURE_KEYVAULT_NAME   - Key Vault name (e.g. my-vault -> my-vault.vault.azure.net)
#   AZURE_SECRET_NAME     - Name of the secret to read
#
# Security notes:
#   * This script never echoes the secret value. It prints only its length.
#   * Prefer injecting AZURE_CLIENT_SECRET from a secret manager or environment
#     rather than typing it on the command line (shell history / process list).
#   * The secret is kept in a shell variable only for the duration of the check
#     and then unset.
#
# Prerequisites:
#   Azure CLI installed and available as `az`:
#   https://learn.microsoft.com/cli/azure/install-azure-cli
#
# Usage:
#   export AZURE_TENANT_ID="<TENANT_ID>"
#   export AZURE_CLIENT_ID="<CLIENT_ID>"
#   export AZURE_CLIENT_SECRET="<CLIENT_SECRET>"
#   export AZURE_KEYVAULT_NAME="<VAULT_NAME>"
#   export AZURE_SECRET_NAME="<SECRET_NAME>"
#   bash fetch_secret_cli.sh

set -euo pipefail

die() {
  echo "[error] $*" >&2
  exit 1
}

if ! command -v az >/dev/null 2>&1; then
  die "'az' (Azure CLI) is not installed or not on PATH. Use fetch_secret.py (REST) instead."
fi

for var in AZURE_TENANT_ID AZURE_CLIENT_ID AZURE_CLIENT_SECRET AZURE_KEYVAULT_NAME AZURE_SECRET_NAME; do
  if [ -z "${!var:-}" ]; then
    die "Missing required environment variable: ${var}"
  fi
done

echo "[1/2] Signing in with service principal..."
# --allow-no-subscriptions lets a Key Vault data-plane-only SP sign in without
# needing a subscription-level role.
if ! az login \
  --service-principal \
  --username "${AZURE_CLIENT_ID}" \
  --password "${AZURE_CLIENT_SECRET}" \
  --tenant "${AZURE_TENANT_ID}" \
  --allow-no-subscriptions \
  --output none 1>/dev/null; then
  die "az login failed. Check AZURE_TENANT_ID / AZURE_CLIENT_ID / AZURE_CLIENT_SECRET (use the secret VALUE, not the ID, and check expiry)."
fi

echo "[2/2] Fetching secret metadata and value length (value is not printed)..."
if ! SECRET_VALUE="$(az keyvault secret show \
  --vault-name "${AZURE_KEYVAULT_NAME}" \
  --name "${AZURE_SECRET_NAME}" \
  --query value -o tsv)"; then
  die "az keyvault secret show failed. Check the vault/secret name, and confirm the app has 'Key Vault Secrets User' on the vault (RBAC propagation can take 30s-1min)."
fi

if [ -z "${SECRET_VALUE}" ]; then
  unset SECRET_VALUE
  die "Secret was fetched but its value is empty."
fi

echo "[ok] Secret fetched successfully (value intentionally not printed)."
echo "     vault         : ${AZURE_KEYVAULT_NAME}"
echo "     secret name   : ${AZURE_SECRET_NAME}"
echo "     value length  : ${#SECRET_VALUE} chars"

unset SECRET_VALUE
