from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from .models import Member, Listing, Application, Agreement, Confirmation, OutboxEvent, RecoveryAction, TermsRevision, TermsApproval
from .policy import can_verify
from .domains import DOMAINS, evidence_for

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
    if listing.owner_id != owner or listing.owner_id == actor or listing.kind not in DOMAINS or listing.status != 'active' or listing.expires_at <= timezone.now():
        raise Rejected('listing not eligible')
    app,created=Application.objects.get_or_create(listing=listing, member_id=actor)
    if created:
        from .notifications import notify
        notify(owner,'application',app.pk,f'application:{app.pk}')
    return app

@transaction.atomic
def accept(application_id, actor):
    candidate = Application.objects.values('listing_id','member_id','listing__owner_id').get(pk=application_id)
    if candidate['listing__owner_id'] != actor:
        raise Rejected('not authorized')
    lock_members(actor, candidate['member_id'])
    listing = Listing.objects.select_for_update().get(pk=candidate['listing_id'])
    app = Application.objects.select_for_update().get(pk=application_id)
    if listing.owner_id != actor or app.listing_id != listing.pk or app.member_id != candidate['member_id'] or listing.kind not in DOMAINS:
        raise Rejected('not authorized')
    if app.accepted: return Agreement.objects.get(application=app)
    if listing.status != 'active' or listing.expires_at <= timezone.now() or Application.objects.filter(listing=listing, accepted=True).count() >= listing.capacity:
        raise Rejected('capacity or lifecycle')
    app.accepted = True
    app.save(update_fields=['accepted'])
    agreement=Agreement.objects.create(application=app, terms=listing.description)
    from .notifications import notify
    notify(app.member_id,'accepted',agreement.pk,f'accepted:{agreement.pk}')
    return agreement

def participant_ids(agreement_id):
    row = Agreement.objects.values('application__member_id', 'application__listing__owner_id').get(pk=agreement_id)
    return {row['application__member_id'], row['application__listing__owner_id']}

@transaction.atomic
def read_agreement(agreement_id, actor):
    lock_members(actor)
    row = Agreement.objects.filter(pk=agreement_id).filter(
        Q(application__member_id=actor) | Q(application__listing__owner_id=actor)
    ).values('id','status','revision','terms','application__listing__kind').first()
    if row is None:
        raise Rejected('not authorized')
    return row

@transaction.atomic
def confirm(agreement_id, actor, expected_revision, evidence=None):
    participants = participant_ids(agreement_id)
    if actor not in participants:
        raise Rejected('not authorized')
    lock_members(*participants)
    agreement = Agreement.objects.select_for_update().get(pk=agreement_id)
    app = agreement.application
    if participants != {app.member_id, app.listing.owner_id} or agreement.revision != expected_revision or agreement.status not in {'active','completed'}:
        raise Rejected('invalid confirmation')
    kind = app.listing.kind
    required_evidence = evidence_for(kind, owner=actor == app.listing.owner_id)
    if evidence is None and kind == 'freelance':
        evidence = 'accepted'
    if required_evidence is None or evidence != required_evidence:
        raise Rejected('invalid domain evidence')
    if agreement.status == 'completed': return agreement
    Confirmation.objects.get_or_create(agreement=agreement, member_id=actor, revision=expected_revision, defaults={'evidence':evidence})
    confirmed = dict(Confirmation.objects.filter(agreement=agreement, revision=expected_revision).values_list('member_id','evidence'))
    required = {app.listing.owner_id: evidence_for(kind, owner=True), app.member_id: evidence_for(kind, owner=False)}
    if all(confirmed.get(pk) == value for pk, value in required.items()):
        agreement.status = 'completed'
        agreement.save(update_fields=['status'])
        OutboxEvent.objects.get_or_create(key=f'agreement:{agreement.pk}:completed:{agreement.revision}', defaults={'kind':'agreement.completed','payload':{'agreement_id':agreement.pk,'domain':kind,'result':DOMAINS[kind].result}})
        from .notifications import notify
        for member in sorted(participants):
            notify(member,'completed',agreement.pk,f'completed:{agreement.pk}:{agreement.revision}')
    return agreement

