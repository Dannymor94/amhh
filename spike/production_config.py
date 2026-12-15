"""Production configuration contract only; importing this does not enable service."""
import re
from pathlib import Path
from urllib.parse import urlsplit
from django.core.exceptions import ImproperlyConfigured

ALLOWED_PG={'PGHOST','PGPORT','PGDATABASE','PGUSER','PGPASSWORD','PGSSLMODE','PGSSLROOTCERT'}
ROLES={'runtime':'amhh_app','migration':'amhh_migrate'}
DNS=re.compile(r'(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*')

def required(env,key,minimum=1):
    value=env.get(key,'')
    if not isinstance(value,str) or len(value)<minimum or any(c in value for c in ('\x00','\n','\r')):
        raise ImproperlyConfigured('missing or invalid '+key)
    return value

def port_number(raw):
    if not re.fullmatch(r'[0-9]{1,5}',raw) or not 1<=int(raw)<=65535 or str(int(raw))!=raw:
        raise ImproperlyConfigured('invalid endpoint port')
    return int(raw)

def db_config(env,*,purpose):
    if purpose not in ROLES: raise ImproperlyConfigured('unknown database purpose')
    if any(key.startswith('PG') and key not in ALLOWED_PG for key in env):
        raise ImproperlyConfigured('unexpected libpq environment setting')
    name=required(env,'PGDATABASE')
    user=required(env,'PGUSER')
    host=required(env,'PGHOST')
    port=port_number(required(env,'PGPORT'))
    password=required(env,'PGPASSWORD',20)
    if name!='amhh' or user!=ROLES[purpose]:
        raise ImproperlyConfigured('dedicated production database and role required')
    if not DNS.fullmatch(host):
        raise ImproperlyConfigured('invalid single database endpoint')
    if password.lower().startswith(('synthetic','change-me','changeme','placeholder','example','generate')):
        raise ImproperlyConfigured('test or placeholder database credential rejected')
    sslmode=required(env,'PGSSLMODE')
    opts={'connect_timeout':5,'sslmode':sslmode,'gssencmode':'disable',
          'options':'-c statement_timeout=15000 -c lock_timeout=5000 -c idle_in_transaction_session_timeout=30000 -c search_path=public',
          'application_name':'amhh-'+purpose}
    if sslmode=='verify-full':
        ca=Path(required(env,'PGSSLROOTCERT'))
        if not ca.is_absolute() or not ca.is_file():
            raise ImproperlyConfigured('explicit database CA file required')
        opts['sslrootcert']=str(ca)
    elif sslmode!='disable' or host not in {'localhost','127.0.0.1'} or 'PGSSLROOTCERT' in env:
        raise ImproperlyConfigured('network database requires verify-full TLS')
    return {'ENGINE':'spike.production_backend' if purpose=='runtime' else 'django.db.backends.postgresql',
            'NAME':name,'USER':user,'PASSWORD':password,'HOST':host,'PORT':str(port),
            'OPTIONS':opts,'CONN_MAX_AGE':0}

def web_config(env):
    origin=required(env,'AMHH_PRODUCTION_ORIGIN')
    try:
        parts=urlsplit(origin)
        host=parts.hostname
        port=parts.port
    except ValueError:
        raise ImproperlyConfigured('invalid HTTPS origin') from None
    if not host or not DNS.fullmatch(host) or '.' not in host or parts.scheme!='https' or parts.username or parts.password:
        raise ImproperlyConfigured('exact HTTPS production origin required')
    canonical='https://'+host
    if port is not None:
        port_number(str(port))
        if port!=443: canonical+=':'+str(port)
    if origin!=canonical:
        raise ImproperlyConfigured('canonical HTTPS origin required')
    key=required(env,'AMHH_SECRET_KEY',50)
    proxy=required(env,'AMHH_PROXY_TOKEN',43)
    if key==proxy or any(v.lower().startswith(('synthetic','django-insecure','change-me','changeme','placeholder','example','generate')) for v in (key,proxy)):
        raise ImproperlyConfigured('distinct non-placeholder service secrets required')
    return {'SECRET_KEY':key,'PRODUCTION_PROXY_TOKEN':proxy,'PRODUCTION_ORIGIN':canonical,
            'ALLOWED_HOSTS':[host],'CSRF_TRUSTED_ORIGINS':[canonical],
            'DEBUG':False,'DEMO_ROLE_CHOOSER':False,
            'SECURE_PROXY_SSL_HEADER':('HTTP_X_FORWARDED_PROTO','https'),
            'SECURE_SSL_REDIRECT':True,'SESSION_COOKIE_SECURE':True,'SESSION_COOKIE_HTTPONLY':True,
            'CSRF_COOKIE_SECURE':True,'CSRF_COOKIE_HTTPONLY':True,
            'SESSION_COOKIE_SAMESITE':'Lax','CSRF_COOKIE_SAMESITE':'Lax',
            'SESSION_COOKIE_AGE':3600,'SECURE_HSTS_SECONDS':300,
            'SECURE_CONTENT_TYPE_NOSNIFF':True,'SECURE_REFERRER_POLICY':'same-origin',
            'X_FRAME_OPTIONS':'DENY','DATA_UPLOAD_MAX_MEMORY_SIZE':65536,
            'DATA_UPLOAD_MAX_NUMBER_FIELDS':128,'DATA_UPLOAD_MAX_NUMBER_FILES':0}
