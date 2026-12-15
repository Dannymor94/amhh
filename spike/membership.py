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

INVITE_TTL=timedelta(days=7)
MAX_LIVE_INVITES=20
MAX_DAILY_INVITES=30
UNUSED_RETENTION=timedelta(days=30)

class InvitationLimit(Rejected): pass

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

@transaction.atomic
def issue(actor,unit):
    member=lock_members(actor)[actor]
    if type(unit) is not int or not 1<=unit<=2147483647:
        raise Rejected('invalid unit')
    if not can_verify(member.active,member.role,member.unit,unit):
        raise Rejected('not authorized')
    now=timezone.now()
    issued=Invitation.objects.filter(issuer=member)
    if issued.filter(used_by__isnull=True,expires_at__gt=now).count()>=MAX_LIVE_INVITES:
        raise InvitationLimit('outstanding invitation limit')
    # Expiry is fixed at creation (seven days), never extended by a service.
    if issued.filter(expires_at__gt=now+INVITE_TTL-timedelta(days=1)).count()>=MAX_DAILY_INVITES:
        raise InvitationLimit('daily invitation limit')
    token=secrets.token_urlsafe(32)
    Invitation.objects.create(issuer=member,unit=unit,digest=digest(token),expires_at=now+INVITE_TTL)
    return token

@transaction.atomic
def register(token,username,password,*,policy_digest=None,rules=False,notice=False,adult=False):
    from .admission_policy import current,evidence
    acceptance=evidence(current(),policy_digest,rules,notice,adult)
    if not isinstance(token,str) or not 20<=len(token)<=100:
        raise Rejected('invalid invitation')
    entry=Invitation.objects.filter(digest=digest(token)).values('issuer_id').first()
    if not entry: raise Rejected('invalid invitation')
    issuer=lock_members(entry['issuer_id'])[entry['issuer_id']]
    invite=Invitation.objects.select_for_update().filter(digest=digest(token),issuer=issuer).first()
    if invite is None or invite.used_by_id or invite.expires_at<=timezone.now() or not can_verify(issuer.active,issuer.role,issuer.unit,invite.unit):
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
    if acceptance:
        for key,value in acceptance.items(): setattr(invite,key,value)
        invite.admission_at=timezone.now()
    invite.save(update_fields=['used_by',*acceptance.keys(),*(['admission_at'] if acceptance else [])])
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
    if member.role=='unit_representative': qs=qs.filter(unit=member.unit) if member.unit>0 else qs.none()
    return list(qs.order_by('pk').values('id','unit','user__username')[:50])


@transaction.atomic
def managed_members(actor,page=1):
    from .paging import page_rows
    a=lock_members(actor)[actor]
    if a.role not in {'central_admin','unit_representative'}: raise Rejected('not authorized')
    qs=Member.objects.filter(active=True,role='member').exclude(pk=actor)
    if a.role=='unit_representative': qs=qs.filter(unit=a.unit) if a.unit>0 else qs.none()
    return page_rows(qs.order_by('pk').values('id','unit','user__username'),30,page)


@transaction.atomic
def prune_unused_invites(now,limit=50):
    if type(limit) is not int or not 1<=limit<=500: raise ValueError('invalid limit')
    # Only long-expired unused tokens, never evidence of admission.
    qs=Invitation.objects.filter(used_by__isnull=True,expires_at__lt=now-UNUSED_RETENTION)
    ids=list(qs.select_for_update(skip_locked=True).order_by('pk').values_list('pk',flat=True)[:limit])
    return qs.filter(pk__in=ids).delete()[0]
