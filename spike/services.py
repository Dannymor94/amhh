from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from .models import Member, Listing, Application, Agreement, Confirmation, OutboxEvent, RecoveryAction, TermsRevision, TermsApproval
from .policy import can_verify
from .domains import DOMAINS
from .market_contract import contract,evidence_for_agreement

class Rejected(Exception): pass

MAX_ACTIVE_LISTINGS=100

def require_publication_room(actor,now,exclude_listing=None):
    # Call only while holding the actor's membership lock. Count all active
    # unexpired publications, even if filled, to bound the market footprint.
    rows=Listing.objects.filter(owner_id=actor,status='active',expires_at__gt=now)
    if exclude_listing is not None: rows=rows.exclude(pk=exclude_listing)
    if rows.count()>=MAX_ACTIVE_LISTINGS: raise Rejected('active publication limit')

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
    from .models import RecoveryCode
    RecoveryCode.objects.filter(member=t).delete()
    from .opportunity_map import suppress_snapshot
    suppress_snapshot(markets=True,profiles=True)
    from .admin_actions import append
    append(actor,'membership_revoked',target)

@transaction.atomic
def apply(listing_id, actor, body='',expected_content_revision=None):
    if not isinstance(body,str) or len(body)>2000 or (body and not body.strip()):
        raise Rejected('invalid reply')
    body=body.strip()
    owner = Listing.objects.values_list('owner_id', flat=True).get(pk=listing_id)
    lock_members(actor, owner)
    listing = Listing.objects.select_for_update().get(pk=listing_id)
    if listing.owner_id != owner or listing.owner_id == actor or listing.kind not in DOMAINS or listing.moderation_hidden or listing.status != 'active' or listing.expires_at <= timezone.now():
        raise Rejected('listing not eligible')
    if expected_content_revision is not None and (type(expected_content_revision) is not int or expected_content_revision!=listing.content_revision):
        raise Rejected('stale listing content')
    existing=Application.objects.filter(listing=listing,member_id=actor).first()
    if existing:
        if existing.body!=body: raise Rejected('reply already submitted')
        return existing
    if Application.objects.filter(listing=listing,accepted=True).count()>=listing.capacity:
        raise Rejected('capacity exhausted')
    app,created=Application.objects.get_or_create(listing=listing, member_id=actor,defaults={'body':body,'listing_content_revision':listing.content_revision})
    if created:
        from .notifications import notify
        notify(owner,'application',app.pk,f'application:{app.pk}')
    return app

@transaction.atomic
def accept(application_id, actor, expected_content_revision=None):
    candidate = Application.objects.values('listing_id','member_id','listing__owner_id').get(pk=application_id)
    if candidate['listing__owner_id'] != actor:
        raise Rejected('not authorized')
    lock_members(actor, candidate['member_id'])
    listing = Listing.objects.select_for_update().get(pk=candidate['listing_id'])
    app = Application.objects.select_for_update().get(pk=application_id)
    if listing.owner_id != actor or app.listing_id != listing.pk or app.member_id != candidate['member_id'] or listing.kind not in DOMAINS:
        raise Rejected('not authorized')
    if expected_content_revision is not None and (type(expected_content_revision) is not int or expected_content_revision!=listing.content_revision):
        raise Rejected('stale acceptance form')
    if app.accepted: return Agreement.objects.get(application=app)
    if app.status!='pending' or app.listing_content_revision!=listing.content_revision: raise Rejected('reply is not pending or needs reconfirmation')
    if listing.moderation_hidden or listing.status != 'active' or listing.expires_at <= timezone.now() or Application.objects.filter(listing=listing, accepted=True).count() >= listing.capacity:
        raise Rejected('capacity or lifecycle')
    _,_,owner_role,applicant_role=contract(listing.kind,listing.intent)
    # Both members are locked in ascending order, serializing opposite acceptances.
    # Do not infer identity of independent same-direction projects from skill overlap.
    if Agreement.objects.filter(status__in=['active','amending','disputed'],
        application__listing__owner_id=app.member_id,application__member_id=actor,
        application__listing__kind=listing.kind,owner_role=applicant_role,applicant_role=owner_role).exists():
        raise Rejected('reciprocal agreement already open')
    app.accepted = True
    app.status='accepted'
    app.save(update_fields=['accepted','status'])
    agreement=Agreement.objects.create(application=app, terms=listing.description,initial_terms=listing.description,owner_role=owner_role,applicant_role=applicant_role)
    from .notifications import notify
    notify(app.member_id,'accepted',agreement.pk,f'accepted:{agreement.pk}')
    return agreement

