"""Production-shaped configuration. Native admission requires explicit release-specific approval."""
import os
from django.core.exceptions import ImproperlyConfigured

REAL_MVP=os.environ.get('AMHH_PRODUCTION_MODE')=='real-mvp'
if REAL_MVP:
    from .production_activation import require_real_host
    MVP_ADMISSION_POLICY=require_real_host(os.environ)
    MVP_ADMISSION_REQUIRED=True
elif (os.environ.get('AMHH_PRODUCTION_MODE')!='synthetic-acceptance'
        or os.environ.get('GITHUB_ACTIONS')!='true'
        or os.environ.get('AMHH_PRODUCTION_LAB')!='synthetic-only'
        or os.environ.get('PGHOST')!='127.0.0.1'
        or os.environ.get('PGPORT')!='5432'
        or os.environ.get('AMHH_PRODUCTION_ORIGIN')!='https://amhh.example.test'):
    raise ImproperlyConfigured('production admission remains blocked')

from .settings import *
from .production_config import db_config,web_config

DATABASES={'default':db_config(os.environ,purpose='runtime')}
globals().update(web_config(os.environ))
MIDDLEWARE=['spike.production_gate.ProductionProxyGate',
    'django.middleware.security.SecurityMiddleware',
    'spike.request_budget.BodyLimit','spike.role_barrier.RoleBarrier',
    *MIDDLEWARE,'spike.request_budget.RequestBudget',
    'django.middleware.clickjacking.XFrameOptionsMiddleware']
SILENCED_SYSTEM_CHECKS=['security.W005','security.W021']

# Native feedback requests must have a stable submission identity in production.
REQUIRE_FEEDBACK_NONCE=True

REQUIRE_SIGNUP_PROXY_IP=True

FAIR_ANONYMOUS_BUDGET=True
