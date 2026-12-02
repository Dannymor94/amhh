"""Focused PostgreSQL evidence, not production availability tests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from queue import Queue
import subprocess
import sys
from time import monotonic, sleep

from django.db import connection, connections, transaction
from django.test import TransactionTestCase, Client
from django.contrib.auth import get_user_model
from django.utils import timezone
from .models import Member, Listing, OutboxEvent, EventReceipt, Confirmation
from .services import apply, accept, confirm, revoke_member, read_agreement, Rejected

class RevocationRaceTests(TransactionTestCase):
    def setUp(self):
        self.owner=Member.objects.create(active=True,unit=1)
        self.worker=Member.objects.create(active=True,unit=2)
        self.rep=Member.objects.create(active=True,unit=2,role='unit_representative')
        listing=Listing.objects.create(owner=self.owner,expires_at=timezone.now()+timedelta(days=1))
        self.agreement=accept(apply(listing.pk,self.worker.pk).pk,self.owner.pk)
        confirm(self.agreement.pk,self.owner.pk,1)

    def contender(self, started, operation):
        try:
            with connections['default'].cursor() as cur:
                cur.execute("SET lock_timeout = '10s'")
                cur.execute("SELECT pg_backend_pid()")
                started.put(cur.fetchone()[0])
            try:
                operation()
                return 'ok'
            except Rejected:
                return 'denied'
        finally:
            connections.close_all()

    def assert_blocked(self, pid):
        deadline=monotonic()+5
        with connection.cursor() as cur:
            cur.execute("SELECT pg_backend_pid()")
            blocker=cur.fetchone()[0]
            while monotonic()<deadline:
                cur.execute("SELECT pg_blocking_pids(%s)",[pid])
                if blocker in cur.fetchone()[0]:
                    return
                sleep(0.02)
        self.fail('expected a real PostgreSQL lock wait')

    def test_revoke_first_blocks_confirmation_until_denied(self):
        started=Queue()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                revoke_member(self.rep.pk,self.worker.pk)
                future=pool.submit(self.contender,started,lambda:confirm(self.agreement.pk,self.worker.pk,1))
                self.assert_blocked(started.get(timeout=5))
            self.assertEqual(future.result(timeout=12),'denied')
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status,'active')
        self.assertEqual(Confirmation.objects.count(),1)
        self.assertEqual(OutboxEvent.objects.count(),0)

    def test_confirmation_first_is_preserved_when_revocation_follows(self):
        started=Queue()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                confirm(self.agreement.pk,self.worker.pk,1)
                future=pool.submit(self.contender,started,lambda:revoke_member(self.rep.pk,self.worker.pk))
                self.assert_blocked(started.get(timeout=5))
            self.assertEqual(future.result(timeout=12),'ok')
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status,'completed')
        self.assertEqual(OutboxEvent.objects.count(),1)
        with self.assertRaises(Rejected):
            read_agreement(self.agreement.pk,self.worker.pk)

class ProcessRecoveryTest(TransactionTestCase):
    def test_process_crash_after_claim_then_restart(self):
        event=OutboxEvent.objects.create(key='process-crash',kind='agreement.completed')
        cfg=connection.settings_dict
        # The child may touch only the isolated Django test database.
        self.assertTrue(str(cfg['NAME']).startswith('test_'))
        env=dict(os.environ,DJANGO_SETTINGS_MODULE='spike.settings',PGDATABASE=str(cfg['NAME']),
                 PGHOST=str(cfg['HOST']),PGPORT=str(cfg['PORT']),PGUSER=str(cfg['USER']),PGPASSWORD=str(cfg['PASSWORD']))
        code="import django, os; django.setup(); from spike.outbox import claim; from django.utils import timezone; assert claim(timezone.now(), seconds=1); os._exit(17)"
        crashed=subprocess.run([sys.executable,'-c',code],env=env,capture_output=True,text=True,timeout=20)
        self.assertEqual(crashed.returncode,17,crashed.stderr)
        event.refresh_from_db()
        self.assertEqual(event.status,'processing')
        self.assertEqual(event.token,1)
        sleep(max(0,(event.lease_until-timezone.now()).total_seconds())+0.05)
        for _ in range(2):
            resumed=subprocess.run([sys.executable,'-m','django','automation_tick','--settings=spike.settings'],
                                   env=env,capture_output=True,text=True,timeout=20)
            self.assertEqual(resumed.returncode,0,resumed.stderr)
        event.refresh_from_db()
        self.assertEqual(event.status,'done')
        self.assertEqual(event.token,2)
        self.assertEqual(EventReceipt.objects.filter(event=event).count(),1)

class CsrfHappyPath(TransactionTestCase):
    def test_session_and_real_csrf_header(self):
        user=get_user_model().objects.create_user(username='synthetic_web')
        actor=Member.objects.create(active=True,unit=1,user=user)
        other=Member.objects.create(active=True,unit=2)
        listing=Listing.objects.create(owner=actor,expires_at=timezone.now()+timedelta(days=1))
        agreement=accept(apply(listing.pk,other.pk).pk,actor.pk)
        c=Client(enforce_csrf_checks=True)
        c.force_login(user)
        url=f'/agreements/{agreement.pk}/'
        self.assertEqual(c.get(url).status_code,200)
        token=c.cookies['csrftoken'].value
        response=c.post(url+'confirm/',{'revision':1},content_type='application/json',HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['status'],'active')
