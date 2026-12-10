from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db import IntegrityError,transaction
from django.test import Client,TransactionTestCase
from django.utils import timezone
from . import models as m
from .membership import issue,register,decide,pending
from .privacy import change_request,acknowledge
from .privacy_minimize import _minimize
from .services import Rejected,apply,accept
from .market_auto import subscribe,set_repeat
from .notifications import notify

class MinimizeTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.admin=m.Member.objects.create(active=True,unit=1,role='central_admin',user=U.objects.create_user(username='synthetic_privacy_admin'))
        self.a=register(issue(self.admin.pk,2),'synthetic_privacy_candidate','Cobalt!River7-921')
        decide(self.admin.pk,self.a.pk,True)
        self.a.refresh_from_db()
        self.b=m.Member.objects.create(active=True,unit=3,user=U.objects.create_user(username='synthetic_privacy_other'))
        self.request=change_request(self.a.user_id,'request')
        acknowledge(self.admin.pk,self.request.pk)
    def personal(self):
        now=timezone.now()
        unique=m.Skill.objects.create(name='synthetic-unique-skill')
        shared=m.Skill.objects.create(name='synthetic-shared-skill')
        p=m.Profile.objects.create(member=self.a,headline='PRIVATE-HEADLINE',summary='PRIVATE-SUMMARY',discoverable=True,open_until=now+timedelta(days=2))
        p.skills.add(unique,shared)
        other=m.Profile.objects.create(member=self.b,headline='OTHER-HEADLINE',discoverable=True)
        other.skills.add(shared)
        listing=m.Listing.objects.create(owner=self.a,kind='work',intent='seek_job',title='PRIVATE-LISTING',description='PRIVATE-DESCRIPTION',expires_at=now+timedelta(days=2))
        listing.skills.add(unique)
        unrelated=m.Listing.objects.create(owner=self.b,expires_at=now+timedelta(days=2))
        subscribe(self.a.pk,'hire',unique.name)
        set_repeat(self.a.pk,listing.pk,0,7)
        m.RecoveryCode.objects.create(member=self.a,digest='a'*64)
        notify(self.a.pk,'market_match',unrelated.pk,'personal')
        notify(self.b.pk,'market_match',listing.pk,'derived')
        notify(self.b.pk,'market_match',unrelated.pk,'unrelated')
        m.MarketSnapshot.objects.create(pk=1,as_of=now.date(),markets=[{'name':'PRIVATE-SNAPSHOT'}],profiles=[{'name':'PRIVATE-PROFILE'}])
        c1=Client();c1.force_login(self.a.user)
        c2=Client();c2.force_login(self.a.user)
        c3=Client();c3.force_login(self.b.user)
        return unique,shared,listing,unrelated,c1,c2,c3

    def test_minimizes_private_records_and_preserves_unrelated_data(self):
        unique,shared,listing,unrelated,c1,c2,c3=self.personal()
        user_id=self.a.user_id
        plan=_minimize(self.request.pk)
        self.assertEqual(plan['status'],'ready')
        self.assertEqual(plan['counts']['sessions'],2)
        self.assertTrue(m.Listing.objects.filter(pk=listing.pk).exists())
        self.assertNotIn('PRIVATE',str(plan))
        result=_minimize(self.request.pk,plan['confirmation'])
        self.assertEqual(result['status'],'minimized')
        self.assertFalse(result['full_erasure'])
        self.assertFalse(result['backup_erasure'])
        self.a.refresh_from_db()
        self.assertFalse(self.a.active)
        self.assertIsNone(self.a.user_id)
        self.assertEqual(self.a.unit,0)
        self.assertIsNotNone(self.a.minimized_at)
        self.assertFalse(get_user_model().objects.filter(pk=user_id).exists())
        self.assertFalse(m.Profile.objects.filter(member=self.a).exists())
        self.assertFalse(m.Listing.objects.filter(pk=listing.pk).exists())
        self.assertFalse(m.MarketSubscription.objects.filter(member=self.a).exists())
        self.assertFalse(m.RecurringNeed.objects.filter(listing_id=listing.pk).exists())
        self.assertFalse(m.RecoveryCode.objects.filter(member=self.a).exists())
        self.assertFalse(m.Skill.objects.filter(pk=unique.pk).exists())
        self.assertTrue(m.Skill.objects.filter(pk=shared.pk).exists())
        self.assertTrue(m.Listing.objects.filter(pk=unrelated.pk).exists())
        self.assertEqual(list(m.Notification.objects.values_list('key',flat=True)),['unrelated'])
        self.assertFalse(Session.objects.filter(pk__in=[c1.cookies['sessionid'].value,c2.cookies['sessionid'].value]).exists())
        self.assertTrue(Session.objects.filter(pk=c3.cookies['sessionid'].value).exists())
        self.assertEqual(c1.get('/me/').status_code,404)
        self.assertEqual(c3.get('/me/').status_code,200)
        snap=m.MarketSnapshot.objects.get()
        self.assertEqual((snap.markets,snap.profiles),([],[]))
        self.assertTrue(snap.markets_suppressed and snap.profiles_suppressed)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status,'minimized')
        self.assertTrue(m.Invitation.objects.filter(used_by=self.a).exists())
        self.assertTrue(m.MembershipDecision.objects.filter(member=self.a).exists())
        self.assertTrue(m.AdminAction.objects.filter(action='privacy_minimized',object_id=self.request.pk).exists())
        self.assertNotIn(self.a.pk,[row['id'] for row in pending(self.admin.pk)])
        with self.assertRaises(Rejected): decide(self.admin.pk,self.a.pk,True)
        with self.assertRaises(Rejected): _minimize(self.request.pk,plan['confirmation'])
        with self.assertRaises(IntegrityError):
            with transaction.atomic(): m.Member.objects.filter(pk=self.a.pk).update(active=True)

    def test_avatar_minimization_inventory_and_revision(self):
        from .avatars import change,SIZE
        from base64 import urlsafe_b64encode
        pixels=urlsafe_b64encode(bytes([1,2,3])*(SIZE*SIZE)).decode()
        change(self.a.pk,'person','','save',pixels)
        change(self.b.pk,'person','','save',pixels)
        plan=_minimize(self.request.pk)
        self.assertEqual(plan['counts']['avatars'],1)
        old=m.Avatar.objects.get(member=self.a,kind='person')
        change(self.a.pk,'person',str(old.version),'save',pixels)
        with self.assertRaises(Rejected): _minimize(self.request.pk,plan['confirmation'])
        plan=_minimize(self.request.pk)
        self.assertEqual(_minimize(self.request.pk,plan['confirmation'])['status'],'minimized')
        self.assertFalse(m.Avatar.objects.filter(member=self.a).exists())
        self.assertTrue(m.Avatar.objects.filter(member=self.b).exists())

    def test_shared_contract_blocks_without_mutation(self):
        listing=m.Listing.objects.create(owner=self.b,expires_at=timezone.now()+timedelta(days=2))
        agreement=accept(apply(listing.pk,self.a.pk).pk,self.b.pk)
        p=m.Profile.objects.create(member=self.a,headline='PRIVATE')
        plan=_minimize(self.request.pk)
        self.assertEqual(plan['status'],'blocked')
        self.assertIn('application.member',plan['blockers'])
        self.assertNotIn('confirmation',plan)
        with self.assertRaises(Rejected): _minimize(self.request.pk,'wrong')
        self.assertTrue(m.Profile.objects.filter(pk=p.pk).exists())
        agreement.refresh_from_db()
        self.assertEqual(agreement.status,'active')
        self.a.refresh_from_db()
        self.assertTrue(self.a.active)

    def test_stale_plan_and_atomic_rollback(self):
        self.personal()
        plan=_minimize(self.request.pk)
        notify(self.a.pk,'market_match',1,'new')
        with self.assertRaises(Rejected): _minimize(self.request.pk,plan['confirmation'])
        plan=_minimize(self.request.pk)
        with patch('spike.opportunity_map.suppress_snapshot',side_effect=RuntimeError('synthetic failure')):
            with self.assertRaises(RuntimeError): _minimize(self.request.pk,plan['confirmation'])
        self.a.refresh_from_db()
        self.request.refresh_from_db()
        self.assertTrue(self.a.active and self.a.user_id)
        self.assertEqual(self.request.status,'acknowledged')
        self.assertTrue(m.Profile.objects.filter(member=self.a).exists())
        self.assertFalse(m.AdminAction.objects.filter(action='privacy_minimized').exists())
        change_request(self.a.user_id,'cancel',self.request.pk)
        with self.assertRaises(Rejected): _minimize(self.request.pk,plan['confirmation'])

    def test_schema_review_and_inactive_reviewer_block(self):
        with patch('spike.privacy_minimize.MODELS',set()):
            with self.assertRaises(Rejected): _minimize(self.request.pk)
        self.admin.active=False
        self.admin.save(update_fields=['active'])
        with self.assertRaises(Rejected): _minimize(self.request.pk)