@transaction.atomic
def decide_application(application_id,actor,action):
    if action not in {'reject','withdraw'}: raise Rejected('invalid action')
    seed=Application.objects.filter(pk=application_id).values('listing_id','member_id','listing__owner_id').first()
    if seed is None: raise Rejected('not found')
    owner=seed['listing__owner_id']; applicant=seed['member_id']
    if actor!=(owner if action=='reject' else applicant): raise Rejected('not authorized')
    # A member can withdraw/reject even if the counterpart was revoked. Lock
    # both in canonical order before notification FK writes, but require only actor active.
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in={owner,applicant}).order_by('pk')}
    if actor not in members or not members[actor].active: raise Rejected('inactive actor')
    listing=Listing.objects.select_for_update().get(pk=seed['listing_id'])
    app=Application.objects.select_for_update().get(pk=application_id)
    if (listing.owner_id,app.member_id,app.listing_id)!=(owner,applicant,listing.pk): raise Rejected('stale reply')
    target='rejected' if action=='reject' else 'withdrawn'
    if app.status==target: return app
    if app.status!='pending': raise Rejected('reply is not pending')
    app.status=target
    app.save(update_fields=['status'])
    from .notifications import notify
    other=applicant if action=='reject' else owner
    # Do not deliver a new event to an inactive counterpart; all access is scoped.
    if other in members and members[other].active:
        notify(other,'application_'+target,app.pk,f'application:{app.pk}:{target}')
    return app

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
    from .models import CancellationProposal
    if CancellationProposal.objects.filter(agreement=agreement,status='pending').exists(): raise Rejected('cancellation pending')
    kind = app.listing.kind
    required_evidence = evidence_for_agreement(agreement,actor)
    if evidence is None and kind == 'freelance':
        evidence = 'accepted'
    if required_evidence is None or evidence != required_evidence:
        raise Rejected('invalid domain evidence')
    if agreement.status == 'completed': return agreement
    Confirmation.objects.get_or_create(agreement=agreement, member_id=actor, revision=expected_revision, defaults={'evidence':evidence})
    confirmed = dict(Confirmation.objects.filter(agreement=agreement, revision=expected_revision).values_list('member_id','evidence'))
    required = {member: evidence_for_agreement(agreement,member) for member in participants}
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
    from .admin_actions import append
    append(actor,'event_retry',event.pk)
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
    from .models import CancellationProposal
    if CancellationProposal.objects.filter(agreement=agreement,status='pending').exists(): raise Rejected('cancellation pending')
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


@transaction.atomic
def reconfirm_application(listing_id,actor,expected_content_revision):
    seed=Listing.objects.filter(pk=listing_id).values_list('owner_id',flat=True).first()
    if seed is None: raise Rejected('not found')
    lock_members(actor,seed)
    listing=Listing.objects.select_for_update().filter(pk=listing_id,owner_id=seed,moderation_hidden=False,status='active',expires_at__gt=timezone.now()).first()
    if listing is None or type(expected_content_revision) is not int or listing.content_revision!=expected_content_revision:
        raise Rejected('stale or unavailable')
    app=Application.objects.select_for_update().filter(listing=listing,member_id=actor,status='pending').first()
    if not app: raise Rejected('not pending')
    if app.listing_content_revision!=listing.content_revision:
        app.listing_content_revision=listing.content_revision
        app.save(update_fields=['listing_content_revision'])
        from .notifications import notify
        notify(seed,'application',app.pk,f'application:{app.pk}:revision:{listing.content_revision}')
    return app
