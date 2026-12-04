import os
from django.core.exceptions import ImproperlyConfigured
if os.getenv('DJANGO_SETTINGS_MODULE')!='spike.release_candidate_settings':
    raise ImproperlyConfigured('explicit release candidate settings required')
from django.core.wsgi import get_wsgi_application
application=get_wsgi_application()
