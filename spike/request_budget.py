"""Bounded application request admission, not a network/perimeter DDoS defense."""
import hashlib
import hmac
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

class RequestBudget:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request):
        try:
            delay=consume(*policy(request.user,request.method))
        except DatabaseError:
            return refuse(503,'Сервис временно недоступен.',5)
        if delay is not None: return refuse(429,'Слишком много запросов. Повторите позже.',delay)
        return self.get_response(request)
