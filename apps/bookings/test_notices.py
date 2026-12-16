from unittest.mock import patch

from django.db import OperationalError, transaction
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.bookings.models import Booking
from apps.bookings.services import create_booking
from apps.bookings.tasks import (
    create_booking_decision_notice,
    create_booking_receipt,
)
from apps.bookings.test_actions import REASON, ActionFixture
from apps.bookings.test_api import LIST_URL, PURPOSE, detail_url
from apps.notifications.models import Notification
from apps.spaces.models import Space


class NoticeFixture(ActionFixture):

    def queued(self, request: object) -> list[tuple[str, str]]:
        """Run one write as if it committed and return (task, event key)."""
        self.receipt.reset_mock()
        self.decision.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            self.response = request()
        return [
            (name, call.args[1])
            for name, mock in (
                ("receipt", self.receipt),
                ("decision", self.decision),
            )
            for call in mock.call_args_list
        ]

    def create(self, hour: int = 10) -> object:
        self.client.force_login(self.owner)
        return self.client.post(LIST_URL, self.payload(hour), format="json")


class NoticeTriggerTest(NoticeFixture, APITestCase):

    def test_api_events_queue_once(self) -> None:
        queued = self.queued(self.create)
        booking = Booking.objects.get()
        pk = booking.pk
        self.assertEqual(queued, [("receipt", f"booking-submitted:{pk}")])
        self.assertEqual(
            self.queued(lambda: self.act(booking, "approve")),
            [("decision", f"booking-approved:{pk}")],
        )
        self.assertEqual(
            self.queued(lambda: self.act(booking, "cancel")),
            [("decision", f"booking-cancelled:{pk}")],
        )

        rejected = self.stored(12)
        data = {"rejection_reason_translations": REASON}
        self.assertEqual(
            self.queued(lambda: self.act(rejected, "reject", data=data)),
            [("decision", f"booking-rejected:{rejected.pk}")],
        )

    def test_delete_notifies_only_when_it_cancels(self) -> None:
        active = self.stored(10)
        finished = self.stored(10, Booking.Status.COMPLETED, past=True)

        self.assertEqual(
            self.queued(lambda: self.client.delete(detail_url(active))),
            [("decision", f"booking-cancelled:{active.pk}")],
        )
        self.assertEqual(
            self.queued(lambda: self.client.delete(detail_url(finished))), []
        )

    def test_edit_and_completion_are_silent(self) -> None:
        pending = self.stored(10)
        ended = self.stored(10, Booking.Status.APPROVED, past=True)

        def edit() -> object:
            return self.client.patch(
                detail_url(pending),
                {"end_time": self.at(12).isoformat()},
                format="json",
            )

        self.assertEqual(self.queued(edit), [])
        self.assertEqual(self.response.status_code, 200)
        self.assertEqual(self.queued(lambda: self.act(ended, "complete")), [])
        self.assertEqual(self.response.status_code, 200)

    def test_rejected_write_queues_nothing(self) -> None:
        booking = self.stored(10)
        approved = self.stored(12, Booking.Status.APPROVED)

        for request in (
            self.create,  # overlap
            lambda: self.act(approved, "approve"),
            lambda: self.act(booking, "approve", user=self.owner),
            lambda: self.act(booking, "reject"),
        ):
            self.assertEqual(self.queued(request), [])
            self.assertGreaterEqual(self.response.status_code, 400)
        self.assertEqual(Notification.objects.count(), 0)

    def test_rollback_queues_nothing(self) -> None:
        def write() -> None:
            with transaction.atomic():
                create_booking(
                    self.owner,
                    {
                        "space": self.room,
                        "purpose": "Study",
                        "start_time": self.at(10),
                        "end_time": self.at(11),
                    },
                )
                transaction.set_rollback(True)

        self.assertEqual(self.queued(write), [])
        self.assertEqual(Booking.objects.count(), 0)

    def test_admin_add_and_status_change(self) -> None:
        self.client.force_login(self.user)
        added = self.queued(self.post_booking)
        booking = Booking.objects.get()
        self.assertEqual(added, [("receipt", f"booking-submitted:{booking.pk}")])
        url = reverse("admin:bookings_booking_change", args=[booking.pk])

        def change(**extra: str) -> object:
            return self.client.post(
                url,
                {
                    "space": self.room.pk,
                    "purpose": "Study",
                    "purpose_ru": "Учёба",
                    "purpose_kk": "Оқу",
                    **self.split("start_time", 10),
                    **self.split("end_time", 11),
                    "status": "pending",
                    "rejection_reason": "",
                    "rejection_reason_ru": "",
                    "rejection_reason_kk": "",
                    **extra,
                },
            )

        self.assertEqual(self.queued(change), [])
        self.assertEqual(self.response.status_code, 302)
        self.assertEqual(
            self.queued(lambda: change(status="approved")),
            [("decision", f"booking-approved:{booking.pk}")],
        )

    def test_broker_failure_is_logged_and_write_kept(self) -> None:
        self.receipt.side_effect = OSError("broker down")

        with self.assertLogs("apps.abstracts.dispatch", "ERROR") as logs:
            self.queued(self.create)

        self.assertEqual(self.response.status_code, 201)
        self.assertEqual(Booking.objects.count(), 1)
        self.assertIn(
            f"event_id=booking-submitted:{Booking.objects.get().pk}",
            logs.output[0],
        )


