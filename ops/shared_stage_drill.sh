#!/usr/bin/env bash
# Disposable CI cluster only. Never run on a shared production server.
set -euo pipefail
umask 077
[[ "${GITHUB_ACTIONS:-}" == true && "${CI:-}" == true ]]
[[ "${POSTGRES_CONTAINER:-}" =~ ^[a-f0-9]{64}$ ]]
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
pg() { docker exec -i "$POSTGRES_CONTAINER" "$@"; }
pg psql -X -v ON_ERROR_STOP=1 -U amhh -d postgres <<'SQL'
CREATE ROLE amhh_stage_app LOGIN PASSWORD 'synthetic-stage-ci-only' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 6;
CREATE ROLE neighbor_app LOGIN PASSWORD 'synthetic-neighbor-ci-only' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 3;
CREATE DATABASE amhh_stage;
CREATE DATABASE neighbor;
REVOKE ALL ON DATABASE amhh_stage FROM PUBLIC;
REVOKE ALL ON DATABASE neighbor FROM PUBLIC;
-- Baseline DB belongs only to the disposable CI cluster.
REVOKE CONNECT ON DATABASE amhh FROM PUBLIC;
GRANT CONNECT ON DATABASE amhh_stage TO amhh_stage_app;
GRANT CONNECT ON DATABASE neighbor TO neighbor_app;
SQL
pg psql -X -v ON_ERROR_STOP=1 -U amhh -d amhh_stage <<'SQL'
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE,CREATE ON SCHEMA public TO amhh_stage_app;
SQL
pg psql -X -v ON_ERROR_STOP=1 -U amhh -d neighbor <<'SQL'
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE,CREATE ON SCHEMA public TO neighbor_app;
SET ROLE neighbor_app;
CREATE TABLE sentinel (value text NOT NULL);
INSERT INTO sentinel VALUES ('neighbor-unchanged');
SQL
export DJANGO_SETTINGS_MODULE=spike.shared_stage_settings AMHH_SHARED_STAGE=synthetic-only AMHH_STAGE_ORIGIN=https://localhost:18443
export AMHH_SECRET_KEY="$(openssl rand -hex 32)" AMHH_PROXY_TOKEN="$(openssl rand -hex 32)"
export PGHOST=127.0.0.1 PGPORT=5432 PGDATABASE=amhh_stage PGUSER=amhh_stage_app PGPASSWORD=synthetic-stage-ci-only PGSSLMODE=disable
fail() { if "$@" >"$work/refused" 2>&1; then echo 'Unexpected success'; exit 1; fi; }
fail env PGDATABASE=neighbor python -m ops.shared_stage migrate
fail env PGUSER=amhh python -m ops.shared_stage check
fail env PGHOST=example.invalid python -m ops.shared_stage check
fail env AMHH_SHARED_STAGE= python -m ops.shared_stage check
fail env PGPASSWORD= python -m ops.shared_stage check
fail env PGHOSTADDR=127.0.0.1 python -m ops.shared_stage check
fail env PGSERVICE=foreign python -m ops.shared_stage check
python -m ops.shared_stage check
pg psql -X -v ON_ERROR_STOP=1 -U amhh -d postgres -c 'GRANT CONNECT ON DATABASE neighbor TO amhh_stage_app'
fail python -m ops.shared_stage check
pg psql -X -v ON_ERROR_STOP=1 -U amhh -d postgres -c 'REVOKE CONNECT ON DATABASE neighbor FROM amhh_stage_app'
pg psql -X -v ON_ERROR_STOP=1 -U amhh -d postgres -c 'ALTER ROLE amhh_stage_app CONNECTION LIMIT -1'
fail python -m ops.shared_stage check
pg psql -X -v ON_ERROR_STOP=1 -U amhh -d postgres -c 'ALTER ROLE amhh_stage_app CONNECTION LIMIT 6'
pg psql -X -v ON_ERROR_STOP=1 -U amhh -d postgres -c 'GRANT CONNECT ON DATABASE amhh_stage TO neighbor_app'
fail python -m ops.shared_stage check
pg psql -X -v ON_ERROR_STOP=1 -U amhh -d postgres -c 'REVOKE CONNECT ON DATABASE amhh_stage FROM neighbor_app'
python -m ops.shared_stage migrate
python -m spike.demo_seed seed > "$work/accounts.json"
# Prove cooperative migration exclusion with a separate session lock.
python - <<'PY'
import os,sys,subprocess,psycopg
with psycopg.connect() as c:
    c.execute('SELECT pg_advisory_lock(7412211)')
    p=subprocess.run([sys.executable,'-m','ops.shared_stage','migrate'],capture_output=True,timeout=15)
    assert p.returncode!=0
