#!/usr/bin/env bash
# Disposable CI cluster only, after the full-schema and perimeter probes.
set -euo pipefail
umask 077
[[ ${GITHUB_ACTIONS:-} == true && ${AMHH_PRODUCTION_LAB:-} == synthetic-only && ${PGHOST:-} == 127.0.0.1 && ${PGPORT:-} == 5432 && ${PGUSER:-} == amhh_app && ${PGDATABASE:-} == amhh && ${PGPASSWORD:-} == fixture-only-runtime-0123456789 && ${DJANGO_SETTINGS_MODULE:-} == spike.production_settings ]] || { echo 'DISPOSABLE_CI_ONLY'; exit 1; }
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
admin() { PGUSER=postgres PGPASSWORD=synthetic PGDATABASE=postgres "$@"; }
admin psql -X -v ON_ERROR_STOP=1 -d synthetic_neighbor <<'SQL'
CREATE TABLE sentinel (value text NOT NULL);
INSERT INTO sentinel VALUES ('neighbor-unchanged');
SQL
python - <<'PY'
import base64,uuid,django
django.setup()
from spike.models import Avatar,Member
Avatar.objects.create(member=Member.objects.get(user__username='synthetic_full_candidate'),kind='person',
    png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0uUAAAAASUVORK5CYII='),version=uuid.uuid4())
PY
mkdir -m 700 "$work/source" "$work/receiver" "$work/cap"
python -m ops.production_backup backup "$work/source" > "$work/receipt.json"
name=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["file"])' "$work/receipt.json")
sha=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$work/receipt.json")
cp "$work/source/$name" "$work/receiver/$name"
chmod 600 "$work/receiver/$name"
python -m ops.production_backup verify "$work/receiver/$name" "$sha" > "$work/verified.json"
cmp "$work/receipt.json" "$work/verified.json"
bad_sha="${sha%?}"
if [[ ${sha: -1} == 0 ]]; then bad_sha+="1"; else bad_sha+="0"; fi
if python -m ops.production_backup verify "$work/receiver/$name" "$bad_sha"; then
    echo 'Wrong full hash accepted'; exit 1
fi
python - "$work/cap" <<'PY'
from pathlib import Path
import sys
from ops.production_backup import CAP
folder=Path(sys.argv[1])
for n in range(CAP):
    p=folder/f'amhh-prod-20261204T0000{n:02d}Z-0123456789abcdef.dump'
    p.write_bytes(b'fixture')
    p.chmod(0o600)
PY
if python -m ops.production_backup backup "$work/cap"; then
    echo 'Backup retention limit ignored'; exit 1
fi
[[ "$(find "$work/cap" -type f | wc -l)" == 14 ]]
admin psql -X -v ON_ERROR_STOP=1 <<'SQL'
CREATE DATABASE amhh_restore_ci;
REVOKE ALL ON DATABASE amhh_restore_ci FROM PUBLIC;
SQL
admin pg_restore --exit-on-error --single-transaction --no-owner --no-acl -d amhh_restore_ci < "$work/receiver/$name"
query="SELECT u.username,t.status,t.final_reply FROM spike_supportticket t JOIN spike_member m ON m.id=t.author_id JOIN auth_user u ON u.id=m.user_id WHERE u.username='synthetic_full_candidate'"
[[ "$(admin psql -X -qAt -d amhh_restore_ci -c "$query")" == 'synthetic_full_candidate|closed|synthetic full schema answer' ]]
avatar="SELECT encode(png,'hex') FROM spike_avatar"
source_avatar=$(admin psql -X -qAt -d amhh -c "$avatar")
[[ -n "$source_avatar" && "$(admin psql -X -qAt -d amhh_restore_ci -c "$avatar")" == "$source_avatar" ]]
[[ "$(admin psql -X -qAt -d amhh_restore_ci -c "SELECT count(*) FROM spike_notification WHERE kind='ticket_reply'")" == 1 ]]
[[ "$(admin psql -X -qAt -d synthetic_neighbor -c 'SELECT value FROM sentinel')" == neighbor-unchanged ]]
python -m ops.production_runtime check
echo 'PROD_BACKUP_RESTORE_PASS local_copy/full_sha/catalog/cap/restore/feedback/avatar/notice/neighbor'
