"""Voluntary transfer, not appointment of additional administrators."""
from datetime import timedelta
import hashlib,hmac
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import Member,AdminHandover,SupportTicket,InitiativeReviewGrant,PrivacyRequest,ContentReport,BudgetPlan
from .services import lock_members,Rejected
from .notifications import notify
from .admin_actions import append
from .paging import page_rows

def verify(member,password):
    if not isinstance(password,str) or not 1<=len(password)<=1024 or not member.user_id: raise Rejected('reauthentication required')
    user=get_user_model().objects.select_for_update().filter(pk=member.user_id,is_active=True).first()
    if not user or not check_password(password,user.password): raise Rejected('reauthentication required')
    return user

def proof(member,user):
    return hmac.new(settings.SECRET_KEY.encode(),f'amhh-handover-v1:{member.pk}:{user.pk}:{user.password}'.encode(),hashlib.sha256).hexdigest()

def obligations(member,now):
    return (BudgetPlan.objects.filter(author=member,status='pending').exists()
        or SupportTicket.objects.filter(assignee=member,status='open').exists()
        or InitiativeReviewGrant.objects.filter(grantor=member,revoked_at__isnull=True,expires_at__gt=now).exists()
        or PrivacyRequest.objects.filter(acknowledged_by=member,status='acknowledged').exists()
        or ContentReport.objects.filter(ticket__assignee=member,decision='hide',restored_at__isnull=True).exists())

@transaction.atomic
def propose(actor,target,password):
    if actor==target or type(target) is not int: raise Rejected('invalid target')
    members=lock_members(actor,target)
    a,t=members[actor],members[target]
    if a.role!='central_admin' or t.role!='member' or not t.user_id or (t.self_registered_at and not t.registration_reviewed_at): raise Rejected('not authorized')
    source_user=verify(a,password)
    source_proof=proof(a,source_user)
    if not get_user_model().objects.filter(pk=t.user_id,is_active=True).exists(): raise Rejected('target unavailable')
    now=timezone.now()
    AdminHandover.objects.filter(source=a,status='pending',expires_at__lte=now).update(status='expired',decided_at=now)
    prior=AdminHandover.objects.filter(source=a,status='pending').first()
    if prior and not hmac.compare_digest(prior.source_proof,source_proof):
        prior.status='expired';prior.decided_at=now
        prior.save(update_fields=['status','decided_at'])
        prior=None
    if prior:
        if prior.target_id==target: return prior
        raise Rejected('cancel current proposal first')
    if obligations(a,now): raise Rejected('resolve outstanding duties first')
    if AdminHandover.objects.filter(source=a,created_at__gt=now-timedelta(days=1)).count()>=5: raise Rejected('daily proposal limit')
    item=AdminHandover.objects.create(source=a,target=t,expires_at=now+timedelta(days=1),source_proof=source_proof)
    append(actor,'handover_proposed',item.pk)
    notify(target,'admin_handover',item.pk,f'handover:{item.pk}:new')
    return item

@transaction.atomic
def decide(actor,pk,action,password):
    if action not in {'accept','decline','cancel'}: raise Rejected('invalid action')
    if action=='accept':
        from .role_barrier import try_role_lock
        if not try_role_lock(exclusive=True): raise Rejected('active requests; retry succession')
    seed=AdminHandover.objects.filter(pk=pk).values('source_id','target_id').first()
    if not seed or actor!=seed['source_id' if action=='cancel' else 'target_id']: raise Rejected('not authorized')
    ids=set(seed.values())
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
    if set(members)!=ids or not members[actor].active: raise Rejected('not authorized')
    actor_user=verify(members[actor],password)
    item=AdminHandover.objects.select_for_update().filter(pk=pk,status='pending').first()
    if not item: raise Rejected('already decided')
    a,t=members[item.source_id],members[item.target_id]
    now=timezone.now()
    if action=='accept':
        if item.expires_at<=now or not a.active or not t.active or a.role!='central_admin' or t.role!='member' or not a.user_id or not t.user_id or (t.self_registered_at and not t.registration_reviewed_at) or obligations(a,now): raise Rejected('transfer unavailable')
        source_user=get_user_model().objects.select_for_update().filter(pk=a.user_id,is_active=True).first()
        if not source_user or not hmac.compare_digest(item.source_proof,proof(a,source_user)): raise Rejected('source credentials changed; new proposal required')
        # Fresh salt on the same verified target password changes the Django
        # session auth hash. Old target sessions and old recovery code fail.
        actor_user.set_password(password)
        actor_user.save(update_fields=['password'])
        from .models import RecoveryCode
        RecoveryCode.objects.filter(member=t).delete()
        # Promote before demotion, same transaction. The count of active
        # administrators never decreases, including sole-admin succession.
        t.role='central_admin';t.support_until=None;t.support_release=False
        t.save(update_fields=['role','support_until','support_release'])
        a.role='member';a.support_until=None;a.support_release=False
        a.save(update_fields=['role','support_until','support_release'])
        item.status='accepted'
    else: item.status='declined' if action=='decline' else 'cancelled'
    item.decided_at=now
    item.save(update_fields=['status','decided_at'])
    append(actor,{'accept':'handover_accepted','decline':'handover_declined','cancel':'handover_cancelled'}[action],item.pk)
    other=t if actor==a.pk else a
    if other.active: notify(other.pk,'admin_handover',item.pk,f'handover:{item.pk}:{item.status}')
    return item

@transaction.atomic
def page(actor,page=1):
    member=lock_members(actor)[actor]
    rows,pager=page_rows(AdminHandover.objects.filter(Q(source_id=actor)|Q(target_id=actor)).order_by('-pk'),30,page)
    now=timezone.now()
    return {'rows':rows,'pager':pager,'actor':actor,'is_admin':member.role=='central_admin','has_duties':member.role=='central_admin' and obligations(member,now),'now':now}
