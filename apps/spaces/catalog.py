import logging
from typing import Any
from uuid import uuid4

from django.core.cache import cache
from django.utils import translation
from redis.exceptions import RedisError

from apps.abstracts.translations import get_translated_value
from apps.spaces.models import Space

logger = logging.getLogger(__name__)

CATALOG_TTL = 60 * 10
CATALOG_GENERATION_KEY = "spaces:catalog:generation"


def catalog_key(generation: str, language: str) -> str:
    """Cache key of one catalog snapshot: one per generation and language."""
    return f"spaces:catalog:{generation}:{language}"


def current_generation() -> str:
    """Return the current catalog generation, create it on the first read."""
    generation: str | None = cache.get(CATALOG_GENERATION_KEY)
    if generation is None:
        cache.add(CATALOG_GENERATION_KEY, uuid4().hex, timeout=None)
        generation = cache.get(CATALOG_GENERATION_KEY)
    return generation


def new_generation() -> str:
    """Start a new generation: old snapshots are no longer read."""
    generation: str = uuid4().hex
    cache.set(CATALOG_GENERATION_KEY, generation, timeout=None)
    return generation


def build_catalog() -> list[dict[str, Any]]:
    """Active rooms with building, type and equipment in the active language."""
    rooms = (
        Space.objects.filter(is_active=True)
        .select_related("building", "space_type")
        .prefetch_related("equipment")
        .order_by("building__name", "number", "pk")
    )
    return [
        {
            "id": room.pk,
            "name": get_translated_value(instance=room, field_name="name"),
            "number": room.number,
            "floor": room.floor,
            "capacity": room.capacity,
            "building": {
                "id": room.building_id,
                "name": get_translated_value(instance=room.building, field_name="name"),
            },
            "space_type": {
                "id": room.space_type_id,
                "name": get_translated_value(
                    instance=room.space_type, field_name="name"
                ),
            },
            "equipment": [
                {
                    "id": equipment.pk,
                    "name": get_translated_value(instance=equipment, field_name="name"),
                }
                for equipment in room.equipment.all()
            ],
        }
        for room in rooms
    ]


def get_catalog(expected_generation: str | None = None) -> list[dict[str, Any]] | None:
    """
    Return the catalog snapshot from Redis, or build it and save it.

    The database is used when Redis is not available. A refresh task passes
    expected_generation: if the catalog changed again, it stops and returns None.
    """
    key: str | None = None
    try:
        generation = current_generation()
        if expected_generation is not None and expected_generation != generation:
            return None
        key = catalog_key(generation=generation, language=translation.get_language())
        cached: list[dict[str, Any]] | None = cache.get(key)
        if cached is not None:
            return cached
    except RedisError:
        logger.warning("Could not read the room catalog cache")
        if expected_generation is not None:
            return None
        key = None

    catalog = build_catalog()
    if key is not None:
        try:
            cache.set(key, catalog, timeout=CATALOG_TTL)
        except RedisError:
            logger.warning("Could not write the room catalog cache")
    return catalog
