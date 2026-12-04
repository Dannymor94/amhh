"""Object-scoped delegation and independent acceptance; no deployment authority."""
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from .models import Initiative,Agreement,Member,InitiativeReviewGrant,InitiativeAcceptance
from .services import lock_members,Rejected
from .community import text_value

def completed_seed(pk):
    item=Initiative.objects.filter(pk=pk,status='published',listing__isnull=False).values('author_id','listing_id','listing__owner_id').first()
    if not item: raise Rejected('not found')
    agreements=list(Agreement.objects.filter(application__listing_id=item['listing_id']).values('id','status','application__member_id')[:2])
    if len(agreements)!=1 or agreements[0]['status']!='completed': raise Rejected('task not completed')
    row=agreements[0]
    return item,row,{item['author_id'],item['listing__owner_id'],row['application__member_id']}

def lock_task(pk,seed,agreement):
    item=Initiative.objects.select_for_update().filter(pk=pk,status='published',author_id=seed['author_id'],listing_id=seed['listing_id']).first()
    if not item: raise Rejected('changed task')
    row=Agreement.objects.select_for_update().filter(pk=agreement['id'],status='completed',application__listing_id=item.listing_id,application__member_id=agreement['application__member_id']).first()
    if row is None or InitiativeAcceptance.objects.filter(initiative=item).exists(): raise Rejected('not reviewable')
    return item,row

@transaction.atomic
def grant_review(actor,pk,reviewer,days):
    if type(days) is not int or not 1<=days<=30 or actor==reviewer: raise Rejected('invalid grant')
    seed,agreement,conflicts=completed_seed(pk)
    members=lock_members(actor,reviewer)
    if members[actor].role!='central_admin' or reviewer in conflicts: raise Rejected('not authorized')
    item,row=lock_task(pk,seed,agreement)
    if InitiativeReviewGrant.objects.filter(initiative=item,revoked_at__isnull=True).exists(): raise Rejected('revoke existing grant first')
    grant=InitiativeReviewGrant.objects.create(initiative=item,grantor_id=actor,reviewer_id=reviewer,expires_at=timezone.now()+timedelta(days=days))
    from .admin_actions import append
    append(actor,'initiative_review_granted',grant.pk)
    from .notifications import notify
    notify(reviewer,'initiative_review',item.pk,f'initiative-review:{grant.pk}')
    return grant

@transaction.atomic
def revoke_review(actor,pk,grant_id):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    item=Initiative.objects.select_for_update().filter(pk=pk).first()
    if item is None: raise Rejected('not found')
    row=InitiativeReviewGrant.objects.select_for_update().filter(pk=grant_id,initiative=item,revoked_at__isnull=True).first()
    if row is None: raise Rejected('stale grant')
    row.revoked_at=timezone.now()
    row.save(update_fields=['revoked_at'])
    from .admin_actions import append
    append(actor,'initiative_review_revoked',row.pk)

@transaction.atomic
def assess(actor,pk,grant_id,decision,reason):
    if decision not in {'accepted','changes_requested'}: raise Rejected('invalid decision')
    reason=text_value(reason,2000)
    seed,agreement,conflicts=completed_seed(pk)
    if actor in conflicts: raise Rejected('conflict of interest')
    grant_seed=InitiativeReviewGrant.objects.filter(pk=grant_id,initiative_id=pk,reviewer_id=actor).values('grantor_id').first() if grant_id else None
    if grant_id and grant_seed is None: raise Rejected('invalid grant')
    members=lock_members(actor,*([grant_seed['grantor_id']] if grant_seed else []))
    if not grant_seed and members[actor].role!='central_admin': raise Rejected('not authorized')
    item,row=lock_task(pk,seed,agreement)
    grant=None
    if grant_seed:
        grant=InitiativeReviewGrant.objects.select_for_update().filter(pk=grant_id,initiative=item,reviewer_id=actor,grantor_id=grant_seed['grantor_id'],revoked_at__isnull=True,expires_at__gt=timezone.now()).first()
        if grant is None or members[grant.grantor_id].role!='central_admin': raise Rejected('expired or revoked grant')
    result=InitiativeAcceptance.objects.create(initiative=item,agreement=row,reviewer_id=actor,grant=grant,decision=decision,reason=reason)
    from .admin_actions import append
    append(actor,'initiative_result_reviewed',result.pk)
    return result

@transaction.atomic
def review_page(actor,pk):
    member=lock_members(actor)[actor]
    seed,agreement,conflicts=completed_seed(pk)
    item=Initiative.objects.filter(pk=pk).values('id','title','description').get()
    result=InitiativeAcceptance.objects.filter(initiative_id=pk).values('decision','reason','created_at').first()
    grant=InitiativeReviewGrant.objects.filter(initiative_id=pk,revoked_at__isnull=True).select_related('grantor','reviewer').first()
    valid=bool(grant and grant.expires_at>timezone.now() and grant.grantor.active and grant.grantor.role=='central_admin' and grant.reviewer.active)
    admin=member.role=='central_admin'
    own_grant=grant.pk if valid and grant.reviewer_id==actor else 0
    return {'item':item,'result':result,'admin':admin,'grant':grant if admin else None,'grant_valid':valid if admin else False,
        'can_review':not result and actor not in conflicts and (admin or bool(own_grant)),
        'review_grant':0 if admin else own_grant}
