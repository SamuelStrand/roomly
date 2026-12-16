import os

from decouple import config

from settings.base import *

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.path.join(BASE_DIR, "db.sqlite3"),
    },
}

if config("ROOMLY_USE_POSTGRES", default=False, cast=bool):
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("ROOMLY_POSTGRES_DB"),
        "USER": config("ROOMLY_POSTGRES_USER"),
        "PASSWORD": config("ROOMLY_POSTGRES_PASSWORD"),
        "HOST": config("ROOMLY_POSTGRES_HOST"),
        "PORT": config("ROOMLY_POSTGRES_PORT"),
    }


EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "roomly@example.test"
ROOMLY_EMAIL_ENABLED = config("ROOMLY_EMAIL_ENABLED", default=True, cast=bool)
ROOMLY_PUBLIC_URL = config("ROOMLY_PUBLIC_URL", default="http://localhost:5173")
