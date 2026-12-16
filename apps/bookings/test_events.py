"""What a booking event freezes, and what the worker later makes of it."""

from collections.abc import Callable
from typing import ClassVar
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.db import transaction
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.bookings.models import Booking
from apps.bookings.services import change_status, create_booking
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
        reason = REASON["ru"]

        snapshot = self.renamed_while_waiting(
            lambda: self.admin_change(
                booking, 10, status="rejected", rejection_reason=reason
            )
        )

        self.assertEqual(snapshot["rejection_reason"], dict.fromkeys(REASON, reason))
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


class AdminLanguageTest(EventFixture, APITestCase):
    COLUMNS: ClassVar[dict[str, tuple[str, ...]]] = {
        "ru": (
            "Заявитель",
            "Комната",
            "Время начала",
            "Время окончания",
            "Статус",
            "Рассмотрел",
        ),
        "kk": (
            "Өтінім беруші",
            "Бөлме",
            "Басталу уақыты",
            "Аяқталу уақыты",
            "Күйі",
            "Қараған",
        ),
    }
    FORM: ClassVar[dict[str, tuple[str, ...]]] = {
        "ru": ("Заявка", "Модерация", "Даты записи", "Дата рассмотрения"),
        "kk": ("Өтінім", "Модерация", "Жазба күндері", "Қаралған уақыты"),
    }
    CAPTION: ClassVar[dict[str, str]] = {
        "ru": "Бронирование №%s (Ожидает рассмотрения)",
        "kk": "№%s брондау (Қарауды күтуде)",
    }

    def speak(self, language: str) -> None:
        self.user.preferred_language = language
        self.user.save()

    def test_columns(self) -> None:
        self.stored(10)
        url = reverse("admin:bookings_booking_changelist")
        for language, columns in self.COLUMNS.items():
            self.speak(language)
            response = self.admin.get(url)
            for text in columns:
                with self.subTest(language=language, column=text):
                    self.assertContains(response, text)

    def test_form_labels_and_status_caption(self) -> None:
        booking = self.stored(10)
        url = reverse("admin:bookings_booking_change", args=[booking.pk])
        for language, labels in self.FORM.items():
            self.speak(language)
            response = self.admin.get(url)
            for text in (*labels, self.CAPTION[language] % booking.pk):
                with self.subTest(language=language, label=text):
                    self.assertContains(response, text)
            for name in ("purpose", "rejection_reason"):
                self.assertContains(response, f'name="{name}"')
                self.assertNotContains(response, f'name="{name}_ru"')
                self.assertNotContains(response, f'name="{name}_kk"')

    def test_moderation_feedback(self) -> None:
        for hour, language, button, expected in (
            (10, "ru", "_save", "успешно изменен"),
            (12, "kk", "_save", "сәтті өзгертілді"),
            (14, "kk", "_continue", "төменде қайта өңдей аласыз"),
            (16, "kk", "_addanother", "Төменде тағы бір"),
        ):
            booking = self.stored(hour)
            self.speak(language)
            data = {
                **self.split("start_time", hour),
                **self.split("end_time", hour + 1),
            }
            with self.captureOnCommitCallbacks(execute=True):
                response = self.admin.post(
                    reverse("admin:bookings_booking_change", args=[booking.pk]),
                    {
                        **self.admin_data(hour),
                        **data,
                        "status": "approved",
                        "rejection_reason": "",
                        "rejection_reason_ru": "",
                        "rejection_reason_kk": "",
                        button: "1",
                    },
                )
            self.assertEqual(response.status_code, 302)
            message = str(list(get_messages(response.wsgi_request))[-1])
            with self.subTest(language=language):
                self.assertIn(expected, message)
                self.assertNotIn("Booking", message)


class DelayedWorkerTest(EventFixture, APITestCase):
    """The room is renamed between the commit and the worker."""

    ROOMS: ClassVar[dict[str, str]] = {
        "en": "461 Lab",
        "ru": "461 Лаборатория",
        "kk": "461 Зертхана",
    }
    DECISIONS: ClassVar[dict[str, dict[str, str]]] = {
        "approved": {"en": "approved", "ru": "одобрено", "kk": "мақұлданды"},
        "rejected": {"en": "rejected", "ru": "отклонено", "kk": "қабылданбады"},
    }

    def inbox(self, language: str) -> list[str]:
        self.owner.preferred_language = language
        self.owner.save()
        self.client.force_login(self.owner)
        response = self.client.get("/api/v1/notifications/")
        return [row["message"] for row in response.json()["results"]]

    def decide(self, action: str, status: str, data: dict) -> None:
        booking = self.stored(10)
        args = self.event(lambda: self.act(booking, action, data=data))
        self.assertEqual(args[:2], (booking.pk, f"booking-{status}:{booking.pk}"))
        self.assertEqual(args[2]["status"], status)
        self.assertEqual(self.response.json()["status"], status)
        self.rename("512", "Physics", "Физика", "Физика кабинеті")

        create_booking_decision_notice(*args)

        for language, room in self.ROOMS.items():
            with self.subTest(language=language):
                (message,) = self.inbox(language)
                self.assertIn(room, message)
                self.assertIn(self.DECISIONS[status][language], message.lower())
                self.assertNotIn("512", message)
                if data:
                    self.assertIn(REASON[language], message)

    def test_approval(self) -> None:
        self.decide("approve", "approved", {})

    def test_rejection(self) -> None:
        self.decide("reject", "rejected", {"rejection_reason_translations": REASON})


class ReplayAndFailureTest(EventFixture, APITestCase):
    def test_replay_adds_nothing(self) -> None:
        booking = self.stored(10)
        args = self.event(lambda: self.act(booking, "approve"))
        create_booking_decision_notice(*args)
        first = Notification.objects.values().get()

        self.rename("512", "Physics", "Физика", "Физика кабинеті")
        create_booking_decision_notice(*args)

        self.assertEqual(Notification.objects.values().get(), first)

    def test_rolled_back_decision(self) -> None:
        booking = self.stored(10)

        def write() -> None:
            with transaction.atomic():
                change_status(booking, Booking.Status.APPROVED, self.manager)
                transaction.set_rollback(True)

        self.assertEqual(self.queued(write), [])
        self.assertFalse(Notification.objects.exists())
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.PENDING)

    def test_failed_admin_rejection(self) -> None:
        booking = self.stored(10)

        queued = self.queued(lambda: self.admin_change(booking, 10, status="rejected"))

        self.assertEqual(queued, [])
        self.assertIn("rejection_reason_required", self.form_codes(self.response))
        self.assertFalse(Notification.objects.exists())
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.PENDING)
