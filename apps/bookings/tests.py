from collections.abc import Callable
from datetime import datetime, time, timedelta
from threading import Barrier, Event, Thread
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.transaction import TransactionManagementError
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.bookings.models import Booking
from apps.bookings.tasks import (
    create_booking_decision_notice,
    create_booking_receipt,
)
from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.spaces.locking import lock_for_write, save_with_locks
from apps.spaces.models import Building, Space, SpaceType
from apps.users.models import CustomUser


class RoomFixture:
    """Two rooms open 08:00-20:00 on the weekday used by the tests."""

    def setUp(self) -> None:
        # Never publish test bookings to the real broker.
        self.receipt, self.decision = (
            self.mock_delay(task)
            for task in (create_booking_receipt, create_booking_decision_notice)
        )
        self.day = timezone.localdate() + timedelta(days=7)
        self.user = CustomUser.objects.create_superuser(
            email="admin@example.com",
            full_name="Admin",
            password="password",
        )
        building = Building.objects.create(name="Main")
        space_type = SpaceType.objects.create(name="Class")
        self.room, self.other_room = (
            Space.objects.create(
                building=building,
                space_type=space_type,
                name="Room",
                number=number,
                floor=1,
                capacity=10,
            )
            for number in ("101", "102")
        )
        self.hours, _ = (
            OpeningHours.objects.create(
                space=room,
                weekday=self.day.weekday(),
                opens_at=time(8),
                closes_at=time(20),
            )
            for room in (self.room, self.other_room)
        )

    def mock_delay(self, task: object) -> object:
        patcher = patch.object(task, "delay")
        self.addCleanup(patcher.stop)
        return patcher.start()

    def at(self, hour: int) -> datetime:
        return timezone.make_aware(datetime.combine(self.day, time(hour)))

    def booking(self, room: Space | None = None, hour: int = 10) -> Booking:
        return Booking(
            user=self.user,
            space=room or self.room,
            purpose="Study",
            start_time=self.at(hour),
            end_time=self.at(hour + 1),
        )

    def split(self, name: str, hour: int) -> dict[str, str]:
        return {f"{name}_0": self.day.isoformat(), f"{name}_1": f"{hour:02}:00"}

    def post_booking(self) -> object:
        return self.client.post(
            reverse("admin:bookings_booking_add"),
            {
                "user": self.user.pk,
                "space": self.room.pk,
                "purpose": "Study",
                "purpose_ru": "Учёба",
                "purpose_kk": "Оқу",
                **self.split("start_time", 10),
                **self.split("end_time", 11),
            },
        )

    def post_block(self) -> object:
        return self.client.post(
            reverse("admin:schedules_blockedperiod_add"),
            {
                "space": self.room.pk,
                "reason": "Repair",
                "reason_ru": "Ремонт",
                "reason_kk": "Жөндеу",
                **self.split("start_time", 10),
                **self.split("end_time", 11),
            },
        )

    def post_room(self, opens_at: str, **extra: str) -> object:
        """Post the Space page; the room is deactivated unless is_active is sent."""
        return self.client.post(
            reverse("admin:spaces_space_change", args=[self.room.pk]),
            {
                "building": self.room.building_id,
                "space_type": self.room.space_type_id,
                "number": "101",
                "name": "Room",
                "floor": 1,
                "capacity": 10,
                "equipment_links-TOTAL_FORMS": 0,
                "equipment_links-INITIAL_FORMS": 0,
                "opening_hours-TOTAL_FORMS": 1,
                "opening_hours-INITIAL_FORMS": 1,
                "opening_hours-0-id": self.hours.pk,
                "opening_hours-0-space": self.room.pk,
                "opening_hours-0-opens_at": opens_at,
                "opening_hours-0-closes_at": "20:00",
                **extra,
            },
        )


