#!/usr/bin/env bash
# Synthetic CI only. Never restore into an existing source database.
set -euo pipefail
umask 077
[[ ${GITHUB_ACTIONS:-} == true && ${AMHH_PRODUCTION_LAB:-} == synthetic-only && ${PGHOST:-} == 127.0.0.1 && ${PGPORT:-} == 5432 && ${PGUSER:-} == postgres && ${PGPASSWORD:-} == synthetic && ${PGDATABASE:-} == postgres ]] || { echo DISPOSABLE_CI_ONLY; exit 1; }
baseline=$(realpath "$1")
[[ "$(git -C "$baseline" rev-parse HEAD)" == 17248e940f4e035cc8890d9e606cf8b73948252c ]]
source=amhh_mvp_rollback_source_ci
restore=amhh_mvp_rollback_restore_ci
work=$(mktemp -d)
source_created=0
restore_created=0
cleanup() {
    if [[ $restore_created == 1 ]]; then psql -X -v ON_ERROR_STOP=1 -c "DROP DATABASE $restore" >/dev/null || true; fi
    if [[ $source_created == 1 ]]; then psql -X -v ON_ERROR_STOP=1 -c "DROP DATABASE $source" >/dev/null || true; fi
    rm -rf -- "$work"
}
trap cleanup EXIT
[[ "$(psql -X -qAt -c "SELECT count(*) FROM pg_database WHERE datname IN ('$source','$restore')")" == 0 ]]
psql -X -v ON_ERROR_STOP=1 -c "CREATE DATABASE $source"
source_created=1
psql -X -v ON_ERROR_STOP=1 -c "REVOKE ALL ON DATABASE $source FROM PUBLIC"
old() { local db="$1"; shift; (cd "$baseline"; PGDATABASE="$db" DJANGO_SETTINGS_MODULE=spike.settings python "$@"); }
new() { PGDATABASE="$source" DJANGO_SETTINGS_MODULE=spike.settings python "$@"; }
old "$source" -m django migrate --noinput
old "$source" - <<'PY'
import django
django.setup()
from django.contrib.auth import get_user_model
from spike.models import Member,SupportTicket
admin=Member.objects.create(active=True,unit=1,role='central_admin',user=get_user_model().objects.create_user(username='synthetic_rollback_admin',password='Synthetic-Rollback!493'))
SupportTicket.objects.create(author=admin,category='suggestion',body='synthetic pre-upgrade sentinel',status='closed')
PY
PGDATABASE="$source" pg_dump --format=custom > "$work/pre.dump"
(cd "$work"; sha256sum pre.dump > pre.sha256; sha256sum -c pre.sha256)
new -m django migrate --noinput
new - <<'PY'
import django
django.setup()
from spike.models import Member,Notification,SupportTicket
from spike.self_registration import register,mark_reviewed
admin=Member.objects.get(user__username='synthetic_rollback_admin')
member=register('Synthetic newcomer','synthetic_rollback_new','Synthetic-Newcomer!493','Synthetic-Newcomer!493')
assert member.active and Notification.objects.filter(member=admin,kind='new_member',object_id=member.pk).count()==1
mark_reviewed(admin.pk,member.pk)
assert SupportTicket.objects.filter(body='synthetic pre-upgrade sentinel').count()==1
PY
# Restore a new quarantined database, never overwrite the migrated source.
psql -X -v ON_ERROR_STOP=1 -c "CREATE DATABASE $restore"
restore_created=1
psql -X -v ON_ERROR_STOP=1 -c "REVOKE ALL ON DATABASE $restore FROM PUBLIC"
(cd "$work"; sha256sum -c pre.sha256)
PGDATABASE="$restore" pg_restore --exit-on-error --single-transaction --no-owner --no-acl -d "$restore" < "$work/pre.dump"
old "$restore" -m django migrate --check
old "$restore" - <<'PY'
import django
django.setup()
from django.test import Client
from spike.models import Member,Notification,SupportTicket
from spike.membership import issue,register
admin=Member.objects.get(user__username='synthetic_rollback_admin')
assert SupportTicket.objects.filter(body='synthetic pre-upgrade sentinel').count()==1
assert not Member.objects.filter(user__username='synthetic_rollback_new').exists()
assert not Notification.objects.filter(kind='new_member').exists()
client=Client()
assert client.post('/login/',{'username':'synthetic_rollback_admin','password':'Synthetic-Rollback!493'}).status_code==302
assert client.get('/inbox/').status_code==200
assert client.get('/operations/audit/').status_code==200
candidate=register(issue(admin.pk,1),'synthetic_rollback_legacy','Synthetic-Legacy!493')
assert not candidate.active
PY
[[ "$(psql -X -qAt -d "$source" -c "SELECT count(*) FROM auth_user WHERE username='synthetic_rollback_new'")" == 1 ]]
echo 'MVP_ROLLBACK_SNAPSHOT_PASS exact_old_code=1 isolated_restore=1 old_login=1 old_invite=1 upgraded_source_preserved=1'
