"""Demo data of Bookings for seed_showcase (FIN-BKG-05 handoff)."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.utils import timezone

from apps.bookings.models import Booking
from apps.spaces.locking import save_with_locks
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


def seed_pending(student: CustomUser, room: Space, day: date) -> Booking:
    """
    Reuse the demo request: keep it on the demo day or move it there.

    A reviewed request that left the demo slot is history and is not touched.
    """
    start, end = local_datetime(day, PENDING_START), local_datetime(day, PENDING_END)
    demo = Booking.objects.filter(
        user=student,
        space=room,
        purpose=PENDING_PURPOSE[0],
        deleted_at__isnull=True,
    )
    approved = demo.filter(
        status=Booking.Status.APPROVED, start_time=start, end_time=end
    ).first()
    if approved is not None:
        return approved

    pending = demo.filter(status=Booking.Status.PENDING).first()
    if pending is None:
        pending = Booking(user=student, space=room, **purpose_fields(PENDING_PURPOSE))
    elif (pending.start_time, pending.end_time) == (start, end):
        return pending

    pending.start_time, pending.end_time = start, end
    try:
        save_with_locks(pending)
    except ValidationError as error:
        raise CommandError(
            f"Can't book the demo slot {day} 10:00-11:00 in {room}: "
            + " ".join(error.messages)
        ) from error
    return pending


def seed_completed(student: CustomUser, room: Space) -> Booking:
    """
    One completed booking, always yesterday, so usage statistics count it once.

    A past booking can't pass the "start in the future" rule and is never
    reviewed here, so it is written directly: this path is for the local seed only.
    """
    yesterday = timezone.localdate() - timedelta(days=1)
    state = {
        "start_time": local_datetime(yesterday, PAST_START),
        "end_time": local_datetime(yesterday, PAST_END),
        "status": Booking.Status.COMPLETED,
        "deleted_at": None,
    }
    completed, created = Booking.objects.get_or_create(
        user=student,
        space=room,
        purpose=PAST_PURPOSE[0],
        defaults={**purpose_fields(PAST_PURPOSE), **state},
    )
    if not created and any(
        getattr(completed, name) != value for name, value in state.items()
    ):
        for name, value in state.items():
            setattr(completed, name, value)
        completed.save(update_fields=(*state, "updated_at"))
    return completed


def seed_bookings(student: CustomUser, room: Space, day: date) -> DemoBookings:
    """
    A pending request 10:00-11:00 on the demo day and a completed one yesterday.

    Safe to repeat: the English purpose is the key of each booking.
    11:00-12:00 stays free next to the request.
    """
    return DemoBookings(
        pending=seed_pending(student, room, day),
        completed=seed_completed(student, room),
    )
