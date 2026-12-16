import logging
from typing import Any

from django.db import transaction
from django.db.models import Model
from django.db.models.signals import post_delete, post_save
from redis.exceptions import RedisError

from apps.abstracts.dispatch import enqueue_on_commit
from apps.spaces.catalog import new_generation
from apps.spaces.models import Building, Equipment, Space, SpaceEquipment, SpaceType
from apps.spaces.tasks import refresh_catalog_cache

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
CATALOG_MODELS = (Building, SpaceType, Equipment, Space, SpaceEquipment)


def catalog_changed(sender: type[Model], using: str, **kwargs: Any) -> None:
    """After the commit, start a new catalog generation and queue a refresh."""
    if kwargs.get("raw"):
        return

    def invalidate() -> None:
        """Runs only if the transaction was committed."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                generation = new_generation()
            except RedisError:
                logger.warning(
                    "Catalog invalidation failed model=%s attempt=%s",
                    sender._meta.label,
                    attempt,
                )
                continue
            enqueue_on_commit(
                refresh_catalog_cache,
                event_id=f"catalog:{generation}",
                args=(generation,),
                using=using,
            )
            return

    transaction.on_commit(invalidate, using=using, robust=True)


for catalog_model in CATALOG_MODELS:
    post_save.connect(catalog_changed, sender=catalog_model)
    post_delete.connect(catalog_changed, sender=catalog_model)
