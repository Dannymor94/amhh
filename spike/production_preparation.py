"""Explicit native-host preparation contract, not web activation."""
import os
import pwd
from django.core.exceptions import ImproperlyConfigured

def require_offline_host(env):
    # The deployment operator must separately authorize these operations.
    # Do not impersonate CI or reuse a staging identity.
    if (env.get('AMHH_PRODUCTION_MODE')!='offline-preparation'
            or env.get('GITHUB_ACTIONS') or env.get('AMHH_PRODUCTION_LAB')
            or os.geteuid()==0 or pwd.getpwuid(os.geteuid()).pw_name!='amhh'
            or env.get('PGHOST')!='127.0.0.1' or env.get('PGPORT')!='5432'
            or env.get('AMHH_PRODUCTION_ORIGIN')!='https://amhh.vnedrum.ru'):
        raise ImproperlyConfigured('offline preparation requires dedicated native AM HH operator context')
