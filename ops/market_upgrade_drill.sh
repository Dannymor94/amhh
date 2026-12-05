#!/usr/bin/env bash
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${CI:-}" == true ]]
[[ "${POSTGRES_CONTAINER:-}" =~ ^[a-f0-9]{64}$ ]]
export PGDATABASE="amhh_market_upgrade_${GITHUB_RUN_ID}_${GITHUB_RUN_ATTEMPT}" DJANGO_SETTINGS_MODULE=spike.settings
[[ "$PGDATABASE" =~ ^amhh_market_upgrade_[0-9]+_[0-9]+$ ]]
docker exec -i "$POSTGRES_CONTAINER" createdb -U amhh "$PGDATABASE"
python -m django migrate spike 0011 --noinput
python -m spike.market_migration_probe seed
python -m django migrate --noinput
python -m spike.market_migration_probe verify