class NoticeTaskTest(NoticeFixture, APITestCase):

    def args_of(self, request: object) -> tuple:
        self.queued(request)
        calls = self.receipt.call_args_list + self.decision.call_args_list
        return calls[0].args

    def test_task_twice_leaves_one_row(self) -> None:
        args = self.args_of(self.create)

        create_booking_receipt(*args)
        create_booking_receipt(*args)

        notice = Notification.objects.get()
        self.assertEqual(notice.event_key, args[1])
        self.assertEqual(notice.recipient, self.owner)
        self.assertEqual(notice.delivery_state, Notification.DeliveryState.PENDING)
        self.assertIn(PURPOSE["en"], notice.message)
        self.assertIn(PURPOSE["ru"], notice.message_ru)
        self.assertIn(PURPOSE["kk"], notice.message_kk)

    def test_rejection_reason_reaches_inbox_in_recipient_language(self) -> None:
        self.owner.preferred_language = "kk"
        self.owner.save()
        booking = self.stored(10)
        data = {"rejection_reason_translations": REASON}

        args = self.args_of(lambda: self.act(booking, "reject", data=data))
        create_booking_decision_notice(*args)

        notice = Notification.objects.get()
        self.assertIn(REASON["en"], notice.message)
        self.assertIn(REASON["ru"], notice.message_ru)
        self.client.force_login(self.owner)
        inbox = self.client.get("/api/v1/notifications/").json()["results"]
        self.assertEqual([row["message"] for row in inbox], [notice.message_kk])
        self.assertIn(REASON["kk"], notice.message_kk)

    def test_cancel_by_delete_records_notice(self) -> None:
        booking = self.stored(10)

        args = self.args_of(lambda: self.client.delete(detail_url(booking)))
        create_booking_decision_notice(*args)

        self.assertEqual(Notification.objects.get().booking_id, booking.pk)

    def test_snapshot_survives_later_change(self) -> None:
        booking = self.stored(10)
        approved = self.args_of(lambda: self.act(booking, "approve"))
        self.act(booking, "cancel")

        create_booking_decision_notice(*approved)

        message = Notification.objects.get().message
        self.assertIn("approved", message)
        self.assertIn("10:00", message)

    def room_messages(self, ru: str, kk: str, room: str | None = None) -> list[str]:
        """Messages of one receipt for a room with the given names."""
        Space.objects.filter(pk=self.room.pk).update(
            number="461", name="Lab", name_ru=ru, name_kk=kk
        )
        booking_id, event_key, snapshot = self.args_of(self.create)
        if room is not None:
            del snapshot["room_names"]
            snapshot["room"] = room
        create_booking_receipt(booking_id, event_key, snapshot)
        notice = Notification.objects.get()
        return [notice.message, notice.message_ru, notice.message_kk]

    def test_room_name_in_each_language(self) -> None:
        messages = self.room_messages("Лаборатория", "Зертхана")

        for message, room in zip(
            messages, ("461 Lab", "461 Лаборатория", "461 Зертхана"), strict=True
        ):
            self.assertIn(room, message)

    def test_room_without_translations_uses_english(self) -> None:
        for message in self.room_messages("", ""):
            self.assertIn("461 Lab", message)

    def test_old_string_snapshot_still_renders(self) -> None:
        for message in self.room_messages("Лаборатория", "Зертхана", room="461 Old"):
            self.assertIn("461 Old", message)

    def test_database_error_is_retried_three_times(self) -> None:
        args = self.args_of(self.create)

        with patch.object(
            Notification.objects, "get_or_create", side_effect=OperationalError
        ) as save:
            result = create_booking_receipt.apply(args)

        self.assertTrue(result.failed())
        self.assertEqual(save.call_count, 4)
