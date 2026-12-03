from decouple import Csv, config
from django.core.exceptions import ImproperlyConfigured

LOCAL_ENV_ID = "local"
PROD_ENV_ID = "prod"
ENV_IDS = (LOCAL_ENV_ID, PROD_ENV_ID)

ENV_ID: str = config("ROOMLY_ENV_ID", cast=str)
SECRET_KEY: str = config("ROOMLY_SECRET_KEY", cast=str)

# Redis
REDIS_HOST: str = config("ROOMLY_REDIS_HOST", default="127.0.0.1")
REDIS_PORT: int = config("ROOMLY_REDIS_PORT", default=6379, cast=int)
REDIS_CACHE_URL: str = config(
    "ROOMLY_REDIS_CACHE_URL",
    default=f"redis://{REDIS_HOST}:{REDIS_PORT}/0",
)
RATE_REDIS_URL: str = config(
    "ROOMLY_RATE_REDIS_URL",
    default=f"redis://{REDIS_HOST}:{REDIS_PORT}/1",
)
CELERY_BROKER_URL: str = config(
    "ROOMLY_CELERY_BROKER_URL",
    default=f"redis://{REDIS_HOST}:{REDIS_PORT}/2",
)
REDIS_KEY_PREFIX: str = config(
    "ROOMLY_REDIS_KEY_PREFIX",
    default=f"roomly:{ENV_ID}",
)
REDIS_SOCKET_TIMEOUT: float = config(
    "ROOMLY_REDIS_SOCKET_TIMEOUT",
    default=2.0,
    cast=float,
)
RATE_KEY_PREFIX: str = f"{REDIS_KEY_PREFIX}:rate"

RATE_TRUSTED_PROXIES: list[str] = config(
    "ROOMLY_RATE_TRUSTED_PROXIES",
    default="",
    cast=Csv(),
)

if ENV_ID not in ENV_IDS:
    raise ImproperlyConfigured(
        "ROOMLY_ENV_ID must be either 'local' or 'prod'.",
    )

if not SECRET_KEY.strip():
    raise ImproperlyConfigured("ROOMLY_SECRET_KEY must not be empty.")
