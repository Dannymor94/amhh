import os
SECRET_KEY = 'synthetic-only-test-key-not-for-deploy'
INSTALLED_APPS = ['django.contrib.contenttypes', 'django.contrib.auth', 'django.contrib.sessions', 'spike']
DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql', 'NAME': os.getenv('PGDATABASE','amhh'), 'USER': os.getenv('PGUSER','amhh'), 'PASSWORD': os.getenv('PGPASSWORD','synthetic'), 'HOST': os.getenv('PGHOST','127.0.0.1'), 'PORT': os.getenv('PGPORT','5432')}}
USE_TZ = True
TIME_ZONE = 'UTC'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

ROOT_URLCONF = 'spike.urls'
ALLOWED_HOSTS = ['localhost', 'testserver']
MIDDLEWARE = [
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
]
# These are intentionally synthetic settings, not deploy settings.

TEMPLATES = [{
    'BACKEND':'django.template.backends.django.DjangoTemplates',
    'APP_DIRS':True,
    'OPTIONS':{'context_processors':['django.template.context_processors.request','django.contrib.auth.context_processors.auth','spike.notice_context.unread_notices']},
}]

LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/login/'
AUTH_PASSWORD_VALIDATORS = [
    {'NAME':'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME':'django.contrib.auth.password_validation.MinimumLengthValidator','OPTIONS':{'min_length':12}},
    {'NAME':'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME':'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
LANGUAGE_CODE = 'ru'

# LiveServerTestCase's WSGI file handlers require nonempty URL prefixes.
STATIC_URL = '/static/'
MEDIA_URL = '/media/'
