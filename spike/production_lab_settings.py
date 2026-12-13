"""Disposable CI only. Never a production settings entrypoint."""
import os
from django.core.exceptions import ImproperlyConfigured

if (os.environ.get('GITHUB_ACTIONS') != 'true'
        or os.environ.get('AMHH_PRODUCTION_LAB') != 'synthetic-only'
        or os.environ.get('PGHOST') != '127.0.0.1'
        or os.environ.get('PGPORT') != '5432'
        or os.environ.get('PGDATABASE') != 'amhh'):
    raise ImproperlyConfigured('disposable PostgreSQL CI required')
role = os.environ.get('PGUSER')
password = os.environ.get('PGPASSWORD')
if (role,password) not in {
    ('amhh_migrate','synthetic-migration-only'),
    ('amhh_app','synthetic-runtime-only'),
}:
    raise ImproperlyConfigured('synthetic dedicated role required')

from .settings import *

DATABASES = {'default': {
    'ENGINE': 'spike.production_backend' if role == 'amhh_app' else 'django.db.backends.postgresql',
    'NAME':'amhh','USER':role,'PASSWORD':password,'HOST':'127.0.0.1','PORT':'5432',
    'CONN_MAX_AGE':0,
    'OPTIONS':{'connect_timeout':5,'sslmode':'disable',
        'options':'-c statement_timeout=15000 -c lock_timeout=5000 -c idle_in_transaction_session_timeout=30000 -c search_path=public'},
}}
DEBUG=False
DEMO_ROLE_CHOOSER=False
DATA_UPLOAD_MAX_MEMORY_SIZE=65536
DATA_UPLOAD_MAX_NUMBER_FIELDS=128
DATA_UPLOAD_MAX_NUMBER_FILES=0
MIDDLEWARE=['spike.request_budget.BodyLimit','spike.role_barrier.RoleBarrier',
    *MIDDLEWARE,'spike.request_budget.RequestBudget']
