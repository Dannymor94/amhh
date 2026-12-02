from datetime import timedelta
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from .models import Member, Listing, Application, Agreement, Confirmation, OutboxEvent
from .policy import can_complete

class Rejected(Exception): pass

def active_member(pk):
    if not Member.objects.filter(pk=pk, active=True).exists():
        raise Rejected('inactive member')

@transaction.atomic
def apply(listing_id, actor):
    active_member(actor)
    listing = Listing.objects.select_for_update().get(pk=listing_id)
    if listing.owner_id == actor or listing.status != 'active' or listing.expires_at <= timezone.now():
        raise Rejected('listing not eligible')
    return Application.objects.get_or_create(listing=listing, member_id=actor)[0]

@transaction.atomic
def accept(application_id, actor):
    active_member(actor)
    listing_id = Application.objects.values_list('listing_id', flat=True).get(pk=application_id)
    listing = Listing.objects.select_for_update().get(pk=listing_id)
    app = Application.objects.select_for_update().get(pk=application_id)
    if listing.owner_id != actor or listing.kind != 'freelance': raise Rejected('not authorized')
    active_member(app.member_id)
    if app.accepted: return Agreement.objects.get(application=app)
    if listing.status != 'active' or listing.expires_at <= timezone.now() or Application.objects.filter(listing=listing, accepted=True).count() >= listing.capacity:
        raise Rejected('capacity or lifecycle')
    app.accepted = True; app.save(update_fields=['accepted'])
    return Agreement.objects.create(application=app)

@transaction.atomic
def confirm(agreement_id, actor, expected_revision):
    active_member(actor)
    agreement = Agreement.objects.select_for_update().get(pk=agreement_id)
    app = agreement.application
    participants = {app.member_id, app.listing.owner_id}
    if actor not in participants or agreement.revision != expected_revision or agreement.status not in {'active','completed'}:
        raise Rejected('invalid confirmation')
    if agreement.status == 'completed': return agreement
    Confirmation.objects.get_or_create(agreement=agreement, member_id=actor, revision=expected_revision)
    confirmed = set(Confirmation.objects.filter(agreement=agreement, revision=expected_revision).values_list('member_id',flat=True))
    if can_complete(kind=app.listing.kind, dispute=False, confirmations=confirmed, required=participants):
        agreement.status = 'completed'; agreement.save(update_fields=['status'])
        OutboxEvent.objects.get_or_create(key=f'agreement:{agreement.pk}:completed:{agreement.revision}', defaults={'kind':'agreement.completed','payload':{'agreement_id':agreement.pk}})
    return agreement

@transaction.atomic
def edit_listing(listing_id, actor, expected_revision):
    active_member(actor)
    changed = Listing.objects.filter(pk=listing_id, owner_id=actor, revision=expected_revision, status='active').update(revision=F('revision')+1)
    if changed != 1: raise Rejected('stale or forbidden')

def archive_due(now):
    return Listing.objects.filter(status='active', expires_at__lte=now).update(status='archived')

@transaction.atomic
def claim(now, seconds=60):
    event = OutboxEvent.objects.select_for_update(skip_locked=True).filter(Q(status='pending')|Q(status='processing',lease_until__lte=now)).filter(attempts__lt=5).order_by('pk').first()
    if event is None: return None
    event.status='processing'; event.token+=1; event.attempts+=1; event.lease_until=now+timedelta(seconds=seconds)
    event.save(update_fields=['status','token','attempts','lease_until'])
    return event.pk,event.token

def acknowledge(pk, token, now):
    return OutboxEvent.objects.filter(pk=pk, token=token, status='processing',lease_until__gt=now).update(status='done',lease_until=None)==1
