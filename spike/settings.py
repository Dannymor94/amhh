import os
SECRET_KEY = 'synthetic-only-test-key-not-for-deploy'
INSTALLED_APPS = ['django.contrib.contenttypes', 'spike']
DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql', 'NAME': os.getenv('PGDATABASE','amhh'), 'USER': os.getenv('PGUSER','amhh'), 'PASSWORD': os.getenv('PGPASSWORD','synthetic'), 'HOST': os.getenv('PGHOST','127.0.0.1'), 'PORT': os.getenv('PGPORT','5432')}}
USE_TZ = True
TIME_ZONE = 'UTC'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
MIGRATION_MODULES = {'spike': None}