PY
# Re-run migration and verify persistent data across independent processes.
python -m ops.shared_stage migrate
python - <<'PY'
import django
django.setup()
from django.db import connection
from spike.models import Member,Listing,Agreement
from spike.market_contract import INTENTS
assert Member.objects.count()==11
assert set(Listing.objects.values_list('intent',flat=True))==set(INTENTS)
assert Agreement.objects.filter(status='completed').count()==1
with connection.cursor() as c:
    c.execute("SELECT current_setting('statement_timeout'),current_setting('lock_timeout'),current_setting('idle_in_transaction_session_timeout')")
    assert c.fetchone()==('15s','5s','30s')
PY
python - <<'PY'
import psycopg
for db,user,password in [('neighbor','amhh_stage_app','synthetic-stage-ci-only'),('amhh_stage','neighbor_app','synthetic-neighbor-ci-only')]:
    try: psycopg.connect(host='127.0.0.1',port=5432,dbname=db,user=user,password=password).close()
    except psycopg.OperationalError: pass
    else: raise AssertionError('cross database access permitted')
PY
python -m ops.shared_stage_restart_probe "$work/accounts.json"
if [[ ${AMHH_PLATFORM_CI:-} == pg16 ]]; then
    AMHH_STAGE_ORIGIN=https://stage.example.test AMHH_PLATFORM_STAGE=synthetic-only python -m ops.platform_stage_probe "$work/accounts.json"
    export AMHH_PLATFORM_STAGE=synthetic-only
fi
# One designated synthetic account, actual guarded offline CLI. No web/worker running.
python - "$work" <<'PY'
import sys,django
from pathlib import Path
django.setup()
from django.contrib.auth import get_user_model
from spike.models import Member,Profile
from spike.privacy import change_request,acknowledge
u=get_user_model().objects.create_user(username='synthetic_privacy_stage_fixture')
m=Member.objects.create(active=True,unit=2,user=u)
Profile.objects.create(member=m,headline='SYNTHETIC-ERASURE-MARKER')
admin=Member.objects.get(user__username='demo_admin')
row=change_request(u.pk,'request')
acknowledge(admin.pk,row.pk)
Path(sys.argv[1],'privacy-request').write_text(str(row.pk))
PY
request_id=$(cat "$work/privacy-request")
fail python -m ops.privacy_stage plan "$request_id"
export AMHH_PRIVACY_MAINTENANCE=synthetic-only
fail env PGDATABASE=neighbor python -m ops.privacy_stage plan "$request_id"
python -m ops.privacy_stage plan "$request_id" > "$work/privacy-plan.json"
confirmation=$(python -c 'import json,sys; p=json.load(open(sys.argv[1])); assert p["status"]=="ready"; print(p["confirmation"])' "$work/privacy-plan.json")
fail python -m ops.privacy_stage apply "$request_id" --confirm wrong
python -m ops.privacy_stage apply "$request_id" --confirm "$confirmation" > "$work/privacy-result.json"
fail python -m ops.privacy_stage apply "$request_id" --confirm "$confirmation"
unset AMHH_PRIVACY_MAINTENANCE
python - "$work" <<'PY'
import sys,json,django
from pathlib import Path
django.setup()
from django.contrib.auth import get_user_model
from spike.models import Member,Profile,PrivacyRequest
assert json.loads(Path(sys.argv[1],'privacy-result.json').read_text())['status']=='minimized'
assert not get_user_model().objects.filter(username='synthetic_privacy_stage_fixture').exists()
assert not Profile.objects.filter(headline='SYNTHETIC-ERASURE-MARKER').exists()
assert Member.objects.filter(minimized_at__isnull=False,user__isnull=True,active=False).count()==1
assert PrivacyRequest.objects.filter(status='minimized').count()==1
PY
echo 'PRIVACY_MINIMIZATION_PASS plan=1 explicit_opt_in=1 wrong_db_denied=1 bad_confirm_denied=1 replay_denied=1'
# Dump with restricted app role using the actual staging backup command.
# PostgreSQL clients from the same pinned service container via local wrappers.
mkdir -m 700 "$work/bin" "$work/backups"
# Host runner clients must be compatible with PostgreSQL 17; use the service image binaries.
# Copy client binaries is not portable, so use installed matching host clients via CI setup.
python -m ops.shared_stage backup "$work/backups" > "$work/backup.json"
mkdir -m 700 "$work/capacity"
python - "$work/capacity" <<'PY'
import sys
from pathlib import Path
from ops.backup_inventory import CAP,inventory
folder=Path(sys.argv[1])
for n in range(CAP):
    p=folder/f'amhh-stage-20261204T0000{n:02d}Z-0123456789abcdef.dump'
    p.write_bytes(b'synthetic cap fixture');p.chmod(0o600)
