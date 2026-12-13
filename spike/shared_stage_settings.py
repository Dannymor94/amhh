"""Persistent synthetic staging on a pre-provisioned shared PostgreSQL. Not production."""
import os,re
from pathlib import Path
from urllib.parse import urlsplit
from django.core.exceptions import ImproperlyConfigured
from .settings import *

def required(name,min_length=1):
    value=os.environ.get(name,'')
    if len(value)<min_length or any(c in value for c in ('\n','\r','\x00')):
        raise ImproperlyConfigured('missing or invalid '+name)
    return value

if os.getenv('AMHH_SHARED_STAGE')!='synthetic-only':
    raise ImproperlyConfigured('explicit shared synthetic staging opt-in required')
SECRET_KEY=required('AMHH_SECRET_KEY',50)
DEMO_PROXY_TOKEN=required('AMHH_PROXY_TOKEN',43)
origin=required('AMHH_STAGE_ORIGIN')
parsed=urlsplit(origin)
if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment or not re.fullmatch(r'[a-z0-9][a-z0-9.-]*',parsed.hostname):
    raise ImproperlyConfigured('exact HTTPS staging origin required')
# Validate port eagerly; no implicit defaults for DB credentials.
if parsed.port is not None and not 1<=parsed.port<=65535:
    raise ImproperlyConfigured('invalid origin port')
# libpq reads environment variables not supplied explicitly by Django.
# Reject alternate address/service/options sources, even when a host is present.
allowed_pg={'PGHOST','PGPORT','PGDATABASE','PGUSER','PGPASSWORD','PGSSLMODE','PGSSLROOTCERT'}
if any(k.startswith('PG') and k not in allowed_pg for k in os.environ):
    raise ImproperlyConfigured('unexpected libpq environment setting')
host=required('PGHOST')
port=required('PGPORT')
name=required('PGDATABASE')
user=required('PGUSER')
password=required('PGPASSWORD')
if name!='amhh_stage' or user!='amhh_stage_app':
    raise ImproperlyConfigured('dedicated staging database and role required')
if not re.fullmatch(r'[a-zA-Z0-9.-]+',host) or not port.isdecimal() or not 1<=int(port)<=65535:
    raise ImproperlyConfigured('invalid DB endpoint')
sslmode=required('PGSSLMODE')
opts={'connect_timeout':5,'sslmode':sslmode,'gssencmode':'disable',
      'options':'-c statement_timeout=15000 -c lock_timeout=5000 -c idle_in_transaction_session_timeout=30000 -c search_path=public',
      'application_name':'amhh-stage'}
if sslmode=='verify-full':
    ca=Path(required('PGSSLROOTCERT'))
    if not ca.is_absolute() or not ca.is_file():
        raise ImproperlyConfigured('explicit readable DB CA required')
    opts['sslrootcert']=str(ca)
elif sslmode!='disable' or host not in {'localhost','127.0.0.1'}:
    raise ImproperlyConfigured('network database requires verify-full TLS')
DATABASES={'default':{'ENGINE':'spike.shared_backend','NAME':name,'USER':user,'PASSWORD':password,
    'HOST':host,'PORT':port,'OPTIONS':opts,'CONN_MAX_AGE':0}}
ALLOWED_HOSTS=[parsed.hostname]
CSRF_TRUSTED_ORIGINS=[origin]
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
# Cross-origin navigation still sends no referrer.
SECURE_REFERRER_POLICY='same-origin'
X_FRAME_OPTIONS='DENY'
MIDDLEWARE=['spike.demo_gate.ProxyGate','django.middleware.security.SecurityMiddleware',*MIDDLEWARE,'django.middleware.clickjacking.XFrameOptionsMiddleware']
SILENCED_SYSTEM_CHECKS=['security.W005','security.W021']
