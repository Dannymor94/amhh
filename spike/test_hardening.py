from datetime import timedelta
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .account import publish,workspace
from .models import Member,Listing,Agreement,MarketSnapshot,MarketSubscription,RecurringNeed,Skill
from .services import apply,accept,decide_application,Rejected
from .worker import health,run_tick
from .opportunity_map import skill_map

class MarketHardeningTests(TransactionTestCase):
    def setUp(self):
        self.a=Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_harden_a'))
        self.b=Member.objects.create(active=True,unit=2)
        self.c=Member.objects.create(active=True,unit=3)
    def data(self,**extra):
        return {'kind':'freelance','intent':'seek_service','title':'Synthetic order','description':'Conditions','capacity':1,'skills':['python']}|extra
    def test_http_publish_nonce_and_conflict(self):
        self.client.force_login(self.a.user)
        payload={'kind':'freelance','intent':'seek_service','title':'Synthetic','description':'Conditions','capacity':1,'publish_nonce':uuid4()}
        first=self.client.post('/listings/new/',payload)
        self.assertEqual(first.status_code,302)
        second=self.client.post('/listings/new/',payload)
        self.assertEqual((second.status_code,second.url),(302,first.url))
        self.assertEqual(Listing.objects.count(),1)
        self.assertEqual(self.client.post('/listings/new/',payload|{'title':'Changed'}).status_code,200)
        self.assertEqual(self.client.post('/listings/new/',{k:v for k,v in payload.items() if k!='publish_nonce'}).status_code,200)
        self.assertEqual(Listing.objects.count(),1)
        # Nonce uniqueness scoped to the author; another participant can use the same value.
        data=self.data(publish_nonce=payload['publish_nonce'])
        self.assertNotEqual(publish(self.b.pk,data).owner_id,self.a.pk)
    def test_reciprocal_guard_does_not_block_independent_same_direction(self):
        a,b=self.a,self.b
        x=publish(a.pk,self.data())
        y=publish(b.pk,self.data(intent='offer_service'))
        g=accept(apply(x.pk,b.pk).pk,a.pk)
        pending=apply(y.pk,a.pk)
        self.assertTrue(workspace(b.pk)['incoming'][0]['reverse_open'])
        with self.assertRaises(Rejected):accept(pending.pk,b.pk)
        another=publish(a.pk,self.data(title='Another distinct order'))
        self.assertNotEqual(accept(apply(another.pk,b.pk).pk,a.pk).pk,g.pk)
        self.assertEqual(Agreement.objects.count(),2)
    def test_full_workspace_hides_accept_and_withdraw_after_revocation(self):
        row=publish(self.a.pk,self.data())
        first=apply(row.pk,self.b.pk); second=apply(row.pk,self.c.pk)
        accept(first.pk,self.a.pk)
        item=next(x for x in workspace(self.a.pk)['incoming'] if x['id']==second.pk)
        self.assertFalse(item['available'])
        self.client.force_login(self.a.user)
        self.assertNotContains(self.client.get('/me/'),'Принять отклик')
        self.assertContains(self.client.get('/me/'),'Принятие недоступно')
        self.a.active=False;self.a.save(update_fields=['active'])
        self.assertEqual(decide_application(second.pk,self.c.pk,'withdraw').status,'withdrawn')
    def test_skill_validation_and_replay_normalization(self):
        nonce=uuid4()
        row=publish(self.a.pk,self.data(publish_nonce=nonce,skills=['Python',' python ']))
        self.assertEqual(publish(self.a.pk,self.data(publish_nonce=nonce,skills=['python'])).pk,row.pk)
        with self.assertRaises(Rejected):publish(self.a.pk,self.data(skills=['x']*21))
        with self.assertRaises(Rejected):publish(self.a.pk,self.data(skills='python'))
    def test_market_backlog_and_stale_snapshot(self):
        now=timezone.now()
        run_tick(clock=lambda:now)
        self.assertFalse(health(now)['attention'])
        skill=Skill.objects.create(name='python')
        MarketSubscription.objects.create(member=self.a,skill=skill,intent='hire',next_scan_at=now-timedelta(hours=1))
        row=publish(self.a.pk,self.data())
        RecurringNeed.objects.create(listing=row,interval_days=7,next_due=now-timedelta(hours=2))
        MarketSnapshot.objects.filter(pk=1).update(as_of=(now-timedelta(days=3)).date(),markets=[{'name':'synthetic old'}])
        state=health(now)
        self.assertTrue(state['attention'])
        self.assertEqual((state['watch_overdue'],state['repeat_overdue'],state['snapshot_stale']),(1,1,True))
        self.assertTrue(skill_map(self.a.pk)['stale'])
        self.assertEqual(skill_map(self.a.pk)['rows'],[])
        run_tick(clock=lambda:now)
        self.assertFalse(health(now)['attention'])

    def test_publication_limit_cannot_be_bypassed_by_renew_or_initiative(self):
        from unittest.mock import patch
        from .lifecycle import transition
        from .community import propose,publish_task
        self.a.role='central_admin';self.a.save(update_fields=['role'])
        old=publish(self.a.pk,self.data())
        transition(self.a.pk,old.pk,0,'archive')
        active=publish(self.a.pk,self.data(title='Current'))
        initiative=propose(self.b.pk,'Synthetic development task','Details')
        with patch('spike.services.MAX_ACTIVE_LISTINGS',1):
            with self.assertRaises(Rejected): publish(self.a.pk,self.data(title='Third'))
            with self.assertRaises(Rejected): transition(self.a.pk,old.pk,1,'renew')
            with self.assertRaises(Rejected): publish_task(self.a.pk,initiative.pk,'Reason')
            self.assertEqual(transition(self.a.pk,active.pk,0,'renew').status,'active')
            transition(self.a.pk,active.pk,1,'archive')
            self.assertEqual(publish_task(self.a.pk,initiative.pk,'Reason').owner_id,self.a.pk)
        self.assertEqual(Listing.objects.filter(owner=self.a,status='active').count(),1)
