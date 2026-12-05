from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,OutboxEvent
from .services import apply,accept,Rejected
from .milestones import propose,transition
from .cancellation import propose as cancel

class MilestoneTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a,self.b,self.c=[Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_mile_'+n)) for n in ('a','b','c')]
        listing=Listing.objects.create(owner=self.a,description='Terms',expires_at=timezone.now()+timedelta(days=2))
        self.row=accept(apply(listing.pk,self.b.pk).pk,self.a.pk)
    def test_scoped_bilateral_progress_and_rework(self):
        item=propose(self.a.pk,self.row.pk,1,'Synthetic stage','other',timezone.localdate()+timedelta(days=2))
        with self.assertRaises(Rejected): transition(self.a.pk,self.row.pk,item.pk,1,'approve')
        with self.assertRaises(Rejected): transition(self.c.pk,self.row.pk,item.pk,1,'approve')
        item=transition(self.b.pk,self.row.pk,item.pk,1,'approve')
        with self.assertRaises(Rejected): transition(self.a.pk,self.row.pk,item.pk,2,'submit')
        item=transition(self.b.pk,self.row.pk,item.pk,2,'submit')
        with self.assertRaises(Rejected): transition(self.b.pk,self.row.pk,item.pk,3,'confirm')
        item=transition(self.a.pk,self.row.pk,item.pk,3,'rework')
        with self.assertRaises(Rejected): transition(self.b.pk,self.row.pk,item.pk,2,'submit')
        item=transition(self.b.pk,self.row.pk,item.pk,4,'submit')
        item=transition(self.a.pk,self.row.pk,item.pk,5,'confirm')
        self.assertEqual(item.status,'done')
        self.row.refresh_from_db()
        self.assertEqual((self.row.status,self.row.revision),('active',1))
        self.assertFalse(OutboxEvent.objects.exists())
        self.client.force_login(self.c.user)
        self.assertEqual(self.client.get(f'/agreements/{self.row.pk}/thread/').status_code,404)
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get(f'/agreements/{self.row.pk}/thread/'),'Synthetic stage')
    def test_cancellation_freezes_milestones(self):
        item=propose(self.a.pk,self.row.pk,1,'Synthetic stage','self')
        cancel(self.b.pk,self.row.pk,1,'Synthetic cancel')
        with self.assertRaises(Rejected): transition(self.b.pk,self.row.pk,item.pk,1,'approve')
        with self.assertRaises(Rejected): propose(self.a.pk,self.row.pk,2,'Another','self')
