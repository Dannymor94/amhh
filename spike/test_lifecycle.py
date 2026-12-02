from datetime import timedelta
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,Agreement
from .services import apply,accept,archive_due,Rejected
from .lifecycle import transition

class LifecycleTests(TransactionTestCase):
    def test_owner_revision_and_renew(self):
        a=Member.objects.create(active=True,unit=1)
        b=Member.objects.create(active=True,unit=2)
        l=Listing.objects.create(owner=a,capacity=2,expires_at=timezone.now()+timedelta(days=1))
        agreement=accept(apply(l.pk,b.pk).pk,a.pk)
        with self.assertRaises(Rejected): transition(b.pk,l.pk,0,'archive')
        archived=transition(a.pk,l.pk,0,'archive')
        self.assertEqual(archived.status,'archived')
        with self.assertRaises(Rejected): transition(a.pk,l.pk,0,'renew')
        renewed=transition(a.pk,l.pk,1,'renew')
        self.assertEqual(renewed.status,'active')
        self.assertGreater(renewed.expires_at,timezone.now()+timedelta(days=29))
        agreement.refresh_from_db()
        self.assertEqual(agreement.status,'active')
    def test_automatic_archive_invalidates_stale_form_and_capacity(self):
        a=Member.objects.create(active=True,unit=1)
        b=Member.objects.create(active=True,unit=2)
        l=Listing.objects.create(owner=a,expires_at=timezone.now()+timedelta(days=1))
        accept(apply(l.pk,b.pk).pk,a.pk)
        archive_due(timezone.now()+timedelta(days=2))
        l.refresh_from_db()
        self.assertEqual((l.status,l.revision),('archived',1))
        with self.assertRaises(Rejected): transition(a.pk,l.pk,0,'renew')
        with self.assertRaises(Rejected): transition(a.pk,l.pk,1,'renew')
