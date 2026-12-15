"""Private synthetic stage for the existing platform; never real production."""
import os
from django.core.exceptions import ImproperlyConfigured

if os.getenv('AMHH_PLATFORM_STAGE')!='synthetic-only':
    raise ImproperlyConfigured('explicit platform synthetic staging opt-in required')
from .release_candidate_settings import *
from .production_config import web_config

# Shared stage DB name/role, TLS and read-only identity guard remain mandatory.
# Use the exact-origin production-shaped perimeter for the web process.
env=dict(os.environ,AMHH_PRODUCTION_ORIGIN=os.environ['AMHH_STAGE_ORIGIN'])
globals().update(web_config(env))
MIDDLEWARE=['spike.production_gate.ProductionProxyGate',*MIDDLEWARE[1:]]
REQUIRE_FEEDBACK_NONCE=True
SILENCED_SYSTEM_CHECKS=[]

# Caddy must overwrite this header; do not trust user-supplied forwarding data.
REQUIRE_SIGNUP_PROXY_IP=True

FAIR_ANONYMOUS_BUDGET=True
