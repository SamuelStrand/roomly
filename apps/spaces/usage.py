import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from django.core.cache import cache
from django.db.models import Count, Q
from django.utils import timezone
from redis.exceptions import RedisError

from apps.bookings.models import Booking
from apps.spaces.models import Space

logger = logging.getLogger(__name__)

USAGE_DAYS = 7
USAGE_TTL = 60 * 60 * 48
USAGE_KEY = "spaces:usage-summary"
COUNTED_STATUSES = (Booking.Status.APPROVED, Booking.Status.COMPLETED)


def usage_window(today: date | None = None) -> tuple[date, date]:
    """The previous seven complete local dates: from today-7 to yesterday."""
    today = today or timezone.localdate()
    return today - timedelta(days=USAGE_DAYS), today - timedelta(days=1)


def build_usage_summary(today: date | None = None) -> dict[str, Any]:
    """
    Approved and completed booking counts per room for the window.

    A booking is counted on the local date it starts. Rooms without bookings
    are listed with 0. Only counts: no users, purposes or times.
    """
    first_day, last_day = usage_window(today)
    window_start = timezone.make_aware(datetime.combine(first_day, time.min))
    window_end = timezone.make_aware(
        datetime.combine(last_day + timedelta(days=1), time.min)
    )
    counted = Q(
        bookings__status__in=COUNTED_STATUSES,
        bookings__deleted_at__isnull=True,
        bookings__start_time__gte=window_start,
        bookings__start_time__lt=window_end,
    )
    rooms = (
        Space.objects.filter(deleted_at__isnull=True)
        .annotate(booking_count=Count("bookings", filter=counted))
        .order_by("building__name", "number", "pk")
        .values("pk", "building_id", "number", "booking_count")
    )
    room_rows = [
        {
            "space": room["pk"],
            "building": room["building_id"],
            "number": room["number"],
            "bookings": room["booking_count"],
        }
        for room in rooms
    ]
    return {
        "window": {"start": first_day.isoformat(), "end": last_day.isoformat()},
        "generated_at": timezone.now().isoformat(),
        "total_bookings": sum(row["bookings"] for row in room_rows),
        "rooms": room_rows,
    }


def save_usage_summary(summary: dict[str, Any]) -> None:
    """Replace the snapshot: one key, so a second run never duplicates rows."""
    cache.set(USAGE_KEY, summary, timeout=USAGE_TTL)


def get_usage_summary() -> dict[str, Any]:
    """
    The snapshot of the current window, or a fresh count from the database.

    The database is used when the snapshot is missing, is for an older
    window (Beat didn't run today) or Redis is not available.
    """
    last_day = usage_window()[1]
    try:
        summary: dict[str, Any] | None = cache.get(USAGE_KEY)
    except RedisError:
        logger.warning("Could not read the room usage snapshot")
        summary = None
    if summary is not None and summary["window"]["end"] == last_day.isoformat():
        return {**summary, "source": "snapshot"}

    summary = build_usage_summary()
    try:
        save_usage_summary(summary)
    except RedisError:
        logger.warning("Could not save the room usage snapshot")
    return {**summary, "source": "database"}
