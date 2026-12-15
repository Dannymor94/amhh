"""Disposable CI only. No external traffic or production credentials."""
import os
if (os.environ.get('GITHUB_ACTIONS')!='true'
        or os.environ.get('AMHH_PRODUCTION_LAB')!='synthetic-only'
        or os.environ.get('DJANGO_SETTINGS_MODULE')!='spike.production_settings'):
    raise SystemExit('DISPOSABLE_CI_ONLY')
import django
django.setup()
from django.conf import settings
from django.test import Client
from urllib.parse import urlencode

headers={'HTTP_HOST':'amhh.example.test','HTTP_X_FORWARDED_PROTO':'https',
         'HTTP_X_AMHH_PROXY':settings.PRODUCTION_PROXY_TOKEN,'HTTP_X_AMHH_CLIENT_IP':'192.0.2.21'}
client=Client(enforce_csrf_checks=True)
assert client.get('/login/',HTTP_HOST='amhh.example.test').status_code==403
assert client.get('/login/',**dict(headers,HTTP_X_FORWARDED_PROTO='https,http')).status_code==403
response=client.get('/login/',**headers)
assert response.status_code==200, response.status_code
assert response['Cache-Control']=='no-store'
assert 'noindex' in response['X-Robots-Tag']
assert response['Strict-Transport-Security'].startswith('max-age=')
assert response['Referrer-Policy']=='same-origin'
assert response['X-Frame-Options']=='DENY'
assert 'Выберите демонстрационную роль'.encode() not in response.content
assert client.cookies['csrftoken']['secure']
assert client.cookies['csrftoken']['httponly']
data=urlencode({'username':'synthetic_full_candidate','password':'Synthetic-runtime!493',
                'csrfmiddlewaretoken':client.cookies['csrftoken'].value})
def login(origin):
    return client.post('/login/',data,content_type='application/x-www-form-urlencoded',
                       HTTP_ORIGIN=origin,**headers)
assert login('https://foreign.example.test').status_code==403
response=login('https://amhh.example.test')
assert response.status_code==302, response.status_code
assert client.cookies['sessionid']['secure']
assert client.cookies['sessionid']['httponly']
assert client.get('/',**headers).status_code==200
assert client.get('/',**dict(headers,HTTP_HOST='amhh.example.test:444')).status_code==403
assert client.post('/support/',{'body':'fixture'},HTTP_ORIGIN='https://amhh.example.test',**headers).status_code==415
# New self-registration must work on the actual restricted runtime and proxy perimeter.
from spike.models import Member,Notification
signup=Client(enforce_csrf_checks=True)
assert signup.get('/register/',**headers).status_code==200
payload={'first_name':'Synthetic self member','username':'synthetic_perimeter_self','password1':'Synthetic-runtime!493','password2':'Synthetic-runtime!493','csrfmiddlewaretoken':signup.cookies['csrftoken'].value}
def register(data,extra):
    return signup.post('/register/',urlencode(data),content_type='application/x-www-form-urlencoded',HTTP_ORIGIN='https://amhh.example.test',**dict(headers,**extra))
assert register(payload,{'HTTP_X_AMHH_CLIENT_IP':''}).status_code==503
assert register(dict(payload,password2='different'),{'HTTP_X_AMHH_CLIENT_IP':'192.0.2.61'}).status_code==200
assert not Member.objects.filter(user__username=payload['username']).exists()
assert register(payload,{'HTTP_X_AMHH_CLIENT_IP':'192.0.2.61'}).status_code==302
m=Member.objects.get(user__username=payload['username'])
assert m.active and m.role=='member' and m.unit==0 and m.registration_reviewed_at is None
assert signup.get('/for-you/',**headers).status_code==200
assert signup.get('/membership/new/',**headers).status_code==404
assert Notification.objects.filter(kind='new_member',object_id=m.pk).count()==1
print('PROD_COMPOSED_PERIMETER_PASS proxy/origin/cookies/csrf/demo/body/runtime/self_signup')

# Exercise separate admission pools through the composed runtime, not only
# mocked middleware. One noisy signup client must retain login access.
noisy=Client(enforce_csrf_checks=True)
noisy_headers=dict(headers,HTTP_X_AMHH_CLIENT_IP='192.0.2.75')
assert noisy.get('/register/',**noisy_headers).status_code==200
bad=dict(payload,username='synthetic_signup_noise',password2='different',csrfmiddlewaretoken=noisy.cookies['csrftoken'].value)
for _ in range(6):
    assert noisy.post('/register/',urlencode(bad),content_type='application/x-www-form-urlencoded',HTTP_ORIGIN='https://amhh.example.test',**noisy_headers).status_code==200
assert noisy.post('/register/',urlencode(bad),content_type='application/x-www-form-urlencoded',HTTP_ORIGIN='https://amhh.example.test',**noisy_headers).status_code==429
assert not Member.objects.filter(user__username=bad['username']).exists()
assert noisy.get('/login/',**noisy_headers).status_code==200
valid={'username':'synthetic_full_candidate','password':'Synthetic-runtime!493','csrfmiddlewaretoken':noisy.cookies['csrftoken'].value}
assert noisy.post('/login/',urlencode(valid),content_type='application/x-www-form-urlencoded',HTTP_ORIGIN='https://amhh.example.test',**noisy_headers).status_code==302
assert noisy.get('/',**noisy_headers).status_code==200
print('MVP_FAIR_ADMISSION_RUNTIME_PASS signup_cap=1 same_client_login=1 no_account_on_invalid=1')
