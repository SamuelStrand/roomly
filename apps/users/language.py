import logging

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from apps.users.models import CustomUser

LANGUAGE_CACHE_TTL = 60 * 60
logger = logging.getLogger(__name__)


def language_cache_key(user_id: int) -> str:
    """Return the key for one account's preferred language."""
    return f"users:preferred-language:{user_id}"


def get_preferred_language(user: CustomUser) -> str:
    """Read the cached language and fall back to the saved preference."""
    language = user.preferred_language
    if language not in dict(settings.LANGUAGES):
        language = settings.LANGUAGE_CODE

    key = language_cache_key(user.pk)
    try:
        cached_language = cache.get(key)
        if isinstance(cached_language, str) and cached_language == language:
            return cached_language
        cache.set(key, language, timeout=LANGUAGE_CACHE_TTL)
    except (RedisConnectionError, RedisTimeoutError):
        logger.warning("Could not read or update language cache for %s", user.pk)

    return language


def invalidate_preferred_language_on_commit(user: CustomUser) -> None:
    """Delete the cache entry after the account change is committed."""
    key = language_cache_key(user.pk)

    def delete_language() -> None:
        try:
            cache.delete(key)
        except (RedisConnectionError, RedisTimeoutError):
            logger.warning("Could not invalidate language cache key %s", key)

    transaction.on_commit(delete_language, using=user._state.db, robust=True)


def set_preferred_language(user: CustomUser, language: str) -> None:
    """Validate and save the preference for a persisted account."""
    field = CustomUser._meta.get_field("preferred_language")
    user.preferred_language = field.clean(language, user)
    user.save(update_fields=("preferred_language", "updated_at"))
    invalidate_preferred_language_on_commit(user)
