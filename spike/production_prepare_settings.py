"""Offline production preparation. No HTTP routes; not admission authorization."""
import os
from django.core.exceptions import ImproperlyConfigured
from .production_preparation import require_offline_host
require_offline_host(os.environ)
from .settings import *
from .production_config import db_config,web_config

DATABASES={'default':db_config(os.environ,purpose='runtime')}
globals().update(web_config(os.environ))
ROOT_URLCONF='spike.production_maintenance_urls'
MIDDLEWARE=[]
