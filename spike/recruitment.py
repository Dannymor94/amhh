"""Vacancy invitations and private employer workflow; never fabricate applications."""
from datetime import timedelta
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import CandidateInvitation,Listing,Profile,Member,Application
from .services import Rejected,lock_members,apply
from .contacts import blocked
from .notifications import notify
from .search import available_listings,listings
from .paging import page_rows

STAGES={'new','screening','interview'}

def eligible_profile(actor,pk):
    p=Profile.objects.filter(pk=pk,member__active=True,discoverable=True,moderation_hidden=False,contact_opt_in=True).exclude(member_id=actor).first()
    if not p or blocked(actor,p.member_id): raise Rejected('not available')
    return p

@transaction.atomic
def invitation_options(actor,pk):
    lock_members(actor)
    p=eligible_profile(actor,pk)
    rows=available_listings().filter(owner_id=actor,intent='hire').exclude(application__member_id=p.member_id).exclude(candidateinvitation__candidate_id=p.member_id)
    return p,list(rows.order_by('-pk').values('id','title','content_revision')[:100])

@transaction.atomic
def invite(actor,profile_id,listing_id,revision):
    target=Profile.objects.filter(pk=profile_id).values_list('member_id',flat=True).first()
    if target is None or target==actor: raise Rejected('not found')
    lock_members(actor,target)
    p=eligible_profile(actor,profile_id)
    if p.member_id!=target: raise Rejected('not found')
    listing=Listing.objects.select_for_update().filter(pk=listing_id,owner_id=actor,intent='hire').first()
    if not listing or type(revision) is not int or revision!=listing.content_revision or not available_listings().filter(pk=listing.pk).exists(): raise Rejected('not available')
    if Application.objects.filter(listing=listing,member_id=target).exists(): raise Rejected('already applied')
    prior=CandidateInvitation.objects.filter(listing=listing,candidate_id=target).first()
    if prior:
        if prior.status=='pending' and prior.listing_content_revision==revision: return prior
        raise Rejected('already invited')
    if CandidateInvitation.objects.filter(listing__owner_id=actor,created_at__gte=timezone.now()-timedelta(days=1)).count()>=5: raise Rejected('daily invitation limit')
    item=CandidateInvitation.objects.create(listing=listing,candidate_id=target,listing_content_revision=revision)
    notify(target,'candidate_invite',item.pk,f'candidate-invite:{item.pk}')
    return item

@transaction.atomic
def decide(actor,pk,action):
    seed=CandidateInvitation.objects.filter(pk=pk).values('listing_id','listing__owner_id','candidate_id').first()
    if not seed or action not in {'accept','decline','withdraw'}: raise Rejected('not found')
    owner=seed['listing__owner_id']; candidate=seed['candidate_id']
    if actor!=(owner if action=='withdraw' else candidate): raise Rejected('not authorized')
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in={owner,candidate}).order_by('pk')}
    if set(members)!={owner,candidate} or not members[actor].active: raise Rejected('inactive')
    listing=Listing.objects.select_for_update().get(pk=seed['listing_id'])
    item=CandidateInvitation.objects.select_for_update().get(pk=pk)
    if (listing.owner_id,item.candidate_id,item.listing_id)!=(owner,candidate,listing.pk): raise Rejected('stale')
    target={'accept':'accepted','decline':'declined','withdraw':'withdrawn'}[action]
    if item.status==target: return item
    if item.status!='pending': raise Rejected('already decided')
    if action=='accept':
        if not all(m.active for m in members.values()) or blocked(owner,candidate) or not Profile.objects.filter(member_id=candidate,discoverable=True,moderation_hidden=False,contact_opt_in=True).exists() or listing.intent!='hire' or item.listing_content_revision!=listing.content_revision or not available_listings().filter(pk=listing.pk).exists(): raise Rejected('invitation no longer available')
        app=Application.objects.filter(listing=listing,member_id=candidate).first()
        if app:
            if app.status!='pending' or app.listing_content_revision!=listing.content_revision: raise Rejected('existing reply unavailable')
        else:
            apply(listing.pk,candidate,expected_content_revision=listing.content_revision)
    item.status=target
    item.save(update_fields=['status'])
    other=candidate if action=='withdraw' else owner
    if members[other].active: notify(other,'candidate_invite_result',item.pk,f'candidate-invite:{item.pk}:{target}')
    return item

@transaction.atomic
def page(actor,number=1):
    lock_members(actor)
    rows,pager=page_rows(CandidateInvitation.objects.filter(Q(candidate_id=actor)|Q(listing__owner_id=actor)).select_related('listing','listing__owner','candidate').order_by('-pk'),30,number)
    visible=set(listings().filter(pk__in=[r.listing_id for r in rows]).values_list('pk',flat=True))
    available=set(available_listings().filter(pk__in=visible).values_list('pk',flat=True))
    profiles={p.member_id:p for p in Profile.objects.filter(member_id__in=[r.candidate_id for r in rows],member__active=True,discoverable=True,moderation_hidden=False)}
    existing={(a['listing_id'],a['member_id']):a for a in Application.objects.filter(listing_id__in=[r.listing_id for r in rows],member_id=actor).values('listing_id','member_id','status','listing_content_revision')}
    for r in rows:
        app=existing.get((r.listing_id,r.candidate_id))
        reply_ok=app is None or (app['status']=='pending' and app['listing_content_revision']==r.listing.content_revision)
        r.own=r.listing.owner_id==actor
        r.visible=r.own or r.listing_id in visible
        r.profile=profiles.get(r.candidate_id) if r.own else None
        r.can_accept=reply_ok and not r.own and r.status=='pending' and r.listing_id in available and r.listing_content_revision==r.listing.content_revision and r.listing.owner.active and not blocked(r.listing.owner_id,actor) and bool(profiles.get(actor) and profiles[actor].contact_opt_in)
    return rows,pager

@transaction.atomic
def set_stage(actor,pk,expected,stage,revision):
    if expected not in STAGES or stage not in STAGES or type(revision) is not int: raise Rejected('invalid stage')
    seed=Application.objects.filter(pk=pk,listing__owner_id=actor,listing__intent='hire').values('listing_id','member_id').first()
    if not seed: raise Rejected('not found')
    lock_members(actor,seed['member_id'])
    listing=Listing.objects.select_for_update().get(pk=seed['listing_id'])
    app=Application.objects.select_for_update().get(pk=pk)
    if listing.owner_id!=actor or listing.intent!='hire' or app.listing_id!=listing.pk or app.member_id!=seed['member_id'] or app.status!='pending' or app.hiring_stage!=expected or revision!=listing.content_revision or revision!=app.listing_content_revision or not available_listings().filter(pk=listing.pk).exists(): raise Rejected('stale or forbidden')
    app.hiring_stage=stage
    app.save(update_fields=['hiring_stage'])
    return listing.pk
