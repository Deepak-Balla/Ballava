"""Django settings for Ballava.

Settings come from environment variables, or from a .env file in the project folder
(copy .env.example to .env). Sensible defaults let it run on your own computer with no setup.
"""
import os
import secrets
import sys
from pathlib import Path

from django.utils.csp import CSP
from dotenv import load_dotenv

from . import database

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')


def env_flag(name, default=False):
    return os.environ.get(name, '1' if default else '0').strip().lower() in ('1', 'true', 'yes', 'on')


def env_list(name, default=''):
    return [x.strip() for x in os.environ.get(name, default).split(',') if x.strip()]


DATA_DIR = Path(os.environ.get('DATA_DIR', BASE_DIR / 'data'))
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Turn DEBUG off on a live website (DJANGO_DEBUG=0). It shows error details that strangers must not see.
ON_RENDER = env_flag('RENDER')  # set by the hosting service render.com
DEBUG = env_flag('DJANGO_DEBUG', default=not ON_RENDER)
TESTING = 'pytest' in sys.modules


def _secret_key():
    """Signs sign-in cookies. Set DJANGO_SECRET_KEY, or a random one is made once and kept in the data folder."""
    key = os.environ.get('DJANGO_SECRET_KEY')
    if key:
        return key
    if ON_RENDER:
        raise RuntimeError('Set DJANGO_SECRET_KEY in Render (Environment): its disk is wiped on every restart, which would sign everyone out.')
    path = DATA_DIR / 'secret_key.txt'
    if not path.exists():
        path.write_text(secrets.token_urlsafe(50))
    return path.read_text().strip()


SECRET_KEY = _secret_key()
ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', '*' if DEBUG else 'localhost,127.0.0.1')
CSRF_TRUSTED_ORIGINS = env_list('DJANGO_CSRF_TRUSTED_ORIGINS')
# Your own domain (SITE_DOMAIN=ballava.com): its www address and the address Render gives are allowed too.
SITE_DOMAIN = os.environ.get('SITE_DOMAIN', '').strip().lower().removeprefix('https://').removeprefix('http://').strip('/').removeprefix('www.')
for _host in ([SITE_DOMAIN, 'www.' + SITE_DOMAIN] if SITE_DOMAIN else []) + env_list('RENDER_EXTERNAL_HOSTNAME'):
    ALLOWED_HOSTS.append(_host)
    CSRF_TRUSTED_ORIGINS.append('https://' + _host)

INSTALLED_APPS = [
    'kitchen',  # first, so its version of `createsuperuser` (with the admin password rule) is the one used
    'django.contrib.admin.apps.SimpleAdminConfig',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'whitenoise.runserver_nostatic',
    'django.contrib.staticfiles',
]

MIDDLEWARE = [
    'config.middleware.HealthCheck',
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.csp.ContentSecurityPolicyMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
        'django.template.context_processors.csp',
    ]},
}]

# One database file. Back it up. Change the folder with DATA_DIR.
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': DATA_DIR / 'db.sqlite3',
                         'OPTIONS': {'init_command': 'PRAGMA journal_mode=WAL;', 'transaction_mode': 'IMMEDIATE', 'timeout': 20},
                         # Tests use their own file (never your real data), so each web-server thread gets its own connection.
                         'TEST': {'NAME': DATA_DIR / 'test_db.sqlite3'}}}
# Online, use Postgres instead (a free Supabase project, for example): DATABASE_URL=postgresql://user:password@host:5432/postgres
# Tests never touch it, whatever is in your .env. (TEST_DATABASE_URL runs them on a Postgres of your choice.)
DATABASE_URL = os.environ.get('TEST_DATABASE_URL' if TESTING else 'DATABASE_URL', '').strip()
if DATABASE_URL:
    DATABASES['default'] = database.from_url(DATABASE_URL)
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
# Fridge photos for AI Chef can be up to 8 MB; each API view also sets its own smaller limit.
DATA_UPLOAD_MAX_MEMORY_SIZE = 9 * 1024 * 1024

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
    {'NAME': 'kitchen.validators.AdminMinimumLengthValidator'},
]

# Sign-in lasts 30 days. Session cookies can't be read by page scripts.
SESSION_COOKIE_AGE = 30 * 24 * 60 * 60
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'

# Live website behind https: set DJANGO_SECURE=1.
if env_flag('DJANGO_SECURE', default=ON_RENDER):
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = env_flag('DJANGO_SSL_REDIRECT', default=True)
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30

