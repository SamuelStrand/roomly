from datetime import date, datetime, time, timedelta
from typing import Any

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.translation import gettext as _
from redis.exceptions import RedisError

from apps.bookings.fixtures import seed_bookings
from apps.bookings.models import Booking
from apps.notifications.seed import seed_unread_notifications
from apps.schedules.demo import seed_maintenance
from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.spaces.models import Building, Equipment, Space, SpaceEquipment, SpaceType
from apps.spaces.usage import build_usage_summary, save_usage_summary
from apps.users.models import CustomUser

ROOMS = (
    (
        "CW-1",
        ("Halyk Academy", "Коворкинг Halyk Academy", "Halyk Academy коворкингі"),
        ("Coworking", "Коворкинг", "Коворкинг"),
        1,
        43,
        ("Whiteboard", "Маркерная доска", "Маркер тақтасы"),
    ),
    (
        "461",
        ("Room 461", "Аудитория 461", "461-аудитория"),
        ("Classroom", "Аудитория", "Аудитория"),
        4,
        50,
        ("Projector", "Проектор", "Проектор"),
    ),
    (
        "IH",
        ("Independence Hall", "Зал Независимости", "Тәуелсіздік залы"),
        ("Lecture hall", "Лекционный зал", "Дәріс залы"),
        1,
        600,
        ("Projector", "Проектор", "Проектор"),
    ),
)


DEMO_ROOM_NUMBER = "461"
DEMO_BLOCK_REASON = "Maintenance"  # English reason of seed_maintenance
SATURDAY = 5
DEMO_SEARCH_DAYS = 14
# Demo request 10:00-11:00 (FIN-BKG-05) and maintenance 12:00-13:00 (FIN-SCH-07).
DEMO_SLOTS = ((time(10), time(11)), (time(12), time(13)))
INACTIVE_ROOM = (
    "STORE",
    ("Storage room", "Складское помещение", "Қойма бөлмесі"),
    ("Classroom", "Аудитория", "Аудитория"),
    0,
    5,
)
SEEDED_MODELS = (
    "users.CustomUser",
    "spaces.Building",
    "spaces.SpaceType",
    "spaces.Equipment",
    "spaces.Space",
    "spaces.SpaceEquipment",
    "schedules.OpeningHours",
    "schedules.BlockedPeriod",
    "bookings.Booking",
    "notifications.Notification",
)


def local_names(names: tuple[str, str, str]) -> dict[str, str]:
    """Map English, Russian and Kazakh fixture names to model fields."""
    return dict(zip(("name", "name_ru", "name_kk"), names, strict=True))


def moderator_permissions() -> QuerySet[Permission]:
    """
    The default moderator role agreed in FIN-USR-05.3.

    Bookings: view and change. Notifications: add. Catalog and schedules:
    view, add and change. No delete rights and no user administration.
    """
    catalog_and_schedules = Q(
        content_type__app_label__in=("spaces", "schedules"),
        codename__regex=r"^(view|add|change)_",
    )
    bookings = Q(
        content_type__app_label="bookings",
        codename__in=("view_booking", "change_booking"),
    )
    notifications = Q(
        content_type__app_label="notifications",
        codename="add_notification",
    )
    return Permission.objects.filter(catalog_and_schedules | bookings | notifications)


def grant_moderator_permissions(user: CustomUser) -> None:
    """Set exactly the agreed rights, also on a repeat run."""
    user.user_permissions.set(moderator_permissions())


def create_account(staff: bool) -> tuple[CustomUser, str | None]:
    """Create a local account with a random password and scoped permissions."""
    role = CustomUser.Role.MODERATOR if staff else CustomUser.Role.STUDENT
    email = f"{role}@roomly.example"
    existing = CustomUser.objects.filter(email=email).first()
    if existing:
        if (
            existing.role != role
            or existing.is_staff != staff
            or existing.is_superuser
            or not existing.is_active
            or existing.deleted_at is not None
        ):
            raise CommandError(f"The fixture address {email} is already in use.")
        if staff:
            grant_moderator_permissions(existing)
        return existing, None

    password = get_random_string(24)
    user = CustomUser.objects.create_user(
        email=email,
        full_name="Roomly Moderator" if staff else "Roomly Student",
        password=password,
        role=role,
        is_staff=staff,
    )
    if staff:
        grant_moderator_permissions(user)
    return user, password


def seed_rooms() -> None:
    """Install the Roomly showcase spaces and weekly hours in Django."""
    building, _ = Building.objects.get_or_create(
        name="KBTU Main Building",
        defaults={"name_ru": "Главный корпус КБТУ", "name_kk": "ҚБТУ бас ғимараты"},
    )
    for number, names, type_names, floor, capacity, item_names in ROOMS:
        room_type, _ = SpaceType.objects.get_or_create(
            name=type_names[0],
            defaults=local_names(type_names),
        )
        equipment, _ = Equipment.objects.get_or_create(
            name=item_names[0],
            defaults=local_names(item_names),
        )
        room, _ = Space.objects.get_or_create(
            building=building,
            number=number,
            defaults={
                **local_names(names),
                "space_type": room_type,
                "floor": floor,
                "capacity": capacity,
            },
        )
        SpaceEquipment.objects.get_or_create(space=room, equipment=equipment)
        for weekday in range(7):
            OpeningHours.objects.get_or_create(
                space=room,
                weekday=weekday,
                defaults={"opens_at": time(8), "closes_at": time(20)},
            )


