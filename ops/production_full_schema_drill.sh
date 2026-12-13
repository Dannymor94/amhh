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
migration python -m django migrate --noinput
migration python -m django makemigrations --check --dry-run
psql -X -v ON_ERROR_STOP=1 -d amhh <<'SQL'
SET ROLE amhh_migrate;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO amhh_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO amhh_app;
REVOKE INSERT, UPDATE, DELETE ON django_migrations FROM amhh_app;
RESET ROLE;
SQL
psql -X -v ON_ERROR_STOP=1 -c 'ALTER ROLE amhh_migrate NOLOGIN'
runtime python -m django migrate --check
runtime python -m ops.production_full_schema_probe