class SaveWithLocksTest(RoomFixture, TestCase):

    def test_overlap_is_rejected(self) -> None:
        save_with_locks(self.booking())

        with self.assertRaises(ValidationError):
            save_with_locks(self.booking())

        self.assertEqual(Booking.objects.count(), 1)

    def test_instance_read_before_another_write_is_rejected(self) -> None:
        save_with_locks(self.booking())
        stale = Booking.objects.get()
        fresh = Booking.objects.get()
        fresh.purpose = "Exam"
        save_with_locks(fresh)

        stale.status = Booking.Status.CANCELLED
        with self.assertRaises(ValidationError) as caught:
            save_with_locks(stale)

        self.assertEqual(caught.exception.code, "stale")
        self.assertEqual(Booking.objects.get().purpose, "Exam")

    def test_room_state_is_read_from_the_database(self) -> None:
        booking = self.booking()
        Space.objects.filter(pk=self.room.pk).update(is_active=False)

        with self.assertRaises(ValidationError):
            save_with_locks(booking)


class AdminWriteTest(RoomFixture, TestCase):
    """Admin forms still save, and their errors render in the form."""

    def setUp(self) -> None:
        super().setUp()
        self.client.force_login(self.user)

    def test_booking_add_and_overlap_error(self) -> None:
        self.assertEqual(self.post_booking().status_code, 302)

        response = self.post_booking()

        self.assertContains(response, "already has a pending or approved booking")
        self.assertEqual(Booking.objects.count(), 1)

    def test_blocked_period_add_and_conflict_error(self) -> None:
        save_with_locks(self.booking())

        response = self.post_block()

        self.assertContains(response, "overlaps an active booking")
        self.assertFalse(BlockedPeriod.objects.exists())
        Booking.objects.update(status=Booking.Status.CANCELLED)
        self.assertEqual(self.post_block().status_code, 302)

    def test_opening_hours_change(self) -> None:
        response = self.client.post(
            reverse("admin:schedules_openinghours_change", args=[self.hours.pk]),
            {"opens_at": "09:00", "closes_at": "20:00"},
        )

        self.assertEqual(response.status_code, 302)
        self.hours.refresh_from_db()
        self.assertEqual(self.hours.opens_at, time(9))

    def test_room_deactivation_with_opening_hours_inline(self) -> None:
        response = self.post_room(opens_at="09:00")

        self.assertEqual(response.status_code, 302)
        self.room.refresh_from_db()
        self.assertFalse(self.room.is_active)

    def test_moderator_permissions_are_enough(self) -> None:
        moderator = CustomUser.objects.create_user(
            email="moderator@example.com",
            full_name="Moderator",
            password="password",
            is_staff=True,
        )
        moderator.user_permissions.set(
            Permission.objects.filter(
                codename__in=("view_booking", "add_booking", "change_booking")
            )
        )
        self.client.force_login(moderator)

        self.assertEqual(self.post_booking().status_code, 302)
        self.assertEqual(self.post_block().status_code, 403)


class ThreadMixin:

    def in_thread(self, work: Callable[[], None], errors: list) -> Thread:
        def run() -> None:
            try:
                work()
            except Exception as exc:  # noqa: BLE001 - Report worker errors in the test.
                errors.append(exc)
            finally:
                connection.close()

        thread = Thread(target=run, daemon=True)
        thread.start()
        return thread


