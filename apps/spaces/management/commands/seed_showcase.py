from datetime import time
from typing import Any

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.crypto import get_random_string
from django.utils.translation import gettext as _

from apps.schedules.models import OpeningHours
from apps.spaces.models import Building, Equipment, Space, SpaceEquipment, SpaceType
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


def local_names(names: tuple[str, str, str]) -> dict[str, str]:
    """Map English, Russian and Kazakh fixture names to model fields."""
    return dict(zip(("name", "name_ru", "name_kk"), names, strict=True))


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
        permissions = Permission.objects.filter(
            content_type__app_label__in=("spaces", "schedules"),
        )
        user.user_permissions.add(*permissions)
        user.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="bookings",
                codename__in=("view_booking", "change_booking"),
            ),
            Permission.objects.get(
                content_type__app_label="notifications",
                codename="add_notification",
            ),
        )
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


class Command(BaseCommand):
    """Prepare persistent records to show the Roomly workflow locally."""

    help = _("Create the KBTU showcase rooms and local student/moderator accounts.")

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEBUG or settings.ENV_ID != "local":
            raise CommandError("Use seed_showcase with the local settings.")
        with transaction.atomic():
            accounts = [create_account(staff) for staff in (False, True)]
            seed_rooms()

        self.stdout.write(self.style.SUCCESS("KBTU showcase rooms are ready."))
        for user, password in accounts:
            if password:
                self.stdout.write(f"{user.email}   {password}")
            else:
                self.stdout.write(f"{user.email}   (existing account)")
