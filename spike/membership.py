"""Invitation-only prototype, no real member data."""
import hashlib
import secrets
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction, IntegrityError
from django.utils import timezone
from .models import Member, Invitation, MembershipDecision
from .services import lock_members, Rejected
from .policy import can_verify

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

@transaction.atomic
def issue(actor,unit):
    member=lock_members(actor)[actor]
    if type(unit) is not int or not 1<=unit<=2147483647:
        raise Rejected('invalid unit')
    if not can_verify(member.active,member.role,member.unit,unit):
        raise Rejected('not authorized')
    token=secrets.token_urlsafe(32)
    Invitation.objects.create(issuer=member,unit=unit,digest=digest(token),expires_at=timezone.now()+timedelta(days=7))
    return token

@transaction.atomic
def register(token,username,password):
    if not isinstance(token,str) or not 20<=len(token)<=100:
        raise Rejected('invalid invitation')
    entry=Invitation.objects.filter(digest=digest(token)).values('issuer_id').first()
    if not entry: raise Rejected('invalid invitation')
    issuer=lock_members(entry['issuer_id'])[entry['issuer_id']]
    invite=Invitation.objects.select_for_update().get(digest=digest(token))
    if invite.used_by_id or invite.expires_at<=timezone.now() or not can_verify(issuer.active,issuer.role,issuer.unit,invite.unit):
        raise Rejected('invalid invitation')
    User=get_user_model()
    user=User(username=username)
    validate_password(password,user)
    try:
        with transaction.atomic():
            user=User.objects.create_user(username=username,password=password)
    except IntegrityError:
        raise Rejected('registration unavailable')
    member=Member.objects.create(user=user,unit=invite.unit,active=False)
    invite.used_by=member
    invite.save(update_fields=['used_by'])
    return member

@transaction.atomic
def decide(actor,target,approved):
    rows={m.pk:m for m in Member.objects.select_for_update().filter(pk__in={actor,target}).order_by('pk')}
    if actor==target or set(rows)!={actor,target} or type(approved) is not bool:
        raise Rejected('not authorized')
    a,t=rows[actor],rows[target]
    if t.active or t.minimized_at is not None or t.role!='member' or not can_verify(a.active,a.role,a.unit,t.unit):
        raise Rejected('not authorized')
    if not Invitation.objects.filter(used_by=t).exists() or MembershipDecision.objects.filter(member=t).exists():
        raise Rejected('not pending')
    MembershipDecision.objects.create(member=t,reviewer=a,approved=approved)
    if approved:
        t.active=True
        t.save(update_fields=['active'])
    from .admin_actions import append
    append(actor,'membership_approved' if approved else 'membership_rejected',t.pk)
    return t

@transaction.atomic
def pending(actor):
    member=lock_members(actor)[actor]
    if member.role not in {'central_admin','unit_representative'}: raise Rejected('not authorized')
    qs=Member.objects.filter(active=False,minimized_at__isnull=True,role='member',id__in=Invitation.objects.exclude(used_by=None).values('used_by_id')).exclude(id__in=MembershipDecision.objects.values('member_id'))
    if member.role=='unit_representative': qs=qs.filter(unit=member.unit)
    return list(qs.order_by('pk').values('id','unit','user__username')[:50])


@transaction.atomic
def managed_members(actor,page=1):
    from .paging import page_rows
    a=lock_members(actor)[actor]
    if a.role not in {'central_admin','unit_representative'}: raise Rejected('not authorized')
    qs=Member.objects.filter(active=True,role='member').exclude(pk=actor)
    if a.role=='unit_representative': qs=qs.filter(unit=a.unit)
    return page_rows(qs.order_by('pk').values('id','unit','user__username'),30,page)
