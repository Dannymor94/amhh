from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from .models import Member, Listing, Application, Agreement, Confirmation, OutboxEvent
from .policy import can_complete, can_verify
from .outbox import claim, acknowledge

class Rejected(Exception): pass

def lock_members(*ids):
    # All guarded operations acquire membership locks in ascending order,
    # before listing/agreement locks. IDs come from trusted actor context.
    rows = {m.pk: m for m in Member.objects.select_for_update().filter(pk__in=set(ids)).order_by('pk')}
    if set(rows) != set(ids) or not all(m.active for m in rows.values()):
        raise Rejected('inactive or missing member')
    return rows

@transaction.atomic
def revoke_member(actor, target):
    rows = lock_members(actor, target)
    a, t = rows[actor], rows[target]
    if actor == target or t.role != 'member' or not can_verify(a.active, a.role, a.unit, t.unit):
        raise Rejected('not authorized')
    t.active = False
    t.save(update_fields=['active'])

@transaction.atomic
def apply(listing_id, actor):
    owner = Listing.objects.values_list('owner_id', flat=True).get(pk=listing_id)
    lock_members(actor, owner)
    listing = Listing.objects.select_for_update().get(pk=listing_id)
    if listing.owner_id != owner or listing.owner_id == actor or listing.status != 'active' or listing.expires_at <= timezone.now():
        raise Rejected('listing not eligible')
    return Application.objects.get_or_create(listing=listing, member_id=actor)[0]

@transaction.atomic
def accept(application_id, actor):
    candidate = Application.objects.values('listing_id','member_id','listing__owner_id').get(pk=application_id)
    if candidate['listing__owner_id'] != actor:
        raise Rejected('not authorized')
    lock_members(actor, candidate['member_id'])
    listing = Listing.objects.select_for_update().get(pk=candidate['listing_id'])
    app = Application.objects.select_for_update().get(pk=application_id)
    if listing.owner_id != actor or app.listing_id != listing.pk or app.member_id != candidate['member_id'] or listing.kind != 'freelance':
        raise Rejected('not authorized')
    if app.accepted: return Agreement.objects.get(application=app)
    if listing.status != 'active' or listing.expires_at <= timezone.now() or Application.objects.filter(listing=listing, accepted=True).count() >= listing.capacity:
        raise Rejected('capacity or lifecycle')
    app.accepted = True
    app.save(update_fields=['accepted'])
    return Agreement.objects.create(application=app)

def participant_ids(agreement_id):
    row = Agreement.objects.values('application__member_id', 'application__listing__owner_id').get(pk=agreement_id)
    return {row['application__member_id'], row['application__listing__owner_id']}

@transaction.atomic
def read_agreement(agreement_id, actor):
    lock_members(actor)
    row = Agreement.objects.filter(pk=agreement_id).filter(
        Q(application__member_id=actor) | Q(application__listing__owner_id=actor)
    ).values('id','status','revision').first()
    if row is None:
        raise Rejected('not authorized')
    return row

@transaction.atomic
def confirm(agreement_id, actor, expected_revision):
    participants = participant_ids(agreement_id)
    if actor not in participants:
        raise Rejected('not authorized')
    lock_members(*participants)
    agreement = Agreement.objects.select_for_update().get(pk=agreement_id)
    app = agreement.application
    if participants != {app.member_id, app.listing.owner_id} or agreement.revision != expected_revision or agreement.status not in {'active','completed'}:
        raise Rejected('invalid confirmation')
    if agreement.status == 'completed': return agreement
    Confirmation.objects.get_or_create(agreement=agreement, member_id=actor, revision=expected_revision)
    confirmed = set(Confirmation.objects.filter(agreement=agreement, revision=expected_revision).values_list('member_id',flat=True))
    if can_complete(kind=app.listing.kind, dispute=False, confirmations=confirmed, required=participants):
        agreement.status = 'completed'
        agreement.save(update_fields=['status'])
        OutboxEvent.objects.get_or_create(key=f'agreement:{agreement.pk}:completed:{agreement.revision}', defaults={'kind':'agreement.completed','payload':{'agreement_id':agreement.pk}})
    return agreement

@transaction.atomic
def edit_listing(listing_id, actor, expected_revision):
    lock_members(actor)
    changed = Listing.objects.filter(pk=listing_id, owner_id=actor, revision=expected_revision, status='active').update(revision=F('revision')+1)
    if changed != 1: raise Rejected('stale or forbidden')

def archive_due(now):
    return Listing.objects.filter(status='active', expires_at__lte=now).update(status='archived')
