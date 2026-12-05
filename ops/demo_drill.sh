#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ "${GITHUB_ACTIONS:-}" == true && "${CI:-}" == true ]]
[[ "${POSTGRES_CONTAINER:-}" =~ ^[a-f0-9]{64}$ ]]
name="amhh_demo_${GITHUB_RUN_ID}_${GITHUB_RUN_ATTEMPT}"
[[ "$name" =~ ^amhh_demo_[0-9]+_[0-9]+$ ]]
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
docker exec -i "$POSTGRES_CONTAINER" createdb -U amhh "$name"
export PGDATABASE="$name" PGHOST=127.0.0.1 DJANGO_SETTINGS_MODULE=spike.settings AMHH_DEMO=synthetic-only
python -m django migrate --noinput
python -m spike.demo_seed seed > "$work/accounts.json"
python -m spike.demo_seed verify "$work/accounts.json"
# Refuse to reseed or duplicate an existing demo; no credentials printed.
if python -m spike.demo_seed seed > "$work/retry.json" 2> "$work/retry.err"; then
  echo 'Unexpected reseed success'; exit 1
fi
python -m spike.demo_seed verify "$work/accounts.json"
echo 'DEMO_RESEED_REFUSED_PASS'
