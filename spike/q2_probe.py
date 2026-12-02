"""Compare the released Q2 ORM broker against AM HH's fenced outbox.
No qcluster, external providers, production data or untrusted payloads.
"""
from datetime import timedelta
from django.test import TransactionTestCase
from django.utils import timezone
from django_q.brokers.orm import ORM
from django_q.models import OrmQ
from .models import OutboxEvent, EventReceipt
from .outbox import claim, process_db_event

class Q2BrokerProbe(TransactionTestCase):
    def setUp(self):
        self.broker = ORM(list_key='amhh-probe')

    def test_expired_delivery_can_be_acknowledged_by_old_worker(self):
        task = self.broker.enqueue('synthetic-trigger')
        OrmQ.objects.filter(pk=task).update(lock=timezone.now()-timedelta(seconds=1))
        first = self.broker.dequeue()
        self.assertEqual(first, [(task,'synthetic-trigger')])
        # Advance only the queue lease, to avoid time sleeps and verify redelivery.
        OrmQ.objects.filter(pk=task).update(lock=timezone.now()-timedelta(seconds=1))
        second = self.broker.dequeue()
        self.assertEqual(second, first)
        # The old worker knows only task ID, not an ownership token.
        self.broker.acknowledge(first[0][0])
        self.assertFalse(OrmQ.objects.filter(pk=task).exists())

    def test_outbox_is_independent_of_repeated_trigger(self):
        event = OutboxEvent.objects.create(key='probe',kind='agreement.completed')
        now = timezone.now()
        pk, old = claim(now, seconds=1)
        later = now+timedelta(seconds=2)
        _, new = claim(later)
        self.assertFalse(process_db_event(pk, old, clock=lambda: later))
        self.assertTrue(process_db_event(pk, new, clock=lambda: later))
        self.assertIsNone(claim(later))
        self.assertEqual(EventReceipt.objects.filter(event=event).count(),1)
