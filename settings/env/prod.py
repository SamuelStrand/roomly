from decouple import Csv, config
from django.core.exceptions import ImproperlyConfigured

from settings.base import *

DEBUG = False
ALLOWED_HOSTS: list[str] = config("ROOMLY_ALLOWED_HOSTS", cast=Csv())

if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "ROOMLY_ALLOWED_HOSTS must list explicit production hosts.",
    )

# Serve Django on a private interface behind the trusted HTTPS proxy.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = config("ROOMLY_HSTS_SECONDS", default=3600, cast=int)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

ROOMLY_EMAIL_ENABLED = False

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("ROOMLY_POSTGRES_DB", cast=str),
        "USER": config("ROOMLY_POSTGRES_USER", cast=str),
        "PASSWORD": config("ROOMLY_POSTGRES_PASSWORD", cast=str),
        "HOST": config("ROOMLY_POSTGRES_HOST", cast=str),
        "PORT": config("ROOMLY_POSTGRES_PORT", cast=int),
    },
}
