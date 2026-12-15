from datetime import date, datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.schedules.models import BlockedPeriod
from apps.spaces.locking import save_with_locks
from apps.spaces.models import Space

SATURDAY = 5
MAINTENANCE_START_HOUR = 12
MAINTENANCE_DURATION_HOURS = 1
REQUIRED_OPEN_UNTIL_HOUR = 14


@transaction.atomic
def seed_maintenance(room: Space, day: date) -> BlockedPeriod:
    """Add one hour of maintenance."""
    
    room = Space.objects.select_for_update().get(pk=room.pk)
    if (
        day <= timezone.localdate()
        or day.weekday() >= SATURDAY
        or not room.is_active
    ):
        raise ValidationError(_("Choose an active room and a future weekday."))

    if not room.opening_hours.filter(
        weekday=day.weekday(),
        opens_at__lte=time(MAINTENANCE_START_HOUR),
        closes_at__gte=time(REQUIRED_OPEN_UNTIL_HOUR),
    ).exists():
        raise ValidationError(_("The room must be open from noon to 14:00."))

    start = timezone.make_aware(
        datetime.combine(day, time(MAINTENANCE_START_HOUR))
    )
    end = start + timedelta(hours=MAINTENANCE_DURATION_HOURS)
    reasons = {
        "reason": "Maintenance",
        "reason_ru": "Техническое обслуживание",
        "reason_kk": "Техникалық қызмет көрсету",
    }
    matches = room.blocked_periods.filter(
        start_time__lt=end,
        end_time__gt=start,
    )
    existing = matches.filter(
        start_time=start,
        end_time=end,
        **reasons,
    ).first()
    if existing:
        existing.full_clean()
        return existing
    if matches.exists():
        raise ValidationError(_("The maintenance slot is busy."))

    block = BlockedPeriod(
        space=room,
        start_time=start,
        end_time=end,
        **reasons,
    )
    save_with_locks(block)
    return block