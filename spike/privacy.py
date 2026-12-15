"""Synthetic self-service access and request intake, not an erasure engine."""
from django.db import transaction
from django.db.models import Q,Case,When,Value
from django.utils import timezone
from . import models as m
from .services import Rejected,lock_members
from .paging import page_rows

PAGE_SIZE=100
# Explicit allowlist: never serialize auth hashes, code/nonce/digests, raw event
# payloads, other people's messages/reviews, admin notes or session data.
SECTIONS={
    'admission':(m.Invitation,'used_by_id',('id','unit','admission_version','admission_digest','adult_declared','admission_at')),
    'avatars':(m.Avatar,'member_id',('id','kind','png','updated_at')),
    'resume_draft':(m.ResumeDraft,'member_id',('id','data','step','updated_at')),
    'profile':(m.Profile,'member_id',('id','resume_experience','resume_education','resume_projects','desired_salary','headline','summary','experience','interests','region','display_name','education','portfolio','work_format','employer_name','employer_about','employer_discoverable','reputation_opt_in','contact_opt_in','moderation_hidden','discoverable','recommendations_opt_in','open_until','revision')),
    'listings':(m.Listing,'owner_id',('id','kind','intent','format','title','description','company_name','employer_linked','price_text','duration_text','region','pay_mode','pay_unit','pay_min','pay_max','moderation_hidden','status','capacity','expires_at','revision')),
    'applications':(m.Application,'member_id',('id','listing_id','body','status')),
    'application_messages':(m.ApplicationMessage,'sender_id',('id','application_id','body','created_at')),
    'candidate_invites_sent':(m.CandidateInvitation,'listing__owner_id',('id','listing_id','listing_content_revision','status','created_at')),
    'candidate_invites_received':(m.CandidateInvitation,'candidate_id',('id','listing_id','listing_content_revision','status','created_at')),
    'messages':(m.Message,'sender_id',('id','agreement_id','body','created_at')),
    'reviews':(m.Review,'author_id',('id','agreement_id','score','body','aggregate_consent','created_at')),
    'confirmations':(m.Confirmation,'member_id',('id','agreement_id','revision','evidence')),
    'milestones':(m.AgreementMilestone,'proposed_by_id',('id','agreement_id','title','due_date','status','revision','created_at','updated_at')),
    'cancellations':(m.CancellationProposal,'proposed_by_id',('id','agreement_id','revision','reason','status','created_at','decided_at')),
    'terms':(m.TermsRevision,'proposed_by_id',('id','agreement_id','revision','text','status')),
    'approvals':(m.TermsApproval,'member_id',('id','proposal_id')),
    'initiatives':(m.Initiative,'author_id',('id','title','description','status','created_at')),
    'votes':(m.InitiativeVote,'member_id',('id','initiative_id')),
    'groups':(m.LearningGroup,'organizer_id',('id','title','description','status','capacity','minimum','start_on','end_on','schedule','topic','revision','closure_reason')),
    'interests':(m.GroupInterest,'member_id',('id','group_id','state','queued_at')),
    'gratitude':(m.Gratitude,'member_id',('id','agreement_id','created_at')),
    'ticket_handoffs':(m.TicketHandoff,'source_id',('id','ticket_id','reason','automatic','created_at')),
    'support':(m.SupportTicket,'author_id',('id','category','body','final_reply','replied_at','status','created_at')),
    'notifications':(m.Notification,'member_id',('id','kind','object_id','created_at','read_at')),
    'subscriptions':(m.MarketSubscription,'member_id',('id','skill__name','intent','format','next_scan_at')),
    'recurrences':(m.RecurringNeed,'listing__owner_id',('id','listing_id','interval_days','revision','next_due')),
    'favorites':(m.FavoriteListing,'member_id',('id','listing_id','created_at')),
    'saved_searches':(m.SavedSearch,'member_id',('id','query','kind','side','format','region','pay_mode','pay_unit','pay_min','pay_max','created_at')),
    'handover_sent':(m.AdminHandover,'source_id',('id','status','created_at','expires_at','decided_at')),
    'handover_received':(m.AdminHandover,'target_id',('id','status','created_at','expires_at','decided_at')),
    'contact_blocks':(m.ContactBlock,'owner_id',('id','target_id','created_at')),
    'contact_requests':(m.ContactRequest,'sender_id',('id','body','status','created_at','updated_at')),
    'contact_replies':(m.ContactRequest,'recipient_id',('id','reply','status','created_at','updated_at')),
    'requests':(m.PrivacyRequest,'member_id',('id','status','created_at','updated_at','acknowledged_at')),
    'review_grants':(m.InitiativeReviewGrant,'reviewer_id',('id','initiative_id','expires_at','revoked_at','created_at')),
    'initiative_reviews':(m.InitiativeAcceptance,'reviewer_id',('id','initiative_id','decision','reason','created_at')),
    'content_appeals':(m.ContentAppeal,'ticket__author_id',('id','source_id','ticket_id','decision','resolved_at')),
    'appeals':(m.TicketAppeal,'ticket__author_id',('id','source_id','ticket_id','decision','reason','resolved_at')),
}