@transaction.atomic
def edit_listing(listing_id, actor, expected_revision):
    lock_members(actor)
    changed = Listing.objects.filter(pk=listing_id, owner_id=actor, revision=expected_revision, status='active').update(revision=F('revision')+1)
    if changed != 1: raise Rejected('stale or forbidden')

@transaction.atomic
def archive_due(now, limit=100):
    ids = list(Listing.objects.select_for_update(skip_locked=True).filter(
        status='active', expires_at__lte=now
    ).order_by('pk').values_list('pk', flat=True)[:limit])
    return Listing.objects.filter(pk__in=ids).update(status='archived',revision=F('revision')+1)

@transaction.atomic
def retry_failed(event_id, actor, expected_token):
    member = lock_members(actor)[actor]
    if member.role != 'central_admin':
        raise Rejected('not authorized')
    event = OutboxEvent.objects.select_for_update().filter(pk=event_id, status='failed', token=expected_token).first()
    if event is None or event.kind != 'agreement.completed' or event.error_code not in {'lease_expired','transient'}:
        raise Rejected('not retryable')
    RecoveryAction.objects.create(event=event, actor=member, prior_token=event.token, prior_attempts=event.attempts)
    event.status = 'pending'
    event.attempts = 0
    event.available_at = None
    event.lease_until = None
    event.error_code = ''
    event.save(update_fields=['status','attempts','available_at','lease_until','error_code'])
    # Never reset the fencing token.


@transaction.atomic
def propose_terms(agreement_id, actor, expected_revision, text):
    if not isinstance(text,str) or not text.strip() or len(text)>4000:
        raise Rejected('invalid terms')
    participants = participant_ids(agreement_id)
    if actor not in participants:
        raise Rejected('not authorized')
    lock_members(*participants)
    agreement = Agreement.objects.select_for_update().get(pk=agreement_id)
    if agreement.status != 'active' or agreement.revision != expected_revision or text.strip() == agreement.terms:
        raise Rejected('invalid amendment')
    agreement.revision += 1
    agreement.status = 'amending'
    agreement.save(update_fields=['revision','status'])
    return TermsRevision.objects.create(agreement=agreement, revision=agreement.revision, proposed_by_id=actor, text=text.strip())

@transaction.atomic
def approve_terms(agreement_id, actor, expected_revision):
    participants = participant_ids(agreement_id)
    if actor not in participants:
        raise Rejected('not authorized')
    lock_members(*participants)
    agreement = Agreement.objects.select_for_update().get(pk=agreement_id)
    if agreement.status != 'amending' or agreement.revision != expected_revision:
        raise Rejected('stale or invalid amendment')
    proposal = TermsRevision.objects.select_for_update().get(agreement=agreement, revision=expected_revision, status='pending')
    TermsApproval.objects.get_or_create(proposal=proposal, member_id=actor)
    approved = set(TermsApproval.objects.filter(proposal=proposal).values_list('member_id',flat=True))
    if participants <= approved:
        proposal.status = 'accepted'
        proposal.save(update_fields=['status'])
        agreement.terms = proposal.text
        agreement.status = 'active'
        agreement.save(update_fields=['terms','status'])
    return agreement

@transaction.atomic
def decline_terms(agreement_id, actor, expected_revision):
    participants = participant_ids(agreement_id)
    if actor not in participants:
        raise Rejected('not authorized')
    lock_members(*participants)
    agreement = Agreement.objects.select_for_update().get(pk=agreement_id)
    if agreement.status != 'amending' or agreement.revision != expected_revision:
        raise Rejected('stale or invalid amendment')
    proposal = TermsRevision.objects.select_for_update().get(agreement=agreement, revision=expected_revision, status='pending')
    proposal.status = 'declined'
    proposal.save(update_fields=['status'])
    # Old outcome confirmations remain invalid, including after a declined proposal.
    agreement.revision += 1
    agreement.status = 'active'
    agreement.save(update_fields=['revision','status'])
    return agreement