def seed_inactive_room() -> Space:
    """A retired room: hidden from students, visible to staff."""
    number, names, type_names, floor, capacity = INACTIVE_ROOM
    building = Building.objects.get(name="KBTU Main Building")
    room_type = SpaceType.objects.get(name=type_names[0])
    room, _ = Space.objects.get_or_create(
        building=building,
        number=number,
        defaults={
            **local_names(names),
            "space_type": room_type,
            "floor": floor,
            "capacity": capacity,
            "is_active": False,
        },
    )
    return room


def slot_is_free(room: Space, day: date, start: time, end: time) -> bool:
    """
    No active booking and no blocked period in the room at this time.

    The same rules as Booking.clean (pending and approved bookings) and
    seed_maintenance (any blocked period).
    """
    start_at = timezone.make_aware(datetime.combine(day, start))
    end_at = timezone.make_aware(datetime.combine(day, end))
    booked = Booking.objects.filter(
        space=room,
        status__in=Booking.ACTIVE_STATUSES,
        start_time__lt=end_at,
        end_time__gt=start_at,
    ).exists()
    blocked = BlockedPeriod.objects.filter(
        space=room,
        start_time__lt=end_at,
        end_time__gt=start_at,
    ).exists()
    return not booked and not blocked


def next_demo_day(room: Space) -> date:
    """
    The nearest future working day where both demo slots are free.

    seed_maintenance (FIN-SCH-07) accepts only a future weekday. Real bookings
    made during rehearsals can take a slot, so busy days are skipped.
    """
    day = timezone.localdate() + timedelta(days=1)
    for _attempt in range(DEMO_SEARCH_DAYS):
        if day.weekday() < SATURDAY and all(
            slot_is_free(room, day, start, end) for start, end in DEMO_SLOTS
        ):
            return day
        day += timedelta(days=1)
    raise CommandError(
        f"Room {room.number} has no working day with free 10:00-11:00 and "
        f"12:00-13:00 in the next {DEMO_SEARCH_DAYS} days."
    )


def current_demo_day(room: Space) -> date | None:
    """
    The date of the demo block if it is still ahead.

    A rerun keeps the same demo day while it is in the future, so nothing moves.
    """
    block = BlockedPeriod.objects.filter(space=room, reason=DEMO_BLOCK_REASON).first()
    if block is None:
        return None
    day = timezone.localtime(block.start_time).date()
    return day if day > timezone.localdate() else None


def seed_demo_block(room: Space, day: date) -> None:
    """
    One maintenance block in the demo room on the demo day.

    A block left on an older date is replaced, so the demo never shows a past
    block. seed_maintenance itself repeats safely on the same date.
    """
    old_blocks = BlockedPeriod.objects.filter(
        space=room, reason=DEMO_BLOCK_REASON
    ).exclude(start_time__date=day)
    # Physical delete: the block is fixture data, not history worth keeping.
    old_blocks.delete()
    seed_maintenance(room=room, day=day)


def model_counts() -> dict[str, int]:
    """Rows in each of the ten domain models."""
    return {label: apps.get_model(label).objects.count() for label in SEEDED_MODELS}


class Command(BaseCommand):
    """Prepare persistent records to show the Roomly workflow locally."""

    help = _("Create the KBTU showcase rooms and local student/moderator accounts.")

    def handle(self, *args: Any, **options: Any) -> None:
        """Create all ten models in dependency order, then refresh statistics."""
        if not settings.DEBUG or settings.ENV_ID != "local":
            raise CommandError("Use seed_showcase with the local settings.")

        call_command("seed_spaces", stdout=self.stdout)
        with transaction.atomic():
            accounts = [create_account(staff) for staff in (False, True)]
            student = accounts[0][0]
            seed_rooms()
            seed_inactive_room()
            room = Space.objects.get(
                building__name="KBTU Main Building",
                number=DEMO_ROOM_NUMBER,
            )
            day = current_demo_day(room) or next_demo_day(room)
            # Order matters: the block is checked against active bookings.
            seed_demo_block(room=room, day=day)  # Danaya, FIN-SCH-07
            bookings = seed_bookings(student=student, room=room, day=day)  # FIN-BKG-05
            seed_unread_notifications(  # Yerassyl, FIN-NTF-05
                booking=bookings.pending,
                recipient_id=bookings.pending.user_id,
            )

        try:
            save_usage_summary(build_usage_summary())
        except RedisError:
            self.stderr.write("Redis is not available: the usage snapshot is skipped.")

        self.stdout.write(self.style.SUCCESS("KBTU showcase data is ready."))
        for user, password in accounts:
            shown = password or "(existing account)"
            self.stdout.write(f"{user.email}   {shown}")
        for label, count in model_counts().items():
            self.stdout.write(f"{label:<28} {count}")
