"""Database-only experimental worker. No external delivery or provider calls."""
from datetime import timedelta
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import OutboxEvent, EventReceipt

MAX_ATTEMPTS = 5
ERROR_CODES = {'transient', 'lease_expired', 'unsupported_kind'}

def eligible(now):
    return Q(status='pending') & (Q(available_at__isnull=True) | Q(available_at__lte=now)) | Q(status='processing', lease_until__lte=now)

def current(pk, token, now):
    return OutboxEvent.objects.filter(pk=pk, token=token, status='processing', lease_until__gt=now)

@transaction.atomic
def reap_exhausted(now, limit=100):
    ids = list(OutboxEvent.objects.select_for_update(skip_locked=True).filter(
        eligible(now), attempts__gte=MAX_ATTEMPTS
    ).order_by('pk').values_list('pk', flat=True)[:limit])
    return OutboxEvent.objects.filter(pk__in=ids).update(
        status='failed', lease_until=None, available_at=None, error_code='lease_expired'
    )

@transaction.atomic
def claim(now, seconds=60):
    if seconds <= 0:
        raise ValueError('lease must be positive')
    reap_exhausted(now)
    event = OutboxEvent.objects.select_for_update(skip_locked=True).filter(eligible(now), attempts__lt=MAX_ATTEMPTS).order_by('pk').first()
    if event is None:
        return None
    event.status = 'processing'
    event.token += 1
    event.attempts += 1
    event.lease_until = now + timedelta(seconds=seconds)
    event.save(update_fields=['status','token','attempts','lease_until'])
    return event.pk, event.token

def acknowledge(pk, token, now):
    # Legacy test seam: acknowledgement is not proof of an external effect.
    return current(pk, token, now).update(status='done', lease_until=None, error_code='') == 1

@transaction.atomic
def fail(pk, token, now, code='transient', *, clock=None):
    if code not in ERROR_CODES:
        raise ValueError('unrecognized error code')
    event = current(pk, token, now).select_for_update().first()
    if event is None:
        return False
    if clock is not None:
        now = clock()
        if event.lease_until <= now:
            return False
    terminal = event.attempts >= MAX_ATTEMPTS or code == 'unsupported_kind'
    event.status = 'failed' if terminal else 'pending'
    event.available_at = None if terminal else now + timedelta(seconds=min(300, 2 ** event.attempts))
    event.lease_until = None
    event.error_code = code
    event.save(update_fields=['status','available_at','lease_until','error_code'])
    return True

@transaction.atomic
def process_db_event(pk, token, *, clock=timezone.now):
    # Lock first, then sample actual clock; apply effect and commit receipt atomically.
    # Only the internal test receipt is supported; external effects need a separate protocol.
    event = OutboxEvent.objects.select_for_update().filter(pk=pk, token=token, status='processing').first()
    if event is None or event.lease_until is None or event.lease_until <= clock():
        return False
    if event.kind != 'agreement.completed':
        fail(pk, token, clock(), 'unsupported_kind')
        return False
    EventReceipt.objects.get_or_create(event=event)
    event.status = 'done'
    event.lease_until = None
    event.error_code = ''
    event.save(update_fields=['status','lease_until','error_code'])
    return True
