from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,OutboxEvent,Confirmation
from .services import apply,accept,confirm,propose_terms,Rejected
from .cancellation import propose,decide
from .disputes import open_dispute

class CancellationTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a,self.b,self.c=[Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_cancel_'+n)) for n in ('a','b','c')]
        listing=Listing.objects.create(owner=self.a,description='Terms',expires_at=timezone.now()+timedelta(days=2))
        self.row=accept(apply(listing.pk,self.b.pk).pk,self.a.pk)
    def test_mutual_cancel_no_completion_or_unilateral_action(self):
        confirm(self.row.pk,self.a.pk,1)
        p=propose(self.a.pk,self.row.pk,1,'Synthetic reason')
        with self.assertRaises(Rejected): decide(self.a.pk,self.row.pk,p.revision,'accept')
        with self.assertRaises(Rejected): decide(self.c.pk,self.row.pk,p.revision,'accept')
        with self.assertRaises(Rejected): confirm(self.row.pk,self.b.pk,p.revision)
        with self.assertRaises(Rejected): propose_terms(self.row.pk,self.b.pk,p.revision,'Other')
        self.client.force_login(self.b.user)
        self.assertContains(self.client.get(f'/agreements/{self.row.pk}/thread/'),'Согласиться на отмену')
        self.assertEqual(self.client.post(f'/agreements/{self.row.pk}/action/',{'revision':p.revision,'action':'cancel_accept'}).status_code,302)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status,'cancelled')
        self.assertFalse(OutboxEvent.objects.exists())
        self.assertTrue(self.row.application.accepted)
        self.assertContains(self.client.get(f'/agreements/{self.row.pk}/thread/'),'по согласию обеих сторон')
        with self.assertRaises(Rejected): decide(self.b.pk,self.row.pk,p.revision,'accept')
    def test_decline_invalidates_old_confirmation_and_dispute_supersedes(self):
        confirm(self.row.pk,self.a.pk,1)
        p=propose(self.a.pk,self.row.pk,1,'Synthetic')
        row=decide(self.b.pk,self.row.pk,p.revision,'decline')
        self.assertEqual(row.status,'active')
        confirm(row.pk,self.b.pk,row.revision)
        row.refresh_from_db()
        self.assertEqual(row.status,'active')
        p=propose(self.a.pk,row.pk,row.revision,'Synthetic again')
        open_dispute(self.b.pk,row.pk,p.revision,'Review needed')
        p.refresh_from_db()
        self.assertEqual(p.status,'superseded')
