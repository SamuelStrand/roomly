"""Demo data of Bookings for seed_showcase (FIN-BKG-05 handoff)."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from apps.bookings.models import Booking
from apps.spaces.models import Space
from apps.users.models import CustomUser

# English purpose = stable fixture key of each demo booking.
PENDING_PURPOSE = ("Group study (demo)", "Групповая учёба (демо)", "Топтық оқу (демо)")
PAST_PURPOSE = ("Seminar (demo)", "Семинар (демо)", "Семинар (демо)")
PENDING_START, PENDING_END = time(10), time(11)
PAST_START, PAST_END = time(14), time(15)


@dataclass(frozen=True)
class DemoBookings:
    """What the notification fixture and the README need."""

    pending: Booking
    completed: Booking


def purpose_fields(names: tuple[str, str, str]) -> dict[str, str]:
    """Map (EN, RU, KK) to the purpose fields."""
    return {"purpose": names[0], "purpose_ru": names[1], "purpose_kk": names[2]}


def local_datetime(day: date, at: time) -> datetime:
    """Aware datetime in the project time zone."""
    return timezone.make_aware(datetime.combine(day, at))


def seed_bookings(student: CustomUser, room: Space, day: date) -> DemoBookings:
    """
    A pending request 10:00-11:00 on the demo day and a completed one yesterday.

    11:00-12:00 stays free next to the request. The pending request goes
    through full_clean(): hours, blocks and overlaps are checked. The past
    booking can't pass the "start in the future" rule, so it is written
    directly: this path is for the local seed only.
    """
    pending = Booking.objects.filter(
        user=student, space=room, purpose=PENDING_PURPOSE[0]
    ).first()
    if pending is None:
        pending = Booking(
            user=student,
            space=room,
            start_time=local_datetime(day, PENDING_START),
            end_time=local_datetime(day, PENDING_END),
            **purpose_fields(PENDING_PURPOSE),
        )
        pending.full_clean()
        pending.save()

    yesterday = timezone.localdate() - timedelta(days=1)
    completed, _created = Booking.objects.get_or_create(
        user=student,
        space=room,
        purpose=PAST_PURPOSE[0],
        defaults={
            "purpose_ru": PAST_PURPOSE[1],
            "purpose_kk": PAST_PURPOSE[2],
            "start_time": local_datetime(yesterday, PAST_START),
            "end_time": local_datetime(yesterday, PAST_END),
            "status": Booking.Status.COMPLETED,
        },
    )
    return DemoBookings(pending=pending, completed=completed)
