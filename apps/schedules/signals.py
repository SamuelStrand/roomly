import logging
from uuid import uuid4

from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import Signal, receiver
from redis.exceptions import RedisError

from apps.abstracts.dispatch import enqueue_on_commit
from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.schedules.tasks import refresh_room_timetable
from apps.schedules.timetable import generation_key

MAX_ATTEMPTS = 3

logger = logging.getLogger(__name__)


@receiver(pre_save, sender=BlockedPeriod)
def remember_previous_room(
    sender: type[BlockedPeriod],
    instance: BlockedPeriod,
    raw: bool,
    using: str,
    **kwargs: object,
) -> None:
    """Keep the old room ID."""

    if instance.pk and not raw:
        instance.previous_space_id = (
            sender.objects.using(using)
            .filter(pk=instance.pk)
            .values_list("space_id", flat=True)
            .first()
        )


@receiver(post_save, sender=OpeningHours)
@receiver(post_save, sender=BlockedPeriod)
@receiver(post_delete, sender=OpeningHours)
@receiver(post_delete, sender=BlockedPeriod)
def schedule_changed(
    sender: type[OpeningHours] | type[BlockedPeriod],
    instance: OpeningHours | BlockedPeriod,
    using: str,
    signal: Signal,
    **kwargs: object,
) -> None:
    """Update the rooms after a change."""

    if kwargs.get("raw"):
        return

    rooms = {instance.space_id}

    if signal is post_save and sender is BlockedPeriod:
        rooms.add(getattr(instance, "previous_space_id", None))

    def invalidate() -> None:
        """Set a new key and update the timetable."""

        for space_id in sorted(rooms - {None}):
            key = generation_key(space_id)
            for attempt in range(1, MAX_ATTEMPTS + 1):
                generation = uuid4().hex
                try:
                    cache.set(key, generation, timeout=None)
                except RedisError:
                    logger.warning(
                        "Timetable invalidation failed room=%s attempt=%s",
                        space_id,
                        attempt,
                    )
                    continue
                enqueue_on_commit(
                    refresh_room_timetable,
                    event_id=f"{space_id}:{generation}",
                    args=(space_id, generation),
                    using=using,
                )
                break
            else:
                logger.error("Manual timetable recovery needed room=%s", space_id)

    transaction.on_commit(invalidate, using=using, robust=True)