# Sign-in with Supabase (optional, see kitchen/supabase.py). The first two are public: they go to every browser.
SUPABASE_URL = '' if TESTING else os.environ.get('SUPABASE_URL', '').strip().rstrip('/').removesuffix('/rest/v1').removesuffix('/auth/v1')
SUPABASE_PUBLISHABLE_KEY = '' if TESTING else (os.environ.get('SUPABASE_PUBLISHABLE_KEY') or os.environ.get('SUPABASE_ANON_KEY') or '').strip()
SUPABASE_SECRET_KEY = '' if TESTING else os.environ.get('SUPABASE_SECRET_KEY', '').strip()  # never leaves the server
SUPABASE_AUTH_URL = os.environ.get('SUPABASE_AUTH_URL', '').strip().rstrip('/') or (SUPABASE_URL + '/auth/v1' if SUPABASE_URL else '')
# The Google sign-in client's ID (public). With it, the browser goes to Google itself and comes back here, so Google's
# account chooser names this site rather than the Supabase project. Empty: Google is reached through Supabase.
GOOGLE_CLIENT_ID = '' if TESTING else os.environ.get('GOOGLE_CLIENT_ID', '').strip()

X_FRAME_OPTIONS = 'DENY'
SECURE_REFERRER_POLICY = 'same-origin'
SECURE_CSP = {
    'default-src': [CSP.SELF],
    'connect-src': [CSP.SELF] + (['/'.join(SUPABASE_AUTH_URL.split('/')[:3])] if SUPABASE_AUTH_URL else []),
    'style-src': [CSP.SELF, CSP.UNSAFE_INLINE],
    'img-src': [CSP.SELF, 'data:', 'blob:'],
    'frame-ancestors': [CSP.NONE],
    'base-uri': [CSP.SELF],
    'form-action': [CSP.SELF],
}

LANGUAGE_CODE = 'en-in'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

# The phone app (built from src/ into dist/) is served from the site root.
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
WHITENOISE_ROOT = BASE_DIR / 'dist'
WHITENOISE_INDEX_FILE = True
WHITENOISE_KEEP_ONLY_HASHED_FILES = False
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}

LOGGING = {
    'version': 1, 'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {'kitchen': {'handlers': ['console'], 'level': 'INFO'}},
}

# ---- Ballava options -------------------------------------------------------
# Which AI runs AI Chef: "gemini" (Google, has a free tier) or "claude" (Anthropic). See kitchen/ai.py.
AI_PROVIDER = os.environ.get('AI_PROVIDER', 'claude').strip().lower()
ANTHROPIC_MODEL = os.environ.get('ANTHROPIC_MODEL', 'claude-haiku-5-5')
GEMINI_MODEL = os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash-lite')
AI_RATE_LIMIT = int(os.environ.get('AI_RATE_LIMIT', '10'))
# Dishes that aren't in the recipe book (from Chef's AI, Recipe Studio, a family's own) get a real, freely licensed photo found
# on Wikimedia Commons or Openverse (kitchen/webphotos.py). Only the dish's name is searched. DISH_PHOTO_SEARCH=0 turns it off.
DISH_PHOTO_SEARCH = env_flag('DISH_PHOTO_SEARCH', True) and not TESTING
DISH_PHOTO_USER_AGENT = os.environ.get('DISH_PHOTO_USER_AGENT', 'DishPhotoLookup/1.0 (self-hosted family recipe app)')
SIGNUP_RATE_LIMIT = int(os.environ.get('SIGNUP_RATE_LIMIT', '20'))
# The address other people can open, for links shared on WhatsApp (e.g. https://ballava.example.com).
# Only needed when you use Ballava at localhost, which nobody else can reach.
PUBLIC_URL = os.environ.get('PUBLIC_URL', '').strip().rstrip('/') or ('https://' + SITE_DOMAIN if SITE_DOMAIN else os.environ.get('RENDER_EXTERNAL_URL', '').rstrip('/'))
# Behind a hosting service every visitor seems to come from the same address, so sign-up and voting limits would count
# everyone together. This header, set by the service's own edge, holds the real one. Leave empty when there is no proxy.
CLIENT_IP_HEADER = os.environ.get('CLIENT_IP_HEADER', 'CF-Connecting-IP' if ON_RENDER else '').strip()
# How long Ballava keeps what people do (see kitchen/retention.py). 180 days = 6 months. 0 keeps everything.
DATA_RETENTION_DAYS = int(os.environ.get('DATA_RETENTION_DAYS', '180'))
# Shown on the privacy policy (/privacy): who runs Ballava, and an email for questions about personal data.
SITE_OWNER = os.environ.get('SITE_OWNER', '').strip()
PRIVACY_CONTACT = os.environ.get('PRIVACY_CONTACT', '').strip()
# The app's Play Store page, for the "Get it on Google Play" button on the home page (/about). Empty: no button.
PLAY_STORE_URL = os.environ.get('PLAY_STORE_URL', '').strip()
# Error reports (kitchen/errors.py): with a Sentry project's DSN, errors on the server and in the app's screens are sent there,
# and Sentry emails you. Without it they're only written to the server's log. Never sent: request bodies, cookies or family data.
SENTRY_DSN = '' if TESTING else os.environ.get('SENTRY_DSN', '').strip()

