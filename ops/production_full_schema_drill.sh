#!/usr/bin/env bash
# Disposable CI service only. Never run on a shared or production server.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${AMHH_PRODUCTION_LAB:-} == synthetic-only && ${PGHOST:-} == 127.0.0.1 && ${PGPORT:-} == 5432 && ${PGUSER:-} == postgres && ${PGPASSWORD:-} == synthetic && ${PGDATABASE:-} == postgres ]] || { echo 'DISPOSABLE_CI_ONLY'; exit 1; }
psql -X -v ON_ERROR_STOP=1 <<'SQL'
CREATE ROLE amhh_migrate LOGIN PASSWORD 'synthetic-migration-only' CONNECTION LIMIT 1;
CREATE ROLE amhh_app LOGIN PASSWORD 'synthetic-runtime-only' CONNECTION LIMIT 6;
CREATE ROLE synthetic_neighbor LOGIN;
CREATE DATABASE amhh;
CREATE DATABASE synthetic_neighbor;
REVOKE ALL ON DATABASE amhh FROM PUBLIC;
REVOKE ALL ON DATABASE synthetic_neighbor FROM PUBLIC;
GRANT CONNECT ON DATABASE amhh TO amhh_migrate,amhh_app;
GRANT CONNECT ON DATABASE synthetic_neighbor TO synthetic_neighbor;
SQL
psql -X -v ON_ERROR_STOP=1 -d amhh <<'SQL'
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO amhh_migrate;
GRANT USAGE ON SCHEMA public TO amhh_app;
SQL
export DJANGO_SETTINGS_MODULE=spike.production_lab_settings
migration() { PGDATABASE=amhh PGUSER=amhh_migrate PGPASSWORD=synthetic-migration-only "$@"; }
runtime() { PGDATABASE=amhh PGUSER=amhh_app PGPASSWORD=synthetic-runtime-only "$@"; }
migration python -m django migrate spike 0053 --noinput
migration python - <<'PY'
import django
django.setup()
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
apps=MigrationExecutor(connection).loader.project_state([('spike','0053_avatar')]).apps
m=apps.get_model('spike','Member').objects.create(unit=99,active=False)
apps.get_model('spike','SupportTicket').objects.create(author=m,category='suggestion',body='synthetic legacy feedback',status='closed')
PY
# Test actual guarded upgrade with runtime disabled, not just a Django command.
psql -X -v ON_ERROR_STOP=1 -c "ALTER ROLE amhh_migrate PASSWORD 'fixture-only-migration-0123456789'"
maintenance() { PGDATABASE=amhh PGUSER=amhh_migrate PGPASSWORD=fixture-only-migration-0123456789 PGSSLMODE=disable AMHH_PRODUCTION_MODE=synthetic-acceptance DJANGO_SETTINGS_MODULE=spike.production_migration_settings "$@"; }
if maintenance python -m ops.production_migrate migrate; then
    echo 'Maintenance accepted live runtime login'; exit 1
fi
psql -X -v ON_ERROR_STOP=1 -c 'ALTER ROLE amhh_app NOLOGIN'
maintenance python -m ops.production_migrate check
maintenance python -m ops.production_migrate migrate
maintenance python -m ops.production_migrate migrate
maintenance python -m django makemigrations --check --dry-run
psql -X -v ON_ERROR_STOP=1 <<'SQL'
ALTER ROLE amhh_migrate NOLOGIN;
ALTER ROLE amhh_app LOGIN;
SQL
echo 'PROD_MAINTENANCE_PASS refusal_when_runtime_enabled=1 upgrade=1 replay=1'
runtime python -m django migrate --check
runtime python -m ops.production_full_schema_probe
