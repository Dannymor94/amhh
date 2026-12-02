from datetime import timedelta
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member, Listing, OutboxEvent, EventReceipt
from .services import apply, accept, confirm, read_agreement, revoke_member, Rejected
from .outbox import claim, fail, process_db_event, reap_exhausted, MAX_ATTEMPTS

class RecoveryTests(TransactionTestCase):
    def setUp(self):
        self.now = timezone.now()
        self.event = OutboxEvent.objects.create(key='one', kind='agreement.completed')

    def test_backoff(self):
        pk, token = claim(self.now)
        self.assertTrue(fail(pk, token, self.now))
        self.assertIsNone(claim(self.now))
        self.assertIsNotNone(claim(self.now + timedelta(seconds=2)))

    def test_expired_final_attempt_visible(self):
        self.event.attempts = MAX_ATTEMPTS - 1
        self.event.save()
        claim(self.now, seconds=1)
        self.assertEqual(reap_exhausted(self.now + timedelta(seconds=2)), 1)
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, 'failed')
        self.assertIsNone(claim(self.now + timedelta(seconds=3)))

    def test_stale_worker_cannot_write_receipt(self):
        pk, old = claim(self.now, seconds=1)
        later = self.now + timedelta(seconds=2)
        _, new = claim(later)
        self.assertFalse(process_db_event(pk, old, clock=lambda: later))
        self.assertFalse(fail(pk, old, later))
        self.assertTrue(process_db_event(pk, new, clock=lambda: later))
        self.assertFalse(process_db_event(pk, new, clock=lambda: later))
        self.assertEqual(EventReceipt.objects.count(), 1)

    def test_unsupported_kind_terminal(self):
        self.event.kind = 'unsupported'
        self.event.save()
        pk, token = claim(self.now)
        self.assertFalse(process_db_event(pk, token, clock=lambda: self.now))
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, 'failed')
        self.assertEqual(self.event.error_code, 'unsupported_kind')

    def test_receipt_failure_is_atomic(self):
        from unittest.mock import patch
        pk, token = claim(self.now)
        with patch('spike.outbox.EventReceipt.objects.get_or_create', side_effect=RuntimeError('synthetic')):
            with self.assertRaises(RuntimeError):
                process_db_event(pk, token, clock=lambda: self.now)
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, 'processing')
        self.assertEqual(EventReceipt.objects.count(), 0)
        self.assertTrue(process_db_event(pk, token, clock=lambda: self.now))

class MembershipTests(TransactionTestCase):
    def setUp(self):
        self.owner = Member.objects.create(active=True, unit=1)
        self.worker = Member.objects.create(active=True, unit=2)
        self.other = Member.objects.create(active=True, unit=3)
        self.rep = Member.objects.create(active=True, unit=2, role='unit_representative')
        self.listing = Listing.objects.create(owner=self.owner, expires_at=timezone.now()+timedelta(days=1))
        self.agreement = accept(apply(self.listing.pk,self.worker.pk).pk,self.owner.pk)

    def test_read_scoped_and_revoked(self):
        self.assertEqual(read_agreement(self.agreement.pk,self.worker.pk)['id'],self.agreement.pk)
        with self.assertRaises(Rejected):
            read_agreement(self.agreement.pk,self.other.pk)
        with self.assertRaises(Rejected):
            read_agreement(self.agreement.pk+999,self.worker.pk)
        revoke_member(self.rep.pk,self.worker.pk)
        with self.assertRaises(Rejected):
            read_agreement(self.agreement.pk,self.worker.pk)

    def test_rep_scope_and_counterparty_revocation(self):
        with self.assertRaises(Rejected):
            revoke_member(self.rep.pk,self.owner.pk)
        revoke_member(self.rep.pk,self.worker.pk)
        with self.assertRaises(Rejected):
            confirm(self.agreement.pk,self.owner.pk,1)
        self.assertEqual(OutboxEvent.objects.count(),0)
