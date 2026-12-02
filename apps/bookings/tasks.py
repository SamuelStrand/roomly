import logging
from datetime import datetime

from celery import shared_task
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.bookings.models import Booking
from apps.spaces.locking import lock_for_write

logger = logging.getLogger(__name__)


def _complete(pk: int, now: datetime) -> bool:
    """Recheck one row under the room lock and complete it."""
    try:
        with transaction.atomic():
            booking = Booking.objects.filter(pk=pk).first()
            if booking is None:
                return False
            lock_for_write(booking)
            booking.refresh_from_db()
            if (
                booking.status != Booking.Status.APPROVED
                or booking.end_time > now
                or booking.deleted_at is not None
            ):
                return False
            booking.status = Booking.Status.COMPLETED
            booking.full_clean()
            booking.save()
    except ValidationError as error:
        # A row changed meanwhile ("stale") is picked up by the next run.
        logger.warning("event=booking_completion_skipped id=%s error=%s", pk, error)
        return False
    return True


@shared_task
def complete_ended_bookings(batch_size: int = 200) -> dict[str, int]:
    """Move approved bookings that have ended to completed."""
    now = timezone.now()
    due = Booking.objects.filter(
        status=Booking.Status.APPROVED,
        end_time__lte=now,
        deleted_at__isnull=True,
    ).order_by("pk")
    counts = {"selected": 0, "updated": 0, "skipped": 0}
    last_pk = 0
    while pks := list(
        due.filter(pk__gt=last_pk).values_list("pk", flat=True)[:batch_size]
    ):
        for pk in pks:
            counts["updated" if _complete(pk, now) else "skipped"] += 1
        counts["selected"] += len(pks)
        last_pk = pks[-1]
    logger.info(
        "event=complete_ended_bookings selected=%(selected)d "
        "updated=%(updated)d skipped=%(skipped)d",
        counts,
    )
    return counts
