from datetime import timedelta
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member, Listing, Application, Agreement, OutboxEvent
from .services import apply, accept, confirm, archive_due, edit_listing, Rejected

from .outbox import claim, process_db_event
from .models import EventReceipt

class VerticalTests(TransactionTestCase):
    def setUp(self):
        self.owner=Member.objects.create(active=True,unit=1)
        self.worker=Member.objects.create(active=True,unit=2)
        self.other=Member.objects.create(active=True,unit=2)
        self.listing=Listing.objects.create(owner=self.owner,expires_at=timezone.now()+timedelta(days=1))
    def agreement(self): return accept(apply(self.listing.pk,self.worker.pk).pk,self.owner.pk)
    def test_repeated_application(self):
        self.assertEqual(apply(self.listing.pk,self.worker.pk).pk,apply(self.listing.pk,self.worker.pk).pk)
        self.assertEqual(Application.objects.count(),1)
    def test_capacity(self):
        self.agreement()
        with self.assertRaises(Rejected): accept(apply(self.listing.pk,self.other.pk).pk,self.owner.pk)
    def test_completion_outbox(self):
        a=self.agreement(); confirm(a.pk,self.owner.pk,1); a.refresh_from_db(); self.assertEqual(a.status,'active')
        confirm(a.pk,self.worker.pk,1); confirm(a.pk,self.worker.pk,1); a.refresh_from_db()
        self.assertEqual(a.status,'completed'); self.assertEqual(OutboxEvent.objects.count(),1)
    def test_archiving(self):
        a=self.agreement(); archive_due(timezone.now()+timedelta(days=2)); a.refresh_from_db(); self.listing.refresh_from_db()
        self.assertEqual(a.status,'active'); self.assertEqual(self.listing.status,'archived')
    def test_stale_edit(self):
        edit_listing(self.listing.pk,self.owner.pk,0)
        with self.assertRaises(Rejected): edit_listing(self.listing.pk,self.owner.pk,0)
    def test_inactive(self):
        self.worker.active=False; self.worker.save()
        with self.assertRaises(Rejected): apply(self.listing.pk,self.worker.pk)
    def test_fencing(self):
        OutboxEvent.objects.create(key='synthetic',kind='agreement.completed'); now=timezone.now()
        pk,old=claim(now,seconds=1); _,new=claim(now+timedelta(seconds=2))
        self.assertFalse(process_db_event(pk,old,clock=lambda:now+timedelta(seconds=2)))
        self.assertTrue(process_db_event(pk,new,clock=lambda:now+timedelta(seconds=2)))
        self.assertEqual(EventReceipt.objects.count(),1)
    def test_dispute_denies_confirmation(self):
        a=self.agreement(); a.status='disputed'; a.save()
        with self.assertRaises(Rejected): confirm(a.pk,self.owner.pk,1)
        self.assertEqual(OutboxEvent.objects.count(),0)
