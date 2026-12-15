"""Dedicated migration settings, disposable acceptance only in this revision."""
import os
from django.core.exceptions import ImproperlyConfigured

if os.environ.get('AMHH_PRODUCTION_MODE')=='offline-preparation':
    from .production_preparation import require_offline_host
    require_offline_host(os.environ)
elif (os.environ.get('AMHH_PRODUCTION_MODE')!='synthetic-acceptance'
        or os.environ.get('GITHUB_ACTIONS')!='true'
        or os.environ.get('AMHH_PRODUCTION_LAB')!='synthetic-only'
        or os.environ.get('PGHOST')!='127.0.0.1'
        or os.environ.get('PGPORT')!='5432'):
    raise ImproperlyConfigured('production maintenance admission remains blocked')

from .settings import *
from .production_config import db_config

DATABASES={'default':db_config(os.environ,purpose='migration')}
DEBUG=False
DEMO_ROLE_CHOOSER=False
# No web service should use this settings module or its credential.
ROOT_URLCONF='spike.production_maintenance_urls'
MIDDLEWARE=[]
