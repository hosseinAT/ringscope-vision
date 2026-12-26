#!/usr/bin/env bash
# Explicit manual deployment. No cloud changes from the default CI workflow.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${RS_GROUP:?Set RS_GROUP to the existing dedicated resource group}"
: "${RS_SUBSCRIPTION:?Set RS_SUBSCRIPTION explicitly}"
: "${RS_TAG:?Set a unique immutable version tag}"
[[ "$RS_TAG" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]{0,62}$ ]] || exit 2
export AZURE_CORE_COLLECT_TELEMETRY=no
args=(--subscription "$RS_SUBSCRIPTION" --resource-group "$RS_GROUP" --template-file infra/main.bicep)
az deployment group what-if "${args[@]}" --parameters workerTag="$RS_TAG"
if [[ "${RS_APPLY:-}" != yes ]]; then
  echo 'Preview only. No resources created.'
  exit 0
fi
registry=$(az deployment group create "${args[@]}" --name ringscope-base --query properties.outputs.registryName.value -o tsv)
az acr build --subscription "$RS_SUBSCRIPTION" --registry "$registry" --image "ringscope:$RS_TAG" .
az deployment group create "${args[@]}" --name ringscope-worker --parameters workerTag="$RS_TAG" --query properties.outputs
