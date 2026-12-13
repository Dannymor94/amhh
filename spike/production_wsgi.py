import os
from django.core.exceptions import ImproperlyConfigured
if os.environ.get('DJANGO_SETTINGS_MODULE')!='spike.production_settings':
    raise ImproperlyConfigured('explicit production runtime settings required')
from django.core.wsgi import get_wsgi_application
application=get_wsgi_application()
