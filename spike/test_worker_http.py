import json
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TransactionTestCase
from django.utils import timezone
from .models import Member, Listing, OutboxEvent, EventReceipt, RecoveryAction
from .services import apply, accept, revoke_member, retry_failed, Rejected
from .outbox import MAX_ATTEMPTS, claim
from .worker import run_tick, health

class WorkerTests(TransactionTestCase):
    def setUp(self):
        self.now=timezone.now()
        self.event=OutboxEvent.objects.create(key='first',kind='agreement.completed')
    def test_tick_drains_bounded_and_restart_no_duplicate(self):
        OutboxEvent.objects.create(key='second',kind='agreement.completed')
        self.assertEqual(run_tick(limit=1,clock=lambda:self.now)['processed'],1)
        self.assertEqual(run_tick(limit=1,clock=lambda:self.now)['processed'],1)
        self.assertEqual(run_tick(clock=lambda:self.now)['processed'],0)
        self.assertEqual(EventReceipt.objects.count(),2)
        self.assertFalse(health(self.now)['attention'])
        self.assertTrue(health(self.now+timedelta(seconds=121))['stale'])
    def test_worker_failure_and_backoff(self):
        def broken(*args, **kwargs):
            raise RuntimeError('private synthetic text')
        self.assertEqual(run_tick(clock=lambda:self.now,handler=broken)['errors'],1)
        self.event.refresh_from_db()
        self.assertEqual(self.event.error_code,'transient')
        self.assertEqual(run_tick(clock=lambda:self.now)['processed'],0)
        self.assertEqual(run_tick(clock=lambda:self.now+timedelta(seconds=3))['processed'],1)
    def test_expired_final_claim_and_controlled_recovery(self):
        self.event.attempts=MAX_ATTEMPTS-1
        self.event.save()
        _,old=claim(self.now,seconds=1)
        later=self.now+timedelta(seconds=2)
        run_tick(clock=lambda:later)
        self.assertTrue(health(later)['attention'])
        admin=Member.objects.create(active=True,unit=1,role='central_admin')
        outsider=Member.objects.create(active=True,unit=2)
        with self.assertRaises(Rejected): retry_failed(self.event.pk,outsider.pk,old)
        retry_failed(self.event.pk,admin.pk,old)
        with self.assertRaises(Rejected): retry_failed(self.event.pk,admin.pk,old)
        self.assertEqual(RecoveryAction.objects.count(),1)
        self.assertEqual(run_tick(clock=lambda:later)['processed'],1)
        self.event.refresh_from_db()
        self.assertGreater(self.event.token,old)
    def test_scheduler_skips_missed_ticks_and_command(self):
        member=Member.objects.create(active=True,unit=1)
        Listing.objects.create(owner=member,expires_at=self.now-timedelta(days=90))
        out=StringIO()
        call_command('automation_tick',stdout=out)
        self.assertEqual(json.loads(out.getvalue())['archived'],1)
        out=StringIO()
        call_command('automation_tick',stdout=out)
        self.assertEqual(json.loads(out.getvalue())['archived'],0)
        self.assertEqual(OutboxEvent.objects.count(),1)

    def test_optional_analytics_failure_does_not_block_core_and_recovers(self):
        from .models import MarketSnapshot,MarketWeek,WorkerHeartbeat
        from django.db import OperationalError
        from .community import report
        from .rules import availability
        a=Member.objects.create(active=True,unit=1,role='central_admin')
        b=Member.objects.create(active=True,unit=1)
        availability(a.pk,True)
        ticket=report(b.pk,'technical','Synthetic')
        def broken(now):
            MarketSnapshot.objects.update_or_create(pk=1,defaults={'as_of':now.date(),'markets':[],'profiles':[]})
            raise OperationalError('private synthetic calculation')
        with patch('spike.opportunity_map.refresh_market_snapshot',side_effect=broken) as m:
            result=run_tick(clock=lambda:self.now)
            self.assertEqual(result['processed'],1)
            ticket.refresh_from_db()
            self.assertEqual(ticket.assignee_id,a.pk)
            self.assertFalse(MarketSnapshot.objects.exists())
            self.assertTrue(MarketWeek.objects.exists())
            self.assertEqual(health(self.now)['analytics_errors'],1)
            self.assertTrue(health(self.now)['attention'])
            run_tick(clock=lambda:self.now+timedelta(seconds=30))
            self.assertEqual(m.call_count,1)
        later=self.now+timedelta(seconds=61)
        run_tick(clock=lambda:later)
        self.assertEqual(health(later)['analytics_errors'],0)
        self.assertTrue(MarketSnapshot.objects.exists())
        self.assertEqual(EventReceipt.objects.count(),1)

    def test_weekly_failure_is_independent_of_daily_map(self):
        from .models import MarketSnapshot,MarketWeek
        with patch('spike.metrics.refresh',side_effect=RuntimeError('private')):
            self.assertEqual(run_tick(clock=lambda:self.now)['processed'],1)
        self.assertTrue(MarketSnapshot.objects.exists())
        self.assertFalse(MarketWeek.objects.exists())
        self.assertEqual(health(self.now)['analytics_errors'],1)
        run_tick(clock=lambda:self.now+timedelta(seconds=61))
        self.assertTrue(MarketWeek.objects.exists())
        self.assertEqual(health(self.now+timedelta(seconds=61))['analytics_errors'],0)

