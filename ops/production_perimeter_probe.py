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
         'HTTP_X_AMHH_PROXY':settings.PRODUCTION_PROXY_TOKEN}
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
print('PROD_COMPOSED_PERIMETER_PASS proxy/origin/cookies/csrf/demo/body/runtime')