@skipUnless(connection.vendor == "postgresql", "SQLite ignores row locks")
class ConcurrentWriteTest(ThreadMixin, RoomFixture, TransactionTestCase):

    def race(self, first: object, second: Callable[[], None]) -> list:
        """Run second while first is saved but not yet committed."""
        saved, release = Event(), Event()
        errors: list = []

        def hold() -> None:
            with transaction.atomic():
                save_with_locks(first)
                saved.set()
                release.wait(10)

        holder = self.in_thread(hold, errors)
        self.assertTrue(saved.wait(10), errors)
        contender = self.in_thread(second, errors)
        contender.join(0.5)
        blocked = contender.is_alive()
        release.set()
        holder.join(10)
        contender.join(10)

        self.assertTrue(blocked, "the second write did not wait for the lock")
        self.assertFalse(holder.is_alive() or contender.is_alive())
        return errors

    def saving(self, instance: object) -> Callable[[], None]:
        return lambda: save_with_locks(instance)

    def assert_form_rejects(self, first: object, post: Callable, text: str) -> None:
        self.client.force_login(self.user)
        responses: list = []

        errors = self.race(first, lambda: responses.append(post()))

        self.assertEqual(errors, [])
        self.assertContains(responses[0], text)

    def test_admin_booking_waits_and_shows_overlap(self) -> None:
        self.assert_form_rejects(
            self.booking(), self.post_booking, "already has a pending or approved"
        )
        self.assertEqual(Booking.objects.count(), 1)

    def test_admin_blocked_period_waits_and_shows_conflict(self) -> None:
        self.assert_form_rejects(
            self.booking(), self.post_block, "overlaps an active booking"
        )
        self.assertFalse(BlockedPeriod.objects.exists())

    def test_admin_opening_hours_waits_and_shows_conflict(self) -> None:
        url = reverse("admin:schedules_openinghours_change", args=[self.hours.pk])
        data = {"opens_at": "12:00", "closes_at": "20:00"}

        self.assert_form_rejects(
            self.booking(),
            lambda: self.client.post(url, data),
            "conflict with an active booking",
        )

    def test_admin_room_page_hours_wait_and_show_conflict(self) -> None:
        self.assert_form_rejects(
            self.booking(),
            lambda: self.post_room(opens_at="12:00", is_active="on"),
            "conflict with an active booking",
        )
        self.hours.refresh_from_db()
        self.assertEqual(self.hours.opens_at, time(8))

    def assert_rejected(self, errors: list) -> None:
        self.assertEqual([type(e) for e in errors], [ValidationError], errors)

    def test_two_overlapping_bookings(self) -> None:
        self.assert_rejected(self.race(self.booking(), self.saving(self.booking())))
        self.assertEqual(Booking.objects.count(), 1)

    def test_booking_then_blocked_period(self) -> None:
        block = BlockedPeriod(
            space=self.room,
            reason="Repair",
            start_time=self.at(10),
            end_time=self.at(11),
        )

        self.assert_rejected(self.race(self.booking(), self.saving(block)))
        self.assertFalse(BlockedPeriod.objects.exists())

    def test_narrowed_hours_then_booking(self) -> None:
        self.hours.opens_at = time(12)

        self.assert_rejected(self.race(self.hours, self.saving(self.booking())))
        self.assertFalse(Booking.objects.exists())

    def test_deactivation_then_booking(self) -> None:
        booking = self.booking()
        room = Space.objects.get(pk=self.room.pk)
        room.is_active = False

        self.assert_rejected(self.race(room, self.saving(booking)))
        self.assertFalse(Booking.objects.exists())

    def test_opposite_moves_do_not_deadlock(self) -> None:
        first = self.booking(self.room, hour=10)
        second = self.booking(self.other_room, hour=12)
        save_with_locks(first)
        save_with_locks(second)

        for _ in range(20):
            start = Barrier(2, timeout=10)
            errors: list = []

            def move(pk: int, gate: Barrier = start) -> None:
                booking = Booking.objects.get(pk=pk)
                booking.space = (
                    self.other_room
                    if booking.space_id == self.room.pk
                    else self.room
                )
                gate.wait()
                save_with_locks(booking)

            threads = [
                self.in_thread(lambda pk=pk: move(pk), errors)
                for pk in (first.pk, second.pk)
            ]
            for thread in threads:
                thread.join(10)

            self.assertEqual(errors, [])

    def test_lock_needs_a_transaction(self) -> None:
        with self.assertRaises(TransactionManagementError):
            lock_for_write(self.booking())
