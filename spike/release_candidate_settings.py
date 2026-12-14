"""Production-shaped, closed synthetic acceptance only. No real-data entry point."""
import os
from django.core.exceptions import ImproperlyConfigured
if os.getenv('AMHH_RELEASE_CANDIDATE')!='synthetic-only':
    raise ImproperlyConfigured('explicit closed synthetic release candidate required')
from .shared_stage_settings import *
DEMO_ROLE_CHOOSER=False
REQUIRE_FEEDBACK_NONCE=True
DATA_UPLOAD_MAX_MEMORY_SIZE=65536
DATA_UPLOAD_MAX_NUMBER_FIELDS=128
DATA_UPLOAD_MAX_NUMBER_FILES=0
MIDDLEWARE=[MIDDLEWARE[0],'spike.request_budget.BodyLimit','spike.role_barrier.RoleBarrier',*MIDDLEWARE[1:],'spike.request_budget.RequestBudget']
