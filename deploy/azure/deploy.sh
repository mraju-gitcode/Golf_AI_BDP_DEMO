#!/usr/bin/env bash
# Deploy GolfPM Assist to Azure Container Apps.
#
#   Azure Container Registry builds the image from this repo (no local Docker needed), and one Container App
#   runs the agent, the API, the web console and the mailbox poller.
#
# Prerequisites: Azure CLI (az) signed in with `az login`, and a subscription where you can create resources.
# Secrets are read from the local .env and demo_config.json (both git-ignored) and stored as Container App
# secrets. Nothing secret is passed to the image or written to the repo.
#
# Usage (from the repo root):
#   bash deploy/azure/deploy.sh            # first deploy, or redeploy after a code change
#   GOLFPM_RG=golfpm-demo GOLFPM_LOCATION=eastus2 bash deploy/azure/deploy.sh
set -euo pipefail

cd "$(dirname "$0")/../.."

RG="${GOLFPM_RG:-golfpm-assist-rg}"
LOCATION="${GOLFPM_LOCATION:-eastus2}"
APP="${GOLFPM_APP:-golfpm-assist}"
ENV_NAME="${GOLFPM_ENV:-golfpm-assist-env}"
# Registry names are global, 5-50 lowercase letters and digits.
ACR="${GOLFPM_ACR:-golfpmassist$(az account show --query id -o tsv | tr -d '-' | cut -c1-8)}"
TAG="$(git rev-parse --short HEAD 2>/dev/null || date +%Y%m%d%H%M)"
IMAGE="$ACR.azurecr.io/golfpm-assist:$TAG"

# Read KEY from .env (first match, quotes stripped). Empty if missing.
envval() {
  [ -f .env ] || return 0
  grep -E "^[[:space:]]*$1=" .env | head -1 | cut -d= -f2- | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' \
    -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/" | tr -d '\r'
}

echo "==> Resource group $RG in $LOCATION"
az group create -n "$RG" -l "$LOCATION" -o none

echo "==> Container registry $ACR"
az acr show -n "$ACR" -g "$RG" -o none 2>/dev/null || az acr create -n "$ACR" -g "$RG" --sku Basic -o none

echo "==> Building $IMAGE in Azure (uses the Dockerfile; ui/dist is already built in the repo)"
az acr build -r "$ACR" -t "golfpm-assist:$TAG" -t "golfpm-assist:latest" . -o none

echo "==> Container Apps environment $ENV_NAME"
az containerapp env show -n "$ENV_NAME" -g "$RG" -o none 2>/dev/null \
  || az containerapp env create -n "$ENV_NAME" -g "$RG" -l "$LOCATION" -o none

# ---- secrets and settings -----------------------------------------------------------------------------
SECRETS=()
ENVS=("PORT=8000")
add_secret() {  # add_secret <secret-name> <ENV_VAR> <value>
  if [ -n "$3" ]; then SECRETS+=("$1=$3"); ENVS+=("$2=secretref:$1"); fi
}
add_setting() {  # add_setting <ENV_VAR> (copied from .env when set there)
  local v; v="$(envval "$1")"; if [ -n "$v" ]; then ENVS+=("$1=$v"); fi
}

add_secret azure-openai-key AZURE_OPENAI_API_KEY "$(envval AZURE_OPENAI_API_KEY)"
add_secret openai-key OPENAI_API_KEY "$(envval OPENAI_API_KEY)"
add_secret mailbox-password GOLFPM_MAILBOX_PASSWORD "$(envval GOLFPM_MAILBOX_PASSWORD)"
if [ -f demo_config.json ]; then
  add_secret demo-config GOLFPM_DEMO_CONFIG_JSON \
    "$(python3 -c 'import json,sys; print(json.dumps(json.load(open("demo_config.json", encoding="utf-8-sig")), separators=(",", ":")))')"
fi
for k in AZURE_OPENAI_ENDPOINT AZURE_OPENAI_API_VERSION GOLFPM_MODE GOLFPM_TRIAGE_MODEL GOLFPM_REPLY_MODEL \
         GOLFPM_FAST_MODEL GOLFPM_AGENT_MODEL GOLFPM_REASONING_EFFORT GOLFPM_AGENT_EFFORT \
         GOLFPM_MAILBOX_ADDRESS GOLFPM_MAILBOX_NAME GOLFPM_POLL_SECONDS GOLFPM_IMAP_HOST GOLFPM_IMAP_PORT \
         GOLFPM_SMTP_HOST GOLFPM_SMTP_PORT GOLFPM_SEND_EMAIL; do
  add_setting "$k"
done

# One replica only: the case store is SQLite inside the container and the mailbox poller must not run twice.
if az containerapp show -n "$APP" -g "$RG" -o none 2>/dev/null; then
  echo "==> Updating $APP"
  if [ ${#SECRETS[@]} -gt 0 ]; then az containerapp secret set -n "$APP" -g "$RG" --secrets "${SECRETS[@]}" -o none; fi
  az containerapp update -n "$APP" -g "$RG" --image "$IMAGE" --replace-env-vars "${ENVS[@]}" \
    --min-replicas 1 --max-replicas 1 -o none
else
  echo "==> Creating $APP"
  SECRET_ARGS=(); if [ ${#SECRETS[@]} -gt 0 ]; then SECRET_ARGS=(--secrets "${SECRETS[@]}"); fi
  az containerapp create -n "$APP" -g "$RG" --environment "$ENV_NAME" \
    --image "$IMAGE" --registry-server "$ACR.azurecr.io" --registry-identity system \
    --ingress external --target-port 8000 --cpu 1 --memory 2Gi \
    --min-replicas 1 --max-replicas 1 \
    "${SECRET_ARGS[@]}" --env-vars "${ENVS[@]}" -o none
fi

URL="https://$(az containerapp show -n "$APP" -g "$RG" --query properties.configuration.ingress.fqdn -o tsv)"
echo
echo "GolfPM Assist is deployed: $URL"
echo "Health check:             $URL/api/health"
echo "Logs:                     az containerapp logs show -n $APP -g $RG --follow"
echo
echo "The console is public until you turn on sign-in (see docs/AZURE_DEPLOYMENT.md, step 4)."
