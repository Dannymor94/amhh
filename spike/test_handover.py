from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from django.utils import timezone
from .models import Member,AdminHandover,SupportTicket,AdminAction
from .handover import propose,decide
from .services import Rejected

class HandoverTests(TransactionTestCase):
    password='Synthetic-Only!42River'
    def person(self,name,role='member'):
        return Member.objects.create(active=True,unit=1,role=role,user=get_user_model().objects.create_user(username='synthetic_handover_'+name,password=self.password))
    def setUp(self):
        self.a=self.person('a','central_admin')
        self.b=self.person('b')
        self.c=self.person('c')
    def test_explicit_two_party_transfer_preserves_sole_admin(self):
        with self.assertRaises(Rejected): propose(self.b.pk,self.c.pk,self.password)
        with self.assertRaises(Rejected): propose(self.a.pk,self.b.pk,'bad')
        row=propose(self.a.pk,self.b.pk,self.password)
        with self.assertRaises(Rejected): decide(self.c.pk,row.pk,'accept',self.password)
        with self.assertRaises(Rejected): decide(self.b.pk,row.pk,'accept','bad')
        self.client.force_login(self.b.user)
        other_session=Client();other_session.force_login(self.b.user)
        from .models import RecoveryCode
        RecoveryCode.objects.create(member=self.b,digest='a'*64)
        self.assertEqual(self.client.get('/operations/').status_code,404)
        self.assertContains(self.client.get('/membership/handover/'),'Принять полномочия')
        self.assertEqual(self.client.post('/membership/handover/',{'action':'accept','handover':row.pk,'password':self.password}).status_code,302)
        self.assertEqual(self.client.get('/operations/').status_code,200)
        self.assertEqual(other_session.get('/operations/').status_code,404)
        self.assertFalse(RecoveryCode.objects.filter(member=self.b).exists())
        self.a.refresh_from_db();self.b.refresh_from_db()
        self.assertEqual((self.a.role,self.b.role),('member','central_admin'))
        self.assertEqual(Member.objects.filter(active=True,role='central_admin').count(),1)
        self.assertFalse(self.b.user.is_staff or self.b.user.is_superuser)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.get('/operations/').status_code,404)
        with self.assertRaises(Rejected): decide(self.b.pk,row.pk,'accept',self.password)
        self.assertEqual(AdminAction.objects.filter(action='handover_accepted').count(),1)
    def test_duties_expiry_and_cancel(self):
        row=propose(self.a.pk,self.b.pk,self.password)
        ticket=SupportTicket.objects.create(author=self.c,assignee=self.a,category='support',body='Synthetic')
        with self.assertRaises(Rejected): decide(self.b.pk,row.pk,'accept',self.password)
        ticket.status='closed';ticket.save()
        AdminHandover.objects.filter(pk=row.pk).update(expires_at=timezone.now()-timedelta(seconds=1))
        with self.assertRaises(Rejected): decide(self.b.pk,row.pk,'accept',self.password)
        row2=propose(self.a.pk,self.b.pk,self.password)
        self.assertNotEqual(row2.pk,row.pk)
        with self.assertRaises(Rejected): propose(self.a.pk,self.c.pk,self.password)
        self.assertEqual(decide(self.a.pk,row2.pk,'cancel',self.password).status,'cancelled')
        self.a.refresh_from_db()
        self.assertEqual(self.a.role,'central_admin')

    def test_source_password_change_invalidates_offer(self):
        row=propose(self.a.pk,self.b.pk,self.password)
        new='Synthetic-New!55Forest'
        self.a.user.set_password(new)
        self.a.user.save(update_fields=['password'])
        with self.assertRaises(Rejected): decide(self.b.pk,row.pk,'accept',self.password)
        self.a.refresh_from_db();self.b.refresh_from_db()
        self.assertEqual((self.a.role,self.b.role),('central_admin','member'))
        replacement=propose(self.a.pk,self.b.pk,new)
        self.assertNotEqual(row.pk,replacement.pk)
        row.refresh_from_db()
        self.assertEqual(row.status,'expired')
        self.assertEqual(decide(self.b.pk,replacement.pk,'accept',self.password).status,'accepted')


    def test_pending_budget_blocks_proposal_and_acceptance(self):
        from .budget import propose as budget_propose,decide as budget_decide
        period=timezone.localdate().replace(day=1)
        data={'infrastructure':100,'support':0,'development':0,'other':0,'expected_donations':0}
        plan=budget_propose(self.a.pk,period,0,data)
        with self.assertRaises(Rejected): propose(self.a.pk,self.b.pk,self.password)
        budget_decide(self.a.pk,plan.pk,'withdraw','Synthetic withdrawal')
        offer=propose(self.a.pk,self.b.pk,self.password)
        plan=budget_propose(self.a.pk,period,1,data)
        with self.assertRaises(Rejected): decide(self.b.pk,offer.pk,'accept',self.password)
        self.a.refresh_from_db();self.b.refresh_from_db()
        self.assertEqual((self.a.role,self.b.role),('central_admin','member'))
        budget_decide(self.a.pk,plan.pk,'withdraw','Synthetic withdrawal')
        self.assertEqual(decide(self.b.pk,offer.pk,'accept',self.password).status,'accepted')

    def test_self_registered_member_must_be_reviewed_before_privileged_transfer(self):
        from .self_registration import mark_reviewed
        self.b.self_registered_at=timezone.now()
        self.b.save(update_fields=['self_registered_at'])
        with self.assertRaises(Rejected): propose(self.a.pk,self.b.pk,self.password)
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.get('/').status_code,200)
        mark_reviewed(self.a.pk,self.b.pk)
        row=propose(self.a.pk,self.b.pk,self.password)
        self.b.registration_reviewed_at=None
        self.b.save(update_fields=['registration_reviewed_at'])
        with self.assertRaises(Rejected): decide(self.b.pk,row.pk,'accept',self.password)
        self.assertEqual(Member.objects.get(pk=self.b.pk).role,'member')
