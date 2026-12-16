from collections.abc import Sequence
from datetime import date, datetime

from celery import shared_task
from celery.utils.log import get_task_logger
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.core.cache import cache
from django.utils import timezone, translation
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from redis.exceptions import RedisError

from apps.abstracts.email import send_roomly_email
from apps.abstracts.translations import get_language_codes, get_translated_value
from apps.schedules.models import OpeningHours
from apps.schedules.permissions import staff_can, visible_timetable_rooms
from apps.schedules.serializers import DEFAULT_TIMETABLE_DAYS
from apps.schedules.timetable import build_timetable, get_timetable
from apps.spaces.models import Space
from apps.users.language import get_preferred_language

COPY_TTL = 24 * 60 * 60
AUDIT_TTL = 48 * 60 * 60
RETRY_MAX_SECONDS = 30
MAX_RETRIES = 3

logger = get_task_logger(__name__)


@shared_task
def refresh_room_timetable(space_id: int, generation: str) -> None:
    """Prewarm the timetable cache for a room in every supported language."""
    if not Space.objects.filter(pk=space_id).exists():
        return

    start = timezone.localdate()

    for language in get_language_codes():
        with translation.override(language):
            get_timetable(
                space_id,
                start,
                DEFAULT_TIMETABLE_DAYS,
                expected_generation=generation,
            )


def send_once(
    key: str,
    subject: str,
    body: str,
    email: str,
    timeout: int,
    *,
    path: str,
    items: Sequence[str],
) -> bool:
    """Send an email only once within the specified cache timeout."""
    if not settings.ROOMLY_EMAIL_ENABLED:
        return False

    if not cache.add(key, True, timeout=timeout):
        return False
    try:
        count = send_roomly_email(subject, body, email, path=path, items=items)
        if count != 1:
            raise OSError("Email backend did not accept the message.")
    except OSError:
        cache.delete(key)
        raise
    return True


@shared_task(
    autoretry_for=(OSError, RedisError),
    retry_backoff=True,
    retry_backoff_max=RETRY_MAX_SECONDS,
    max_retries=MAX_RETRIES,
)
def send_timetable_copy(
    user_id: int, space_id: int, start: str, days: int, request_id: str
) -> None:
    """Generate a room timetable and send it to an authorized staff member."""
    user = get_user_model().objects.filter(pk=user_id).first()
    if not user or not user.email or not staff_can(user, OpeningHours, "view"):
        logger.info("Timetable email skipped request_id=%s", request_id)
        return
    room = visible_timetable_rooms(user).filter(pk=space_id).first()
    if room is None:
        logger.info("Timetable email room missing request_id=%s", request_id)
        return

    with translation.override(get_preferred_language(user)):
        data = build_timetable(space_id, date.fromisoformat(start), days)
        subject = _("Timetable for room %(room)s") % {"room": room.number}
        items = []
        for day in data["days"]:
            day_date = date.fromisoformat(day["date"])
            opening = day["opening"]
            hours = _("Closed")
            if opening:
                hours = f"{opening['opens_at'][:5]}–{opening['closes_at'][:5]}"
            lines = [
                f"{date_format(day_date, 'DATE_FORMAT')} · {day['weekday_label']}",
                hours,
            ]
            for block in day["blocked_periods"]:
                block_start = datetime.fromisoformat(block["start_time"])
                block_end = datetime.fromisoformat(block["end_time"])
                end_label = (
                    "24:00"
                    if block_end.date() > day_date
                    else block_end.strftime("%H:%M")
                )
                lines.append(
                    _("Blocked: %(start)s – %(end)s")
                    % {
                        "start": block_start.strftime("%H:%M"),
                        "end": end_label,
                    }
                )
            items.append("\n".join(lines))
        sent = send_once(
            f"schedules:email:{request_id}",
            subject,
            "",
            user.email,
            timeout=COPY_TTL,
            path=f"/#schedule?room={space_id}",
            items=items,
        )
        logger.info("Timetable email result request_id=%s sent=%s", request_id, sent)


@shared_task(
    autoretry_for=(OSError, RedisError),
    retry_backoff=True,
    retry_backoff_max=RETRY_MAX_SECONDS,
    max_retries=MAX_RETRIES,
)
def audit_rooms_without_opening_hours() -> None:
    """Notify authorized staff about active rooms without opening hours."""
    today = timezone.localdate().isoformat()
    rooms = list(
        Space.objects.filter(is_active=True, opening_hours__isnull=True)
        .select_related("building")
        .order_by("building_id", "number", "pk")
    )
    if not rooms:
        return
    staff = (
        ModelBackend()
        .with_perm("schedules.view_openinghours", is_active=True)
        .filter(is_staff=True)
        .exclude(email="")
    )
    for user in staff:
        with translation.override(get_preferred_language(user)):
            subject = _("Active rooms without weekly opening hours")
            body = _("Rooms without weekly opening hours on %(date)s:") % {
                "date": today
            }
            items = []
            for room in rooms:
                name = get_translated_value(room, "name")
                building = get_translated_value(room.building, "name")
                items.append(f"{room.number} · {name} · {building}")
            send_once(
                f"schedules:audit:{today}:{user.pk}",
                subject,
                body,
                user.email,
                timeout=AUDIT_TTL,
                path="/#manage",
                items=items,
            )
