from decouple import config
from django.core.exceptions import ImproperlyConfigured

LOCAL_ENV_ID = "local"
PROD_ENV_ID = "prod"
ENV_IDS = (LOCAL_ENV_ID, PROD_ENV_ID)

ENV_ID: str = config("ROOMLY_ENV_ID", cast=str)
SECRET_KEY: str = config("ROOMLY_SECRET_KEY", cast=str)

# ---------------------------------------
# Redis
#
REDIS_HOST = config("ROOMLY_REDIS_HOST", cast=str)
REDIS_PORT = config("ROOMLY_REDIS_PORT", cast=int)
REDIS_CACHE_URL= config(
    "ROOMLY_REDIS_CACHE_URL",
    default="redis://127.0.0.1:6379/0"
)
RATE_REDIS_URL=config(
    "ROOMLY_RATE_REDIS_URL",
    default="redis://127.0.0.1:6379/1"
)
CELERY_BROKER_URL=config(
    "ROOMLY_CELERY_BROKER_URL",
    default="redis://127.0.0.1:6379/2"
)
REDIS_KEY_PREFIX = config(
    "ROOMLY_REDIS_KEY_PREFIX",
    default=f"roomly:{ENV_ID}"
)
REDIS_SOCKET_TIMEOUT=config(
    "ROOMLY_REDIS_SOCKET_TIMEOUT",
    default=2.0,
    cast=float
)
RATE_KEY_PREFIX = f"{REDIS_KEY_PREFIX}:rate"

if ENV_ID not in ENV_IDS:
    raise ImproperlyConfigured(
        "ROOMLY_ENV_ID must be either 'local' or 'prod'.",
    )

if not SECRET_KEY.strip():
    raise ImproperlyConfigured("ROOMLY_SECRET_KEY must not be empty.")
