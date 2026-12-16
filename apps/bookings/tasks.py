import logging
from datetime import datetime

from celery import shared_task
from django.core.exceptions import ValidationError
from django.db import InterfaceError, OperationalError, transaction
from django.utils import timezone, translation
from django.utils.translation import gettext_lazy as _

from apps.abstracts.translations import (
    get_language_codes,
    get_translation_field_name,
)
from apps.bookings.models import Booking
from apps.notifications.models import Notification
from apps.notifications.services import record_notification
from apps.spaces.locking import lock_for_write

logger = logging.getLogger(__name__)

RETRY = {
    "autoretry_for": (OperationalError, InterfaceError),
    "max_retries": 3,
    "retry_backoff": True,
    "retry_backoff_max": 30,
    "retry_jitter": True,
}

# Keyed by the booking status of the event.
NOTICE_TEMPLATES = {
    "pending": _(
        "Your booking request for %(room)s on %(period)s (%(purpose)s) "
        "has been received."
    ),
    "approved": _(
        "Your booking for %(room)s on %(period)s (%(purpose)s) has been approved."
    ),
    "rejected": _(
        "Your booking for %(room)s on %(period)s (%(purpose)s) has been rejected. "
        "Reason: %(reason)s"
    ),
    "cancelled": _(
        "Your booking for %(room)s on %(period)s (%(purpose)s) has been cancelled."
    ),
}


def _create_notice(booking_id: int, event_key: str, snapshot: dict) -> None:
    """Describe the committed event in all three languages, once."""
    booking = Booking.objects.filter(pk=booking_id).first()
    if booking is None:
        logger.warning("event=booking_notice_skipped event_id=%s", event_key)
        return
    start, end = (
        timezone.localtime(datetime.fromisoformat(snapshot[name]))
        for name in ("start", "end")
    )
    # Jobs queued before FIN-BKG-04 have no "room_names".
    room_names = snapshot.get("room_names", {})
    messages = {}
    for language in get_language_codes():
        with translation.override(language):
            messages[get_translation_field_name("message", language)] = str(
                NOTICE_TEMPLATES[snapshot["status"]]
            ) % {
                "room": room_names.get(language, snapshot["room"]),
                "period": f"{start:%d.%m.%Y %H:%M}-{end:%H:%M}",
                "purpose": snapshot["purpose"][language],
                "reason": snapshot["rejection_reason"][language],
            }
    record_notification(
        Notification(booking=booking, event_key=event_key, **messages)
    )


@shared_task(**RETRY)
def create_booking_receipt(booking_id: int, event_key: str, snapshot: dict) -> None:
    _create_notice(booking_id, event_key, snapshot)


@shared_task(**RETRY)
def create_booking_decision_notice(
    booking_id: int, event_key: str, snapshot: dict
) -> None:
    _create_notice(booking_id, event_key, snapshot)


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
