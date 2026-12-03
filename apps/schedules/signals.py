import logging
from uuid import uuid4

from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver
from redis.exceptions import RedisError

from apps.abstracts.dispatch import enqueue_on_commit
from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.schedules.tasks import refresh_room_timetable
from apps.schedules.timetable import generation_key

logger = logging.getLogger(__name__)


@receiver(pre_save, sender=BlockedPeriod)
def remember_previous_room(sender, instance, raw, using, **kwargs):
    """Store the previous room ID before a blocked period is updated."""
    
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
def schedule_changed(sender, instance, using, signal, **kwargs):
    """Invalidate affected timetable caches after schedule changes."""
    
    if kwargs.get("raw"):
        return

    rooms = {instance.space_id}

    if signal is post_save and sender is BlockedPeriod:
        rooms.add(getattr(instance, "previous_space_id", None))

    def invalidate():
        """Update cache generations and schedule timetable refreshes."""
        
        for space_id in sorted(rooms - {None}):
            key = generation_key(space_id)
            generation = uuid4().hex

            try:
                cache.set(key, generation, timeout=None)
            except RedisError:
                logger.warning(
                    "Could not invalidate timetable for room %s",
                    space_id,
                )
                continue

            enqueue_on_commit(
                refresh_room_timetable,
                event_id=f"{space_id}:{generation}",
                args=(space_id, generation),
                using=using,
            )

    transaction.on_commit(invalidate, using=using, robust=True)