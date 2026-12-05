"""Bounded DB-backed authentication failure throttle for synthetic staging."""
import hashlib
import hmac
import math
import unicodedata
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from .models import AuthAttemptBucket

BUCKETS=16384
LIMIT=10
WINDOW=timedelta(minutes=15)

def bucket_for(username):
    normalized=unicodedata.normalize('NFKC',str(username).strip()[:150]).casefold()
    digest=hmac.new(settings.SECRET_KEY.encode(),b'amhh-auth-v1:'+normalized.encode(),hashlib.sha256).digest()
    return int.from_bytes(digest[:4],'big')%BUCKETS

@transaction.atomic
def guarded_attempt(username,attempt):
    # Bounded cardinality, no plaintext identifiers or passwords persisted.
    key=bucket_for(username)
    AuthAttemptBucket.objects.get_or_create(bucket=key,defaults={'window_started':timezone.now()})
    row=AuthAttemptBucket.objects.select_for_update().get(bucket=key)
    now=timezone.now()
    if now>=row.window_started+WINDOW:
        row.window_started=now
        row.failures=0
    if row.failures>=LIMIT:
        response=HttpResponse('Слишком много попыток. Повторите позже.',status=429)
        response['Retry-After']=str(max(1,math.ceil((row.window_started+WINDOW-now).total_seconds())))
        response['Cache-Control']='no-store'
        return response
    # Hold the per-bucket lock through authentication; concurrent failures
    # cannot all pass an earlier stale count. Django handles password checking.
    response=attempt()
    row.failures=0 if response.status_code==302 or getattr(response,'amhh_auth_success',False) else row.failures+1
    row.save(update_fields=['window_started','failures'])
    return response
