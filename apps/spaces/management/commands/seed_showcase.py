from datetime import date, time, timedelta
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

from apps.bookings.fixtures import (
    PENDING_END,
    PENDING_PURPOSE,
    PENDING_START,
    local_datetime,
    seed_bookings,
)
from apps.bookings.models import Booking
from apps.notifications.seed import seed_unread_notifications
from apps.schedules.demo import (
    DEMO_BLOCK_REASON,
    MAINTENANCE_DURATION_HOURS,
    MAINTENANCE_START_HOUR,
    REQUIRED_OPEN_UNTIL_HOUR,
    SATURDAY,
    seed_maintenance,
)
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
DEMO_SEARCH_DAYS = 14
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


def set_demo_permissions(user: CustomUser) -> None:
    """Restore the rights for this demo account."""
    user.groups.clear()
    user.user_permissions.set(moderator_permissions() if user.is_staff else [])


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
        set_demo_permissions(existing)
        return existing, None

    password = get_random_string(24)
    user = CustomUser.objects.create_user(
        email=email,
        full_name="Roomly Moderator" if staff else "Roomly Student",
        password=password,
        role=role,
        is_staff=staff,
    )
    set_demo_permissions(user)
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


def next_demo_day(
    room: Space,
    student: CustomUser | None = None,
    block: BlockedPeriod | None = None,
) -> date:
    """Keep the demo date if it works, or find the next free weekday."""
    if not room.is_active:
        raise CommandError(f"Room {room.number} is not active.")

    first_day = timezone.localdate() + timedelta(days=1)
    if block is not None:
        first_day = max(first_day, timezone.localtime(block.start_time).date())

    for offset in range(DEMO_SEARCH_DAYS):
        day = first_day + timedelta(days=offset)
        if (
            day.weekday() >= SATURDAY
            or not room.opening_hours.filter(
                weekday=day.weekday(),
                opens_at__lte=PENDING_START,
                closes_at__gte=time(REQUIRED_OPEN_UNTIL_HOUR),
            ).exists()
        ):
            continue

        start = local_datetime(day, PENDING_START)
        end = local_datetime(
            day, time(MAINTENANCE_START_HOUR + MAINTENANCE_DURATION_HOURS)
        )
        bookings = Booking.objects.filter(
            space=room,
            status__in=Booking.ACTIVE_STATUSES,
            start_time__lt=end,
            end_time__gt=start,
        )
        if student is not None:
            bookings = bookings.exclude(
                user=student,
                status=Booking.Status.PENDING,
                purpose=PENDING_PURPOSE[0],
                deleted_at__isnull=True,
                start_time=start,
                end_time=local_datetime(day, PENDING_END),
            )
        blocks = BlockedPeriod.objects.filter(
            space=room, start_time__lt=end, end_time__gt=start
        )
        if block is not None:
            blocks = blocks.exclude(pk=block.pk)

        if not bookings.exists() and not blocks.exists():
            return day

    raise CommandError(
        f"Room {room.number} has no free weekday from 10:00 to 13:00 "
        f"in the {DEMO_SEARCH_DAYS} days from {first_day}."
    )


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

        with transaction.atomic():
            call_command("seed_spaces", stdout=self.stdout)
            accounts = [create_account(staff) for staff in (False, True)]
            student = accounts[0][0]
            seed_rooms()
            seed_inactive_room()
            room = Space.objects.select_for_update(of=("self",)).get(
                building__name="KBTU Main Building",
                number=DEMO_ROOM_NUMBER,
            )
            block = room.blocked_periods.filter(reason=DEMO_BLOCK_REASON).first()
            day = next_demo_day(room, student, block)
            seed_maintenance(room, day)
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
        self.stdout.write(
            f"Room {room.number} demo date: {day} ({timezone.get_current_timezone_name()})"
        )
        for user, password in accounts:
            shown = password or "(existing account)"
            self.stdout.write(f"{user.email}   {shown}")
        for label, count in model_counts().items():
            self.stdout.write(f"{label:<28} {count}")
