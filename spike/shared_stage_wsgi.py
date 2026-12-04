import os
from django.core.exceptions import ImproperlyConfigured
if os.getenv('DJANGO_SETTINGS_MODULE')!='spike.shared_stage_settings':
    raise ImproperlyConfigured('explicit shared staging settings required')
from django.core.wsgi import get_wsgi_application
application=get_wsgi_application()
