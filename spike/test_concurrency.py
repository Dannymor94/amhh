from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone

from .models import Agreement, Application, Confirmation, Listing, Member, OutboxEvent
from .services import accept, apply, confirm, edit_listing, Rejected
from .outbox import claim, process_db_event
from .models import EventReceipt


class ConcurrentInvariants(TransactionTestCase):
    def setUp(self):
        self.owner = Member.objects.create(active=True, unit=1)
        self.worker = Member.objects.create(active=True, unit=2)
        self.other = Member.objects.create(active=True, unit=2)
        self.listing = Listing.objects.create(
            owner=self.owner, expires_at=timezone.now() + timedelta(days=1)
        )

    def race(self, *operations):
        barrier = Barrier(len(operations), timeout=10)

        def execute(operation):
            try:
                # The barrier releases all threads before each independent DB transaction.
                with connections["default"].cursor() as cursor:
                    cursor.execute("SET statement_timeout = '10s'")
                    cursor.execute("SET lock_timeout = '10s'")
                barrier.wait()
                try:
                    return ("ok", operation())
                except Rejected:
                    return ("rejected", None)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(operations)) as pool:
            futures = [pool.submit(execute, op) for op in operations]
            return [future.result(timeout=25) for future in futures]

    def test_simultaneous_application_unique(self):
        operation = lambda: apply(self.listing.pk, self.worker.pk).pk
        results = self.race(operation, operation)
        self.assertEqual([status for status, _ in results], ["ok", "ok"])
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(Application.objects.count(), 1)

    def test_simultaneous_acceptance_respects_capacity(self):
        a = apply(self.listing.pk, self.worker.pk)
        b = apply(self.listing.pk, self.other.pk)
        results = self.race(
            lambda: accept(a.pk, self.owner.pk).pk,
            lambda: accept(b.pk, self.owner.pk).pk,
        )
        self.assertCountEqual([status for status, _ in results], ["ok", "rejected"])
        self.assertEqual(Application.objects.filter(accepted=True).count(), 1)
        self.assertEqual(Agreement.objects.count(), 1)

    def test_simultaneous_edit_conflict(self):
        operation = lambda: edit_listing(self.listing.pk, self.owner.pk, 0)
        results = self.race(operation, operation)
        self.assertCountEqual([status for status, _ in results], ["ok", "rejected"])
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.revision, 1)

    def test_simultaneous_confirmation_creates_single_event(self):
        agreement = accept(apply(self.listing.pk, self.worker.pk).pk, self.owner.pk)
        results = self.race(
            lambda: confirm(agreement.pk, self.owner.pk, 1).pk,
            lambda: confirm(agreement.pk, self.worker.pk, 1).pk,
        )
        self.assertEqual([status for status, _ in results], ["ok", "ok"])
        agreement.refresh_from_db()
        self.assertEqual(agreement.status, "completed")
        self.assertEqual(Confirmation.objects.count(), 2)
        self.assertEqual(OutboxEvent.objects.count(), 1)

    def test_simultaneous_claim_only_one_winner(self):
        event = OutboxEvent.objects.create(key="one", kind="agreement.completed")
        now = timezone.now()
        results = self.race(lambda: claim(now), lambda: claim(now))
        claims = [value for status, value in results if status == "ok" and value is not None]
        self.assertEqual(claims, [(event.pk, 1)])
        self.assertTrue(process_db_event(event.pk, 1, clock=lambda: now))
        self.assertEqual(EventReceipt.objects.count(), 1)

    def test_event_failure_rolls_back_completion(self):
        agreement = accept(apply(self.listing.pk, self.worker.pk).pk, self.owner.pk)
        confirm(agreement.pk, self.owner.pk, 1)
        with patch("spike.services.OutboxEvent.objects.get_or_create", side_effect=RuntimeError("synthetic event failure")):
            with self.assertRaises(RuntimeError):
                confirm(agreement.pk, self.worker.pk, 1)
        agreement.refresh_from_db()
        self.assertEqual(agreement.status, "active")
        self.assertEqual(Confirmation.objects.count(), 1)
        self.assertEqual(OutboxEvent.objects.count(), 0)
        confirm(agreement.pk, self.worker.pk, 1)
        agreement.refresh_from_db()
        self.assertEqual(agreement.status, "completed")
        self.assertEqual(OutboxEvent.objects.count(), 1)

    def test_reciprocal_acceptance_only_one_open_agreement(self):
        other=Listing.objects.create(owner=self.worker,kind='freelance',intent='offer_service',
            expires_at=timezone.now()+timedelta(days=1))
        left=apply(self.listing.pk,self.worker.pk)
        right=apply(other.pk,self.owner.pk)
        results=self.race(lambda:accept(left.pk,self.owner.pk).pk,lambda:accept(right.pk,self.worker.pk).pk)
        self.assertCountEqual([status for status,_ in results],['ok','rejected'])
        self.assertEqual(Agreement.objects.count(),1)
        self.assertEqual(Application.objects.filter(status='pending').count(),1)

    def test_simultaneous_profile_create_and_update(self):
        from .account import save_profile
        from .models import Profile
        data={'revision':0,'headline':'First','summary':'','discoverable':False,'skills':['python']}
        results=self.race(lambda:save_profile(self.owner.pk,data).pk,lambda:save_profile(self.owner.pk,data|{'headline':'Other'}).pk)
        self.assertCountEqual([status for status,_ in results],['ok','rejected'])
        p=Profile.objects.get(member=self.owner)
        self.assertEqual(p.revision,1)
        data=data|{'revision':1,'headline':'Updated','skills':['sql']}
        results=self.race(lambda:save_profile(self.owner.pk,data).pk,lambda:save_profile(self.owner.pk,data|{'headline':'Other update'}).pk)
        self.assertCountEqual([status for status,_ in results],['ok','rejected'])
        p.refresh_from_db()
        self.assertEqual(p.revision,2)
        self.assertEqual(list(p.skills.values_list('name',flat=True)),['sql'])
