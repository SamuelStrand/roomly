from datetime import timedelta
from typing import Any

from django.contrib.auth.models import Group, Permission
from django.core.management import BaseCommand, CommandError, call_command
from django.db import transaction
from django.utils import timezone

from apps.bookings.models import Booking
from apps.notifications.models import Notification
from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.spaces.models import Space
from apps.users.models import CustomUser
from settings.conf import ENV_ID, LOCAL_ENV_ID


DEMO_USERS = (
    (
        "roomly-super@example.test",
        "Roomly Super",
        "Roomly!DemoSuper-4827",
        "moderator",
        True,
    ),
    (
        "roomly-staff@example.test",
        "Roomly Staff",
        "Roomly!DemoStaff-5928",
        "moderator",
        False,
    ),
    (
        "roomly-alice@example.test",
        "Roomly Alice",
        "Roomly!DemoAlice-6039",
        "student",
        False,
    ),
    (
        "roomly-bob@example.test",
        "Roomly Bob",
        "Roomly!DemoBob-7140",
        "teacher",
        False,
    ),
)


class Command(BaseCommand):
    help = "Seed reusable Roomly demo accounts, rooms, bookings and schedules."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        if ENV_ID != LOCAL_ENV_ID:
            raise CommandError(
                "Demo accounts can only be seeded in the local environment."
            )

        call_command("seed_spaces", stdout=self.stdout)

        users: dict[str, CustomUser] = {}
        for email, full_name, password, role, superuser in DEMO_USERS:
            user, _ = CustomUser.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": full_name,
                    "role": role,
                    "is_active": True,
                    "is_staff": superuser,
                    "is_superuser": superuser,
                },
            )
            user.full_name = full_name
            user.role = role
            user.is_active = True
            if superuser:
                user.is_staff = True
                user.is_superuser = True
            user.set_password(password)
            user.save()
            users[email] = user

        # The included Postman collection checks both sides of its 20-row
        # user pagination. Keep enough profiles for that demo on reused DBs.
        for number in range(1, 19):
            CustomUser.objects.get_or_create(
                email=f"roomly-student-{number:02}@example.test",
                defaults={
                    "full_name": f"Demo Student {number:02}",
                    "role": CustomUser.Role.STUDENT,
                    "password": "!",
                    "is_active": True,
                },
            )

        staff = users["roomly-staff@example.test"]
        staff.is_staff = True
        staff.save(update_fields=("is_staff",))
        staff_permissions = Permission.objects.filter(
            content_type__app_label__in=(
                "users",
                "spaces",
                "bookings",
                "schedules",
                "notifications",
            )
        )
        staff_group, _ = Group.objects.get_or_create(name="Roomly Staff")
        staff_group.permissions.set(staff_permissions)
        staff.groups.add(staff_group)

        rooms = list(Space.objects.order_by("id"))
        if len(rooms) < 2:
            raise RuntimeError("The demo catalog must contain at least two rooms.")
        rooms[0].is_active = True
        rooms[0].save(update_fields=("is_active",))
        rooms[1].is_active = False
        rooms[1].save(update_fields=("is_active",))

        now = timezone.localtime()
        # Make the main demo room bookable on every day, including Postman's
        # automatically selected demo day.
        for weekday in OpeningHours.Weekday.values:
            OpeningHours.objects.get_or_create(
                space=rooms[0],
                weekday=weekday,
                defaults={"opens_at": "08:00", "closes_at": "18:00"},
            )

        past_start = (now - timedelta(days=1)).replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        Booking.objects.get_or_create(
            user=users["roomly-alice@example.test"],
            space=rooms[0],
            purpose="Demo completed room session",
            defaults={
                "purpose_ru": "Демонстрационное занятие в аудитории",
                "purpose_kk": "Демонстрациялық аудитория сабағы",
                "start_time": past_start,
                "end_time": past_start + timedelta(hours=1),
                "status": Booking.Status.APPROVED,
                "reviewed_by": staff,
                "reviewed_at": now - timedelta(days=1),
            },
        )
        upcoming_start = (now + timedelta(days=3)).replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        bob_booking, _ = Booking.objects.get_or_create(
            user=users["roomly-bob@example.test"],
            space=rooms[0],
            purpose="Demo study group",
            defaults={
                "purpose_ru": "Демонстрационная учебная группа",
                "purpose_kk": "Демонстрациялық оқу тобы",
                "start_time": upcoming_start,
                "end_time": upcoming_start + timedelta(hours=1),
                "status": Booking.Status.PENDING,
            },
        )
        Notification.objects.get_or_create(
            event_key="seed-demo:bob-booking",
            defaults={
                "recipient": users["roomly-bob@example.test"],
                "booking": bob_booking,
                "message": "Your room booking request has been received.",
                "message_ru": "Ваш запрос на бронирование аудитории получен.",
                "message_kk": "Бөлмені брондау сұрауыңыз қабылданды.",
                "is_read": False,
            },
        )
        block_start = (now + timedelta(days=2)).replace(
            hour=14, minute=0, second=0, microsecond=0
        )
        BlockedPeriod.objects.get_or_create(
            space=rooms[2] if len(rooms) > 2 else rooms[1],
            start_time=block_start,
            defaults={
                "end_time": block_start + timedelta(hours=1),
                "reason": "Demo maintenance window",
                "reason_ru": "Демонстрационное техническое обслуживание",
                "reason_kk": "Демонстрациялық техникалық қызмет көрсету",
            },
        )

        self.stdout.write(self.style.SUCCESS("Roomly demo data is ready."))
        self.stdout.write("Postman demo accounts:")
        for email, _, password, _, _ in DEMO_USERS:
            self.stdout.write(f"  {email} / {password}")
