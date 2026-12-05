"""CI-only synthetic restore verification. No production credentials or data."""
import os
import sys
import re
import hashlib
import json
from datetime import timedelta
import django
django.setup()
from django.apps import apps
from django.contrib.auth import get_user_model, authenticate
from django.db import connection
from django.utils import timezone
from .models import Member,Listing,Agreement,OutboxEvent,EventReceipt,Message,Review,Notification,SupportTicket
from .services import apply,accept,confirm
from .conversations import send,review,thread
from .community import propose,vote,report,thank
from .worker import run_tick
from uuid import UUID

def guard():
    if os.getenv('GITHUB_ACTIONS')!='true' or not re.fullmatch(r'amhh_drill_(source|target)_[0-9]+_[0-9]+',connection.settings_dict['NAME']):
        raise RuntimeError('disposable CI database required')

def seed():
    if Member.objects.exists(): raise RuntimeError('empty source required')
    U=get_user_model()
    a=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_restore_a',password='Synthetic-restore-only!493'))
    b=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_restore_b',password='Synthetic-restore-only!493'))
    admin=Member.objects.create(active=True,unit=1,role='central_admin',support_until=timezone.now()+timedelta(hours=1))
    listing=Listing.objects.create(owner=a,title='Synthetic restoration',description='Terms',expires_at=timezone.now()+timedelta(days=30))
    agreement=accept(apply(listing.pk,b.pk).pk,a.pk)
    send(agreement.pk,a.pk,UUID(int=1),'Synthetic message')
    confirm(agreement.pk,a.pk,1);confirm(agreement.pk,b.pk,1)
    review(agreement.pk,a.pk,5,'Synthetic review')
    review(agreement.pk,b.pk,4,'Synthetic reciprocal review')
    thank(a.pk,agreement.pk)
    idea=propose(a.pk,'Synthetic initiative','Terms')
    vote(b.pk,idea.pk)
    report(b.pk,'technical','Synthetic support')
    run_tick()
    # Persist a second event in flight; prove recovery after restore without duplicating receipt.
    from .outbox import claim
    event=OutboxEvent.objects.create(key='restore-in-flight',kind='agreement.completed')
    claim(timezone.now()-timedelta(minutes=5),seconds=1)
    event.refresh_from_db()
    assert event.status=='processing'

def fingerprint():
    # Entire set of ordinary public-schema tables, including M2M/auth/migrations;
    # canonical jsonb rows ordered by their JSON representation. No raw content in logs.
    with connection.cursor() as cur:
        cur.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")
        tables=[row[0] for row in cur.fetchall()]
        for table in tables:
            quoted=connection.ops.quote_name(table)
            cur.execute(f"SELECT to_jsonb(t)::text FROM {quoted} t ORDER BY to_jsonb(t)::text")
            h=hashlib.sha256()
            count=0
            for (row,) in cur:
                h.update(row.encode()+b'\n')
                count+=1
            print(f'{table} {count} {h.hexdigest()}')

def verify():
    a=Member.objects.get(user__username='synthetic_restore_a')
    b=Member.objects.get(user__username='synthetic_restore_b')
    assert authenticate(username='synthetic_restore_a',password='Synthetic-restore-only!493').pk==a.user_id
    agreement=Agreement.objects.get()
    assert agreement.status=='completed'
    assert len(thread(agreement.pk,b.pk)['reviews'])==2
    assert Message.objects.count()==1 and Notification.objects.count()==5
    assert SupportTicket.objects.get().assignee_id is not None
    assert EventReceipt.objects.count()==1
    old=OutboxEvent.objects.get(key='restore-in-flight').token
    run_tick()
    run_tick()
    event=OutboxEvent.objects.get(key='restore-in-flight')
    assert event.token>old and event.status=='done'
    assert EventReceipt.objects.count()==2
    # Sequence and foreign key viability after restore.
    new=Listing.objects.create(owner=a,title='After restore',expires_at=timezone.now()+timedelta(days=1))
    assert new.pk>1 and Listing.objects.count()==2
    print('RESTORED_AUTH_RELATIONS_RECEIPTS_SEQUENCES_PASS')

def backlog():
    from .models import WorkerHeartbeat
    now=timezone.now()
    # Exercise count threshold, stale heartbeat and already assigned overdue support.
    OutboxEvent.objects.bulk_create([OutboxEvent(key=f'backlog-{i}',kind='agreement.completed') for i in range(101)])
    WorkerHeartbeat.objects.filter(name='outbox').update(last_tick=now-timedelta(minutes=10))
    SupportTicket.objects.filter(status='open').update(created_at=now-timedelta(days=2))

if __name__=='__main__':
    guard()
    {'seed':seed,'fingerprint':fingerprint,'verify':verify,'backlog':backlog}[sys.argv[1]]()
