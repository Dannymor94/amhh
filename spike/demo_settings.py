"""Closed synthetic demo only; never use for real member data."""
import os
import re
from urllib.parse import urlsplit
from .settings import *

def required(name,min_length=1):
    value=os.environ.get(name,'')
    if len(value)<min_length or '\n' in value or '\r' in value:
        raise RuntimeError(f'missing or invalid {name}')
    return value

if os.getenv('AMHH_DEMO')!='synthetic-only':
    raise RuntimeError('explicit synthetic demo opt-in required')
SECRET_KEY=required('AMHH_SECRET_KEY',50)
DEMO_PROXY_TOKEN=required('AMHH_PROXY_TOKEN',43)
origin=required('AMHH_DEMO_ORIGIN')
parsed=urlsplit(origin)
if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment or not re.fullmatch(r'[a-z0-9.-]+',parsed.hostname):
    raise RuntimeError('exact HTTPS demo origin required')
ALLOWED_HOSTS=[parsed.hostname]
CSRF_TRUSTED_ORIGINS=[origin]
if DATABASES['default']['NAME']!='amhh_demo' or DATABASES['default']['HOST'] not in {'localhost','127.0.0.1','::1'}:
    raise RuntimeError('isolated loopback demo DB required')
for key in ('PGDATABASE','PGHOST','PGPORT','PGUSER','PGPASSWORD'):
    required(key)
DEBUG=False
DEMO_ROLE_CHOOSER=True
SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https')
SECURE_SSL_REDIRECT=True
SESSION_COOKIE_SECURE=True
SESSION_COOKIE_HTTPONLY=True
CSRF_COOKIE_SECURE=True
CSRF_COOKIE_HTTPONLY=True
SESSION_COOKIE_SAMESITE='Lax'
CSRF_COOKIE_SAMESITE='Lax'
SESSION_COOKIE_AGE=3600
SECURE_HSTS_SECONDS=300
SECURE_CONTENT_TYPE_NOSNIFF=True
# Native same-origin form POSTs must keep their Origin/Referer for CSRF checks.
SECURE_REFERRER_POLICY='same-origin'
X_FRAME_OPTIONS='DENY'
MIDDLEWARE=['spike.demo_gate.ProxyGate','django.middleware.security.SecurityMiddleware',*MIDDLEWARE,'django.middleware.clickjacking.XFrameOptionsMiddleware']

# A private short-lived origin must not preload HSTS or affect sibling domains.
# Retain a positive HSTS header and all other deploy checks.
SILENCED_SYSTEM_CHECKS=['security.W005','security.W021']
