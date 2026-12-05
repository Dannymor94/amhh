#!/usr/bin/env bash
# CI-only disposable databases; never run against an existing application DB.
set -euo pipefail
umask 077
[[ "${GITHUB_ACTIONS:-}" == true && "${CI:-}" == true ]]
[[ "${POSTGRES_CONTAINER:-}" =~ ^[a-f0-9]{64}$ ]]
work=$(mktemp -d)
source_db="amhh_drill_source_${GITHUB_RUN_ID}_${GITHUB_RUN_ATTEMPT}"
target_db="amhh_drill_target_${GITHUB_RUN_ID}_${GITHUB_RUN_ATTEMPT}"
[[ "$source_db" =~ ^amhh_drill_source_[0-9]+_[0-9]+$ ]]
[[ "$target_db" =~ ^amhh_drill_target_[0-9]+_[0-9]+$ ]]
pg() { docker exec -i "$POSTGRES_CONTAINER" "$@"; }
cleanup() { rm -rf "$work"; }
trap cleanup EXIT
# No DROP DATABASE, overwrite or destructive restore. createdb fails if name exists.
pg createdb -U amhh "$source_db"
pg createdb -U amhh "$target_db"
export DJANGO_SETTINGS_MODULE=spike.settings
PGDATABASE="$source_db" python -m django migrate --noinput
PGDATABASE="$source_db" python -m spike.restore_probe seed
PGDATABASE="$source_db" python -m spike.restore_probe fingerprint > "$work/source.txt"
pg pg_dump -U amhh -Fc --no-owner --no-acl "$source_db" > "$work/backup.dump"
test -s "$work/backup.dump"
(cd "$work"; sha256sum backup.dump > backup.sha256; sha256sum -c backup.sha256)
pg pg_restore -U amhh --list < "$work/backup.dump" > "$work/catalog.txt"
pg pg_restore -U amhh --exit-on-error --single-transaction --no-owner --no-acl -d "$target_db" < "$work/backup.dump"
PGDATABASE="$target_db" python -m spike.restore_probe fingerprint > "$work/target.txt"
cmp "$work/source.txt" "$work/target.txt"
PGDATABASE="$target_db" python -m spike.restore_probe verify
# Backup must not leave the runner or be published as a public artifact.
printf 'RESTORE_DRILL_PASS bytes=%s\n' "$(wc -c < "$work/backup.dump")"

# Exercise separate-process monitoring against the restored disposable DB.
PGDATABASE="$target_db" python ops/health_probe.py > "$work/healthy.json"
PGDATABASE="$target_db" python -m spike.restore_probe backlog
code=0
PGDATABASE="$target_db" python ops/health_probe.py > "$work/attention.json" || code=$?
[[ "$code" == 1 ]]
code=0
PGDATABASE="$target_db" PGHOST=127.0.0.1 PGPORT=1 python ops/health_probe.py > "$work/unavailable.json" || code=$?
[[ "$code" == 2 ]]
python - "$work" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1])
healthy=json.loads((p/'healthy.json').read_text())
attention=json.loads((p/'attention.json').read_text())
unavailable=json.loads((p/'unavailable.json').read_text())
assert healthy['state']=='healthy'
assert attention['state']=='attention' and attention['pending']==101 and attention['stale'] and attention['support_overdue']==1
assert unavailable=={'state':'unavailable'}
print('MONITOR_PROBE_PASS healthy=0 attention=1 unavailable=2 pending=101 overdue_support=1')
PY
