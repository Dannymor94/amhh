"""Bounded application request admission, not a network/perimeter DDoS defense."""
import hashlib
import hmac
import ipaddress
import math
import re
from datetime import timedelta
from django.conf import settings
from django.db import DatabaseError,transaction
from django.http import HttpResponse
from django.utils import timezone
from .models import RequestBudgetBucket

BODY_MAX=65536
QUERY_MAX=4096
WINDOW=timedelta(seconds=60)
BUCKETS=16384
SAFE={'GET','HEAD','OPTIONS'}

def refuse(status,message,retry=None):
    response=HttpResponse(message,status=status)
    response['Cache-Control']='no-store'
    if retry is not None: response['Retry-After']=str(retry)
    return response

class BodyLimit:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request):
        raw=request.META.get('CONTENT_LENGTH','')
        if len(request.META.get('QUERY_STRING',''))>QUERY_MAX or len(request.path)>QUERY_MAX:
            return refuse(414,'Запрос слишком длинный.')
        if raw and not re.fullmatch(r'[0-9]{1,10}',str(raw)):
            return refuse(400,'Недопустимый размер запроса.')
        if not raw and request.method not in SAFE:
            return refuse(411,'Требуется размер запроса.')
        if raw and int(raw)>BODY_MAX:
            return refuse(413,'Запрос слишком большой.')
        if request.method not in SAFE and request.content_type not in {'application/x-www-form-urlencoded','application/json',''}:
            return refuse(415,'Формат запроса не поддерживается.')
        return self.get_response(request)

def policy(user,method):
    write=method not in SAFE
    if not user.is_authenticated: return (1,30) if write else (0,120)
    digest=hmac.new(settings.SECRET_KEY.encode(),f'amhh-request-v1:{user.pk}'.encode(),hashlib.sha256).digest()
    bucket=int.from_bytes(digest[:4],'big')%BUCKETS
    return (2+BUCKETS+bucket,60) if write else (2+bucket,120)

@transaction.atomic
def consume(key,limit):
    now=timezone.now()
    RequestBudgetBucket.objects.get_or_create(bucket=key,defaults={'window_started':now})
    row=RequestBudgetBucket.objects.select_for_update().get(bucket=key)
    now=timezone.now()
    if now>=row.window_started+WINDOW:
        row.window_started=now
        row.used=0
    if row.used>=limit:
        return max(1,math.ceil((row.window_started+WINDOW-now).total_seconds()))
    row.used+=1
    row.save(update_fields=['window_started','used'])
    return None

# Separate reserved global pools prevent signup traffic from consuming login
# and recovery capacity. Bucket ranges never overlap authenticated traffic.
# Fixed cardinality; collisions and shared NAT remain conservative limits.
ANON_GROUPS={'signup':0,'login':1,'recovery':2,'other':3}
ANON_WRITE_LIMITS={'signup':6,'login':10,'recovery':6,'other':10}
ANON_BASE=2+3*BUCKETS  # reserve the legacy standalone signup bucket range
ANON_GLOBAL_BASE=ANON_BASE+8*BUCKETS

def anonymous_group(path):
    if path in {'/register/','/signup/'}: return 'signup'
    if path=='/login/': return 'login'
    if path=='/account/recover/': return 'recovery'
    return 'other'

def client_identity(request):
    raw=request.META.get('HTTP_X_AMHH_CLIENT_IP') if getattr(settings,'REQUIRE_SIGNUP_PROXY_IP',False) else request.META.get('REMOTE_ADDR')
    if not isinstance(raw,str) or len(raw)>64 or '%' in raw: raise ValueError('invalid client address')
    address=ipaddress.ip_address(raw)
    if isinstance(address,ipaddress.IPv6Address) and address.ipv4_mapped:
        address=address.ipv4_mapped
    if isinstance(address,ipaddress.IPv6Address):
        return b'6'+ipaddress.IPv6Network((address,64),strict=False).network_address.packed
    return b'4'+address.packed

def anonymous_policies(request):
    group=anonymous_group(request.path_info)
    write=request.method not in SAFE
    slot=2*ANON_GROUPS[group]+int(write)
    digest=hmac.new(settings.SECRET_KEY.encode(),b'amhh-anon-budget-v2:'+client_identity(request),hashlib.sha256).digest()
    bucket=int.from_bytes(digest[:4],'big')%BUCKETS
    return ((ANON_BASE+slot*BUCKETS+bucket,ANON_WRITE_LIMITS[group] if write else 30),
            (ANON_GLOBAL_BASE+slot,30 if write else 120))

def anonymous_client_limit(request):
    return consume(*anonymous_policies(request)[0])

class RequestBudget:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request):
        try:
            if not request.user.is_authenticated and getattr(settings,'FAIR_ANONYMOUS_BUDGET',False):
                client,aggregate=anonymous_policies(request)
                delay=consume(*client)
                if delay is None:
                    delay=consume(*aggregate)
                if delay is None:
                    request.amhh_anonymous_budget_checked=True
            else:
                delay=consume(*policy(request.user,request.method))
        except ValueError:
            return refuse(503,'Сервис временно недоступен.',5)
        except DatabaseError:
            return refuse(503,'Сервис временно недоступен.',5)
        if delay is not None: return refuse(429,'Слишком много запросов. Повторите позже.',delay)
        return self.get_response(request)