class HttpTests(TransactionTestCase):
    def setUp(self):
        User=get_user_model()
        self.owner_user=User.objects.create_user(username='synthetic_owner')
        self.worker_user=User.objects.create_user(username='synthetic_worker')
        self.other_user=User.objects.create_user(username='synthetic_other')
        self.owner=Member.objects.create(active=True,unit=1,user=self.owner_user)
        self.worker=Member.objects.create(active=True,unit=2,user=self.worker_user)
        self.other=Member.objects.create(active=True,unit=3,user=self.other_user)
        self.rep=Member.objects.create(active=True,unit=2,role='unit_representative')
        listing=Listing.objects.create(owner=self.owner,expires_at=timezone.now()+timedelta(days=1))
        self.agreement=accept(apply(listing.pk,self.worker.pk).pk,self.owner.pk)
        self.url=f'/agreements/{self.agreement.pk}/'
    def test_anonymous_outsider_missing_and_revoked(self):
        self.assertEqual(self.client.get(self.url).status_code,404)
        self.client.force_login(self.other_user)
        foreign=self.client.get(self.url)
        missing=self.client.get('/agreements/999999/')
        self.assertEqual((foreign.status_code,foreign.content),(missing.status_code,missing.content))
        self.assertEqual(foreign.status_code,404)
        self.client.force_login(self.worker_user)
        response=self.client.get(self.url)
        self.assertEqual(response.status_code,200)
        self.assertIn('no-store',response['Cache-Control'])
        revoke_member(self.rep.pk,self.worker.pk)
        self.assertEqual(self.client.get(self.url).status_code,404)
    def test_identity_from_session_and_csrf(self):
        self.client.force_login(self.other_user)
        self.assertEqual(self.client.post(self.url+'confirm/',{'revision':1},content_type='application/json').status_code,404)
        self.client.force_login(self.worker_user)
        self.assertEqual(self.client.post(self.url+'confirm/',{'revision':1,'actor':self.owner.pk},content_type='application/json').status_code,400)
        csrf=Client(enforce_csrf_checks=True)
        csrf.force_login(self.worker_user)
        self.assertEqual(csrf.post(self.url+'confirm/',{'revision':1},content_type='application/json').status_code,403)
        self.assertEqual(self.client.get(self.url+'confirm/').status_code,405)
        self.assertEqual(self.client.post(self.url+'confirm/',{'revision':1},content_type='application/json').status_code,200)
        self.client.force_login(self.owner_user)
        response=self.client.post(self.url+'confirm/',{'revision':1},content_type='application/json')
        self.assertEqual(response.json()['status'],'completed')