def own_member(user_id,*,lock=False):
    # A revoked/pending member still has access to their own authored records
    # after authenticating. Does not confer market membership or administrator access.
    qs=m.Member.objects.filter(user_id=user_id,user__is_active=True)
    if lock: qs=qs.select_for_update(of=('self',))
    member=qs.first()
    if member is None: raise Rejected('not found')
    return member

@transaction.atomic
def export_section(user_id,section,after):
    member=own_member(user_id,lock=True)
    if section not in SECTIONS and section!='account': raise Rejected('invalid section')
    if type(after) is not int or after<0 or after>9223372036854775807: raise Rejected('invalid cursor')
    if section=='account':
        user=member.user
        rows=[{'username':user.username,'email':user.email,'first_name':user.first_name,'last_name':user.last_name,'joined':user.date_joined,'member_id':member.pk,'unit':member.unit,'role':member.role,'active':member.active,'self_registered_at':member.self_registered_at,'registration_reviewed_at':member.registration_reviewed_at,'registration_policy_version':member.registration_policy_version,'registration_policy_digest':member.registration_policy_digest,'registration_adult_declared':member.registration_adult_declared}] if after==0 else []
        return {'section':section,'rows':rows,'next_after':None}
    model,owner,fields=SECTIONS[section]
    rows=list(model.objects.filter(**{owner:member.pk},pk__gt=after).order_by('pk').values(*fields)[:PAGE_SIZE+1])
    more=len(rows)>PAGE_SIZE
    rows=rows[:PAGE_SIZE]
    if section=='avatars':
        from base64 import b64encode
        for row in rows: row['png']=b64encode(bytes(row['png'])).decode('ascii')
    if section in {'profile','listings'}:
        relation='profile__pk' if section=='profile' else 'listing__pk'
        for row in rows:
            row['skills']=list(m.Skill.objects.filter(**{relation:row['id']}).order_by('name').values_list('name',flat=True)[:20])
    return {'section':section,'rows':rows,'next_after':rows[-1]['id'] if more else None}

@transaction.atomic
def change_request(user_id,action,pk=None):
    member=own_member(user_id,lock=True)
    if action=='request':
        existing=m.PrivacyRequest.objects.filter(member=member,status__in=['requested','acknowledged']).first()
        if existing: return existing
        return m.PrivacyRequest.objects.create(member=member)
    if action=='cancel':
        row=m.PrivacyRequest.objects.select_for_update().filter(member=member,pk=pk,status__in=['requested','acknowledged']).first()
        if row is None: raise Rejected('not found')
        row.status='cancelled'
        row.save(update_fields=['status','updated_at'])
        return row
    raise Rejected('invalid action')

@transaction.atomic
def own_requests(user_id,page=1):
    member=own_member(user_id,lock=True)
    return page_rows(m.PrivacyRequest.objects.filter(member=member).order_by('-pk'),30,page)

@transaction.atomic
def admin_requests(actor,page=1):
    member=lock_members(actor)[actor]
    if member.role!='central_admin': raise Rejected('not authorized')
    return page_rows(m.PrivacyRequest.objects.exclude(member_id=actor).filter(status__in=['requested','acknowledged','minimized']).order_by(Case(When(status='minimized',then=Value(1)),default=Value(0)),'created_at','pk').values('id','member_id','status','created_at','acknowledged_at'),30,page)

@transaction.atomic
def acknowledge(actor,pk):
    member=lock_members(actor)[actor]
    if member.role!='central_admin': raise Rejected('not authorized')
    row=m.PrivacyRequest.objects.select_for_update().filter(pk=pk,status='requested').exclude(member_id=actor).first()
    if row is None: raise Rejected('not found')
    row.status='acknowledged'
    row.acknowledged_by=member
    row.acknowledged_at=timezone.now()
    row.save(update_fields=['status','acknowledged_by','acknowledged_at','updated_at'])
    from .admin_actions import append
    append(actor,'privacy_acknowledged',row.pk)
    return row
