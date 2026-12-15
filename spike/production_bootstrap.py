"""One-time initial administrator creation. Offline operator only, no HTTP route."""
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import connection,transaction
from .models import Member
from .services import Rejected
from .role_barrier import try_role_lock

BOOTSTRAP_LOCK=7412221

@transaction.atomic
def initial_admin(name,username,password,confirmation):
    if not isinstance(name,str) or not 1<=len(name.strip())<=120 or any(ord(c)<32 for c in name):
        raise Rejected('invalid name')
    if not isinstance(username,str) or not 1<=len(username)<=150:
        raise Rejected('invalid login')
    if not isinstance(password,str) or not 1<=len(password)<=1024 or password!=confirmation:
        raise Rejected('password mismatch')
    if not try_role_lock(exclusive=True):
        raise Rejected('active requests; stop web and worker')
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_xact_lock(%s)',[BOOTSTRAP_LOCK])
        if not cur.fetchone()[0]: raise Rejected('bootstrap in progress')
    User=get_user_model()
    if Member.objects.exists() or User.objects.exists():
        raise Rejected('bootstrap requires empty account tables')
    user=User(username=username,first_name=name.strip())
    user.full_clean(exclude=['password'],validate_unique=False)
    validate_password(password,user)
    user=User.objects.create_user(username=username,first_name=name.strip(),password=password,
        is_staff=False,is_superuser=False)
    return Member.objects.create(user=user,unit=1,role='central_admin',active=True)