assert not inventory(folder)['can_create']
PY
fail python -m ops.shared_stage backup "$work/capacity"
[[ "$(find "$work/capacity" -type f | wc -l)" == 14 ]]
echo 'PRIVACY_RETENTION_CAP_PASS cap=14 no_pruning=1'
python - "$work" <<'PY'
import sys,json,hashlib
from pathlib import Path
work=Path(sys.argv[1]);info=json.loads((work/'backup.json').read_text())
p=work/'backups'/info['file']
assert p.stat().st_mode & 0o777==0o600
with p.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==info['sha256']
PY
backup=$(find "$work/backups" -name '*.dump' -type f)
# Simulate a transfer into a separately owned/private destination directory.
# No external destination, remote credentials or network transfer in CI.
mkdir -m 700 "$work/receiver"
backup_name=$(basename "$backup")
backup_sha=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$work/backup.json")
cp "$backup" "$work/receiver/$backup_name"
chmod 600 "$work/receiver/$backup_name"
python -m ops.backup_verify "$work/receiver/$backup_name" "$backup_sha" > "$work/receipt.json"
python - "$work" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1])
a=json.loads((p/'backup.json').read_text())
b=json.loads((p/'receipt.json').read_text())
assert b==dict(a,catalog_verified=True)
PY
# Restore from the verified destination copy, never from the source database.
backup="$work/receiver/$backup_name"
echo 'BACKUP_TRANSFER_VERIFY_PASS local_simulation=1 full_sha256=1 catalog=1'
pg createdb -U amhh amhh_stage_restore
pg pg_restore -U amhh --exit-on-error --single-transaction --no-owner --no-acl -d amhh_stage_restore < "$backup"
[[ "$(pg psql -X -At -U amhh -d amhh_stage_restore -c 'SELECT count(*) FROM spike_member')" == 12 ]]
[[ "$(pg psql -X -At -U amhh -d amhh_stage_restore -c "SELECT count(*) FROM auth_user WHERE username='synthetic_privacy_stage_fixture'")" == 0 ]]
[[ "$(pg psql -X -At -U amhh -d amhh_stage_restore -c "SELECT count(*) FROM spike_profile WHERE headline='SYNTHETIC-ERASURE-MARKER'")" == 0 ]]
[[ "$(pg psql -X -At -U amhh -d neighbor -c 'SELECT value FROM sentinel')" == neighbor-unchanged ]]
# No DROP or restore into source/neighbor. Service container is disposed by CI.
echo 'SHARED_DB_PASS restricted_role=1 wrong_target=1 cross_db_denied=2 timeouts=1 persistence=1 backup_restore=1 neighbor_unchanged=1'

# Rehearse a database-specific ACL change and rollback on a fresh CI fixture.
pg psql -X -v ON_ERROR_STOP=1 -U amhh -d postgres <<'SQL'
CREATE DATABASE acl_drill OWNER neighbor_app;
CREATE ROLE acl_drill_maintenance LOGIN PASSWORD 'synthetic-maintenance-ci-only';
SQL
python - <<'PY'
import psycopg

def open_db(role, password, database='acl_drill'):
    return psycopg.connect(host='127.0.0.1', port=5432, dbname=database,
                           user=role, password=password, connect_timeout=5)

def check_connection(role, password):
    with open_db(role, password) as conn:
        assert conn.execute('SELECT current_user, current_database()').fetchone() == (role, 'acl_drill')

def acl(admin):
    return admin.execute("""
        SELECT a.grantee, a.grantor, a.privilege_type, a.is_grantable
        FROM pg_database d, LATERAL aclexplode(coalesce(d.datacl, acldefault('d', d.datdba))) a
        WHERE d.datname = 'acl_drill' ORDER BY 1, 2, 3, 4
    """).fetchall()

owner = ('neighbor_app', 'synthetic-neighbor-ci-only')
maintenance = ('acl_drill_maintenance', 'synthetic-maintenance-ci-only')
unrelated = ('amhh_stage_app', 'synthetic-stage-ci-only')
with open_db('amhh', 'synthetic', 'postgres') as admin:
    before = acl(admin)
    admin.commit()
    for credentials in (owner, maintenance, unrelated):
        check_connection(*credentials)

    with admin.transaction():
        admin.execute('SET LOCAL lock_timeout = 2000')
        admin.execute('GRANT CONNECT ON DATABASE acl_drill TO acl_drill_maintenance')
        admin.execute('REVOKE CONNECT ON DATABASE acl_drill FROM PUBLIC')
    for credentials in (owner, maintenance):
        check_connection(*credentials)
    try:
        check_connection(*unrelated)
    except psycopg.OperationalError as error:
        if 'permission denied for database' not in str(error):
            raise
    else:
        raise AssertionError('unrelated login retained CONNECT')

    with admin.transaction():
        admin.execute('SET LOCAL lock_timeout = 2000')
        admin.execute('GRANT CONNECT ON DATABASE acl_drill TO PUBLIC')
        admin.execute('REVOKE CONNECT ON DATABASE acl_drill FROM acl_drill_maintenance')
        assert acl(admin) == before
    for credentials in (owner, maintenance, unrelated):
        check_connection(*credentials)
print('DATABASE_ACL_ROLLBACK_PASS fresh_connections=9 original_effective_acl=1')
PY
