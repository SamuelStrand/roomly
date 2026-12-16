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
ROOMLY_PUBLIC_URL = f"https://{ALLOWED_HOSTS[0]}"

EMAIL_HOST_PASSWORD = config("ROOMLY_RESEND_API_KEY", default="").strip()
ROOMLY_EMAIL_ENABLED = bool(EMAIL_HOST_PASSWORD)

if ROOMLY_EMAIL_ENABLED:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = "smtp.resend.com"
    EMAIL_HOST_USER = "resend"
    EMAIL_PORT = 2465
    EMAIL_USE_SSL = True
    EMAIL_TIMEOUT = 30
    DEFAULT_FROM_EMAIL = (
        config("ROOMLY_EMAIL_FROM", default="").strip()
        or "Roomly <noreply@roomly.emilkalimullin.com>"
    )
else:
    EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"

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
