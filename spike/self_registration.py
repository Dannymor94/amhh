"""Immediate ordinary access; admin review is advisory, never an access gate."""
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import connection,transaction,IntegrityError
from django.utils import timezone
from .models import Member
from .services import Rejected,lock_members
from .admission_policy import current,evidence
from .notifications import notify
from .role_barrier import try_role_lock

DAILY_LIMIT=60
SIGNUP_LOCK=7412220

class RegistrationBusy(Rejected): pass

@transaction.atomic
def register(name,username,password,confirmation,*,policy_digest=None,rules=False,notice=False,adult=False):
    if not isinstance(name,str) or not 1<=len(name.strip())<=120 or any(ord(c)<32 for c in name):
        raise Rejected('invalid name')
    if not isinstance(username,str) or not 1<=len(username)<=150:
        raise Rejected('invalid login')
    if not isinstance(password,str) or len(password)>1024 or password!=confirmation:
        raise Rejected('password mismatch')
    acceptance=evidence(current(),policy_digest,rules,notice,adult)
    # Serialize registration globally, not unrelated application requests.
    if not try_role_lock(exclusive=False): raise RegistrationBusy('role change in progress')
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_xact_lock(%s)',[SIGNUP_LOCK])
        if not cur.fetchone()[0]: raise RegistrationBusy('registration in progress')
    now=timezone.now()
    if Member.objects.filter(self_registered_at__gt=now-timedelta(days=1)).count()>=DAILY_LIMIT:
        raise RegistrationBusy('daily registration cap')
    admins=list(Member.objects.filter(active=True,role='central_admin',user__is_active=True).order_by('pk').values_list('pk',flat=True))
    if not admins: raise RegistrationBusy('no accountable administrator')
    User=get_user_model()
    user=User(username=username,first_name=name.strip())
    user.full_clean(exclude=['password'],validate_unique=False)
    validate_password(password,user)
    try:
        with transaction.atomic():
            user=User.objects.create_user(username=username,first_name=name.strip(),password=password)
    except IntegrityError:
        raise Rejected('registration unavailable')
    member=Member.objects.create(user=user,unit=0,role='member',active=True,self_registered_at=now,
        registration_policy_version=acceptance.get('admission_version',''),
        registration_policy_digest=acceptance.get('admission_digest',''),
        registration_adult_declared=acceptance.get('adult_declared',False))
    for admin in admins:
        notify(admin,'new_member',member.pk,f'new-member:{member.pk}')
    return member

def review_target(actor,target):
    admin=lock_members(actor)[actor]
    if admin.role!='central_admin' or actor==target: raise Rejected('not authorized')
    item=Member.objects.filter(pk=target,self_registered_at__isnull=False,minimized_at__isnull=True).select_related('user').first()
    if item is None or item.role!='member' or not item.user_id: raise Rejected('not found')
    return item

@transaction.atomic
def details(actor,target):
    item=review_target(actor,target)
    return {'id':item.pk,'name':item.user.first_name,'username':item.user.username,
        'registered_at':item.self_registered_at,'reviewed_at':item.registration_reviewed_at,
        'active':item.active}

@transaction.atomic
def mark_reviewed(actor,target):
    rows={m.pk:m for m in Member.objects.select_for_update().filter(pk__in={actor,target}).order_by('pk')}
    if actor==target or set(rows)!={actor,target}: raise Rejected('not authorized')
    a,t=rows[actor],rows[target]
    if not a.active or a.role!='central_admin' or not t.active or t.role!='member' or t.minimized_at is not None or not t.self_registered_at:
        raise Rejected('not authorized')
    if t.registration_reviewed_at is None:
        t.registration_reviewed_at=timezone.now()
        t.save(update_fields=['registration_reviewed_at'])
        from .admin_actions import append
        append(actor,'registration_reviewed',target)

@transaction.atomic
def review_queue(actor,page=1):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    from .paging import page_rows
    return page_rows(Member.objects.filter(active=True,role='member',self_registered_at__isnull=False,
        registration_reviewed_at__isnull=True,minimized_at__isnull=True).order_by('-self_registered_at','-pk')
        .values('id','user__first_name','user__username','self_registered_at'),30,page)