# Phone alerts (Web Push): food about to go off, staples running low, special days. Make the key with
# `python manage.py vapid_keys`. Empty = no phone alerts. VAPID_SUBJECT is how push services can reach you
# (mailto:you@example.com or your site's https address). Alerts go out once a day from REMINDER_HOUR (the family's own
# time); CRON_SECRET lets a scheduler call /api/cron/reminders (README: "Phone alerts").
VAPID_PRIVATE_KEY = '' if TESTING else os.environ.get('VAPID_PRIVATE_KEY', '').strip()
VAPID_SUBJECT = os.environ.get('VAPID_SUBJECT', '').strip()
REMINDER_HOUR = int(os.environ.get('REMINDER_HOUR', '9'))
CRON_SECRET = '' if TESTING else os.environ.get('CRON_SECRET', '').strip()
# Weather picks (kitchen/weather.py): a family that picks its city in Settings gets pakodas on a rainy day and coolers on
# a hot one. The server asks a weather service for that city's forecast (only the city's map position is sent) and keeps
# it for a few hours. By default MET Norway (api.met.no): free, businesses included, and it limits each app, not each
# shared server address. Its terms ask every request to name the app and a contact: WEATHER_CONTACT (an email or web
# address), or else this site's own address (PUBLIC_URL). WEATHER_URL can point at Open-Meteo instead
# (https://api.open-meteo.com/v1/forecast, or a paid plan's address with its key). Empty or off = no weather.
WEATHER_URL = '' if TESTING else os.environ.get('WEATHER_URL', 'https://api.met.no/weatherapi/locationforecast/2.0/compact').strip()
if WEATHER_URL.lower() in ('0', 'off', 'no', 'false'):
    WEATHER_URL = ''
WEATHER_CONTACT = os.environ.get('WEATHER_CONTACT', '').strip()
# Sign-in codes to a mobile number (DEPLOY.md, "Sign-in codes by WhatsApp and SMS"). Each way is on when its keys are set:
# - WhatsApp, from Meta's WhatsApp Cloud API: WHATSAPP_TOKEN (a system user's permanent token), WHATSAPP_PHONE_ID (the
#   sending number's id) and an approved authentication template, WHATSAPP_TEMPLATE, made in the WHATSAPP_LANGUAGES listed
#   (the app's language when the template has it, otherwise the first one).
# - SMS, from Twilio: TWILIO_SID, TWILIO_TOKEN and TWILIO_FROM (a Twilio number, or a Messaging Service id starting MG).
# OTP_DEV_MODE=1 shows the code on screen instead, for a way that isn't set up (your own computer only).
# Codes only go to numbers with these country codes (PHONE_COUNTRY_CODES, default India), so nobody can run up the bill
# with codes sent abroad. None of these are read while tests run (tests switch test mode on themselves), so tests never
# send a real message.
OTP_DEV_MODE = env_flag('OTP_DEV_MODE') and DEBUG and not TESTING


def _secret(name):
    return '' if TESTING else os.environ.get(name, '').strip()


WHATSAPP_TOKEN, WHATSAPP_PHONE_ID = _secret('WHATSAPP_TOKEN'), _secret('WHATSAPP_PHONE_ID')
WHATSAPP_TEMPLATE = os.environ.get('WHATSAPP_TEMPLATE', '').strip() or 'ballava_code'
WHATSAPP_LANGUAGES = [x.strip() for x in os.environ.get('WHATSAPP_LANGUAGES', '').split(',') if x.strip()] or ['en']
WHATSAPP_API = (os.environ.get('WHATSAPP_API', '').strip() or 'https://graph.facebook.com/v24.0').rstrip('/')
TWILIO_SID, TWILIO_TOKEN, TWILIO_FROM = _secret('TWILIO_SID'), _secret('TWILIO_TOKEN'), _secret('TWILIO_FROM')
PHONE_COUNTRY_CODES = [x.strip().lstrip('+') for x in os.environ.get('PHONE_COUNTRY_CODES', '91').split(',') if x.strip().lstrip('+').isdigit()] or ['91']

# Error reports to Sentry (kitchen/errors.py), when SENTRY_DSN is set. RENDER_GIT_COMMIT says which version had the error.
if SENTRY_DSN:
    from kitchen import errors as _errors
    _errors.start(SENTRY_DSN, release=os.environ.get('RENDER_GIT_COMMIT', '')[:12], environment='production' if ON_RENDER else 'local')
