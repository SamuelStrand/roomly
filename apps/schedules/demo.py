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
DEMO_BLOCK_REASON = "Maintenance (demo)"


@transaction.atomic
def seed_maintenance(room: Space, day: date) -> BlockedPeriod:
    """Set the demo maintenance hour."""

    room = Space.objects.select_for_update().get(pk=room.pk)
    if day <= timezone.localdate() or day.weekday() >= SATURDAY or not room.is_active:
        raise ValidationError(_("Choose an active room and a future weekday."))

    if not room.opening_hours.filter(
        weekday=day.weekday(),
        opens_at__lte=time(MAINTENANCE_START_HOUR),
        closes_at__gte=time(REQUIRED_OPEN_UNTIL_HOUR),
    ).exists():
        raise ValidationError(_("The room must be open from noon to 14:00."))

    start = timezone.make_aware(datetime.combine(day, time(MAINTENANCE_START_HOUR)))
    end = start + timedelta(hours=MAINTENANCE_DURATION_HOURS)
    block = room.blocked_periods.filter(reason=DEMO_BLOCK_REASON).first()
    matches = room.blocked_periods.filter(start_time__lt=end, end_time__gt=start)
    if block is not None:
        matches = matches.exclude(pk=block.pk)
    if matches.exists():
        raise ValidationError(_("The maintenance slot is busy."))

    if block is None:
        block = BlockedPeriod(
            space=room,
            reason=DEMO_BLOCK_REASON,
            reason_ru="Техническое обслуживание (демо)",
            reason_kk="Техникалық қызмет көрсету (демо)",
        )
    elif (block.start_time, block.end_time) == (start, end):
        block.full_clean()
        return block

    block.start_time, block.end_time = start, end
    save_with_locks(block)
    return block
