#!/usr/bin/env bash
set -euo pipefail
umask 077
export RS_ACCOUNT=ringscopelab
RS_EMULATOR_KEY=$(openssl rand -base64 48)
export RS_EMULATOR_KEY
export AZURITE_ACCOUNTS="$RS_ACCOUNT:$RS_EMULATOR_KEY"
store=$(mktemp -d)
azurite --disableTelemetry --silent --location "$store" --blobHost 127.0.0.1 --queueHost 127.0.0.1 --tableHost 127.0.0.1 >"$store/output.log" 2>&1 &
service=$!
cleanup() {
  kill "$service" 2>/dev/null || true
  wait "$service" 2>/dev/null || true
  rm -rf -- "$store"
}
trap cleanup EXIT
for i in {1..50}; do
  kill -0 "$service"
  if grep -q "Queue service successfully listens" "$store/output.log" && grep -q "Blob service successfully listens" "$store/output.log"; then break; fi
  sleep .2
done
kill -0 "$service"
NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost python -m scripts.azure_probe
