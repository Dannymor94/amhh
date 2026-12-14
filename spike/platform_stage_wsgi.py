import os
from django.core.exceptions import ImproperlyConfigured
if os.getenv('DJANGO_SETTINGS_MODULE')!='spike.platform_stage_settings':
    raise ImproperlyConfigured('explicit platform stage settings required')
from django.core.wsgi import get_wsgi_application
application=get_wsgi_application()
