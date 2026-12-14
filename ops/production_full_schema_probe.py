"""End-to-end ORM/HTTP smoke on disposable, migrated PostgreSQL only."""
import os
if (os.environ.get('GITHUB_ACTIONS') != 'true'
        or os.environ.get('AMHH_PRODUCTION_LAB') != 'synthetic-only'
        or os.environ.get('DJANGO_SETTINGS_MODULE') != 'spike.production_lab_settings'
        or os.environ.get('PGUSER') != 'amhh_app'):
    raise SystemExit('DISPOSABLE_CI_ONLY')

import django
django.setup()
from datetime import timedelta
from urllib.parse import urlencode
from django.contrib.auth import get_user_model
from django.db import connection, DatabaseError, transaction
from django.test import Client
from django.utils import timezone
from spike.models import Member, SupportTicket, Notification, WorkerHeartbeat, AdminAction
from spike.membership import issue
from spike.worker import run_tick

password='Synthetic-runtime!493'
with connection.cursor() as cur:
    cur.execute("SELECT current_database(),current_user,session_user")
    assert cur.fetchone()==('amhh','amhh_app','amhh_app')
    cur.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname='amhh_migrate'")
    assert cur.fetchone()==(False,)
for sql in ("CREATE TABLE runtime_forbidden (id integer)", "DELETE FROM django_migrations WHERE false"):
    try:
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(sql)
    except DatabaseError as exc:
        assert getattr(exc.__cause__,'sqlstate',None)=='42501', 'unexpected SQL failure'
    else:
        raise AssertionError('unsafe runtime write allowed')
legacy=SupportTicket.objects.get(body='synthetic legacy feedback')
assert legacy.status=='closed' and legacy.final_reply=='' and legacy.replied_at is None

U=get_user_model()
rep=Member.objects.create(user=U.objects.create_user(username='synthetic_full_rep',password=password),unit=1,active=True,role='unit_representative')
admin=Member.objects.create(user=U.objects.create_user(username='synthetic_full_admin',password=password),unit=1,active=True,role='central_admin',support_until=timezone.now()+timedelta(hours=1))
token=issue(rep.pk,1)

def post(client,path,data):
    data=dict(data,csrfmiddlewaretoken=client.cookies['csrftoken'].value)
    return client.post(path,urlencode(data),content_type='application/x-www-form-urlencoded',HTTP_ORIGIN='http://testserver')

candidate=Client(enforce_csrf_checks=True)
assert candidate.get('/signup/').status_code==200
response=post(candidate,'/signup/',{'token':token,'username':'synthetic_full_candidate','password1':password,'password2':password})
assert response.status_code==200, response.status_code
member=Member.objects.get(user__username='synthetic_full_candidate')
assert not member.active
assert candidate.get('/login/').status_code==200
assert post(candidate,'/login/',{'username':'synthetic_full_candidate','password':password}).status_code==302
assert candidate.get('/').status_code==404
rep_client=Client(enforce_csrf_checks=True)
rep_client.force_login(rep.user)
assert rep_client.get('/membership/').status_code==200
assert post(rep_client,f'/membership/{member.pk}/decision/',{'decision':'approve'}).status_code==302
assert candidate.get('/').status_code==200
from uuid import uuid4
from django.test import override_settings
with override_settings(REQUIRE_FEEDBACK_NONCE=True):
    assert candidate.get('/support/').status_code==200
    payload={'category':'suggestion','body':'synthetic full schema feedback','nonce':str(uuid4())}
    assert post(candidate,'/support/',payload).status_code==302
    assert b'feedback-receipt' in candidate.get('/support/').content
    assert post(candidate,'/support/',payload).status_code==302
    assert b'feedback-receipt' in candidate.get('/support/').content
    conflict=post(candidate,'/support/',dict(payload,body='changed synthetic full schema feedback'))
    assert conflict.status_code==200
    assert 'Эта отправка уже использована'.encode() in conflict.content
ticket=SupportTicket.objects.get(author=member)
connection.close()
result=run_tick()
assert result['errors']==0 and result['routed']==1, result
assert WorkerHeartbeat.objects.filter(name='outbox').exists()
ticket.refresh_from_db()
assert ticket.assignee_id==admin.pk
operator=Client(enforce_csrf_checks=True)
operator.force_login(admin.user)
assert operator.get(f'/support/?ticket={ticket.pk}').status_code==200
path=f'/community/action/reply_close/{ticket.pk}/'
assert post(operator,path,{'reply':'synthetic full schema answer'}).status_code==302
assert post(operator,path,{'reply':'synthetic full schema answer'}).status_code==302
ticket.refresh_from_db()
assert ticket.status=='closed' and ticket.final_reply=='synthetic full schema answer'
assert AdminAction.objects.filter(action='ticket_closed',object_id=ticket.pk).count()==1
notice=Notification.objects.get(member=member,kind='ticket_reply',object_id=ticket.pk)
assert candidate.get('/inbox/').status_code==200
assert post(candidate,f'/inbox/{notice.pk}/open/',{}).status_code==302
notice.refresh_from_db()
assert notice.read_at is not None
assert b'synthetic full schema answer' in candidate.get(f'/support/?ticket={ticket.pk}').content
assert rep_client.get(f'/support/?ticket={ticket.pk}').status_code==404
connection.close()
print('PROD_FULL_SCHEMA_PASS restricted_migration/populated_upgrade/runtime/registration/feedback/replay/worker/notice/scope')
