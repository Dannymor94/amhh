"""Lock current account credentials for sensitive HTTP operations.

Called inside guarded_attempt's transaction: throttle bucket, Member, User.
Do not use this single-member helper ahead of a multi-member operation.
"""
from django.contrib.auth import get_user_model,HASH_SESSION_KEY
from django.db import connection
from django.utils.crypto import constant_time_compare
from .models import Member
from .services import Rejected

def locked_account(request,*,active_member=False):
    if not connection.in_atomic_block:
        raise RuntimeError('credential guard requires a transaction')
    if not request.user.is_authenticated: raise Rejected('not authorized')
    uid=request.user.pk
    member=Member.objects.select_for_update().filter(user_id=uid).first()
    if member is None or (active_member and not member.active): raise Rejected('not authorized')
    user=get_user_model().objects.select_for_update().filter(pk=uid,is_active=True).first()
    if user is None or not constant_time_compare(request.session.get(HASH_SESSION_KEY,'') or '',user.get_session_auth_hash()):
        raise Rejected('session changed')
    return member,user
