"""What a booking event freezes, and what the worker later makes of it."""

from collections.abc import Callable
from unittest.mock import patch

from rest_framework.test import APITestCase

from apps.bookings.services import create_booking
from apps.bookings.tasks import create_booking_decision_notice
from apps.bookings.test_actions import REASON
from apps.bookings.test_notices import NoticeFixture
from apps.bookings.test_rules import RulesFixture
from apps.notifications.models import Notification
from apps.spaces import locking
from apps.spaces.models import Space


class EventFixture(NoticeFixture, RulesFixture):
    def setUp(self) -> None:
        super().setUp()
        self.rename("461", "Lab", "Лаборатория", "Зертхана")

    def rename(self, number: str, en: str, ru: str, kk: str) -> None:
        Space.objects.filter(pk=self.room.pk).update(
            number=number, name=en, name_ru=ru, name_kk=kk
        )

    def event(self, request: Callable[[], object]) -> tuple:
        """Run one write and return the arguments of the task it queued."""
        self.assertEqual(len(self.queued(request)), 1)
        (call,) = self.receipt.call_args_list + self.decision.call_args_list
        return call.args


class SnapshotTest(EventFixture, APITestCase):
    def renamed_while_waiting(self, request: Callable[[], object]) -> dict:
        """The rename commits after the room was loaded and before the lock is ours."""
        original = locking.lock_for_write

        def lock(*args: object, **kwargs: object) -> None:
            self.rename("512", "Physics", "Физика", "Физика кабинеті")
            original(*args, **kwargs)

        with patch.object(locking, "lock_for_write", lock):
            return self.event(request)[2]

    def assert_new_room(self, snapshot: dict) -> None:
        self.assertEqual(snapshot["room_number"], "512")
        self.assertEqual(
            snapshot["room_names"],
            {"en": "512 Physics", "ru": "512 Физика", "kk": "512 Физика кабинеті"},
        )
        self.assertIn("512", snapshot["room"])

    def test_number_and_names_are_captured(self) -> None:
        snapshot = self.event(self.create)[2]

        self.assertEqual(snapshot["room_number"], "461")
        self.assertEqual(
            snapshot["room_names"],
            {"en": "461 Lab", "ru": "461 Лаборатория", "kk": "461 Зертхана"},
        )

    def test_room_loaded_before_a_rename(self) -> None:
        loaded = Space.objects.get(pk=self.room.pk)
        self.rename("512", "Physics", "Физика", "Физика кабинеті")
        data = {
            "space": loaded,
            "purpose": "Study",
            "start_time": self.at(10),
            "end_time": self.at(11),
        }

        self.assert_new_room(self.event(lambda: create_booking(self.owner, data))[2])

    def test_admin_approval_that_waited_out_a_rename(self) -> None:
        booking = self.stored(10)

        snapshot = self.renamed_while_waiting(
            lambda: self.admin_change(booking, 10, status="approved")
        )

        self.assertEqual(snapshot["status"], "approved")
        self.assert_new_room(snapshot)

    def test_admin_rejection_that_waited_out_a_rename(self) -> None:
        booking = self.stored(10)
        reason = {
            "rejection_reason": REASON["en"],
            "rejection_reason_ru": REASON["ru"],
            "rejection_reason_kk": REASON["kk"],
        }

        snapshot = self.renamed_while_waiting(
            lambda: self.admin_change(booking, 10, status="rejected", **reason)
        )

        self.assertEqual(snapshot["rejection_reason"], REASON)
        self.assert_new_room(snapshot)


class QueuedBeforeThisReleaseTest(EventFixture, APITestCase):
    def messages(self, strip: tuple[str, ...]) -> list[str]:
        booking = self.stored(10)
        booking_id, key, snapshot = self.event(lambda: self.act(booking, "approve"))
        for name in strip:
            snapshot.pop(name, None)
        self.rename("512", "Physics", "Физика", "Физика кабинеті")
        create_booking_decision_notice(booking_id, key, snapshot)
        notice = Notification.objects.get()
        return [notice.message, notice.message_ru, notice.message_kk]

    def test_names_without_a_number(self) -> None:
        messages = self.messages(strip=("room_number",))

        for message, room in zip(
            messages, ("461 Lab", "461 Лаборатория", "461 Зертхана"), strict=True
        ):
            self.assertIn(room, message)

    def test_single_name(self) -> None:
        messages = self.messages(strip=("room_number", "room_names"))

        for message in messages:
            self.assertIn("461", message)
            self.assertIn("Lab", message)
            self.assertNotIn("512", message)
