from rest_framework.test import APITestCase

from apps.bookings.models import Booking
from apps.bookings.test_api import (
    LIST_URL,
    BookingApiFixture,
    detail_url,
)
from apps.users.models import CustomUser

AVAILABILITY_URL = f"{LIST_URL}availability/"
REASON = {"en": "Busy", "ru": "Занято", "kk": "Бос емес"}


class ActionFixture(BookingApiFixture):

    def act(
        self,
        booking: Booking,
        name: str,
        user: CustomUser | None = None,
        data: dict | None = None,
    ) -> object:
        self.client.force_login(user or self.manager)
        return self.client.post(
            f"{detail_url(booking)}{name}/", data or {}, format="json"
        )

    def snapshot(self, booking: Booking) -> dict[str, object]:
        return Booking.objects.filter(pk=booking.pk).values().get()


class BookingActionTest(ActionFixture, APITestCase):

    def test_approve_and_reject_stamp_reviewer(self) -> None:
        approved, rejected = self.stored(hour=10), self.stored(hour=12)

        first = self.act(approved, "approve")
        second = self.act(
            rejected, "reject", data={"rejection_reason_translations": REASON}
        )

        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(second.status_code, 200, second.content)
        self.assertEqual(first.json()["status"], "approved")
        approved.refresh_from_db()
        rejected.refresh_from_db()
        for booking in (approved, rejected):
            self.assertEqual(booking.reviewed_by, self.manager)
            self.assertIsNotNone(booking.reviewed_at)
        self.assertEqual(
            (rejected.status, rejected.rejection_reason_kk),
            ("rejected", "Бос емес"),
        )

    def test_reject_requires_a_reason_or_complete_legacy_payload(self) -> None:
        booking = self.stored()
        before = self.snapshot(booking)

        for data in ({}, {"rejection_reason_translations": {"en": "Busy"}}):
            with self.subTest(data=data):
                response = self.act(booking, "reject", data=data)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(self.snapshot(booking), before)

    def test_reject_accepts_one_reason(self) -> None:
        booking = self.stored()
        response = self.act(
            booking, "reject", data={"rejection_reason": "Аудитория занята"}
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data["rejection_reason"], "Аудитория занята")
        booking.refresh_from_db()
        self.assertEqual(booking.rejection_reason_kk, "Аудитория занята")

    def test_wrong_actor_changes_nothing(self) -> None:
        booking = self.stored()
        before = self.snapshot(booking)

        for name in ("approve", "reject", "complete"):
            for user, status in (
                (self.owner, 403),
                (self.viewer, 403),
                (self.other, 404),
            ):
                with self.subTest(name=name, user=user.email):
                    response = self.act(booking, name, user=user)
                    self.assertEqual(response.status_code, status)
        self.assertEqual(
            self.act(booking, "cancel", user=self.other).status_code, 404
        )
        self.assertEqual(self.snapshot(booking), before)

    def test_repeat_and_invalid_transitions(self) -> None:
        cases = (
            (self.stored(10, Booking.Status.APPROVED), "approve"),
            (self.stored(11, Booking.Status.CANCELLED), "cancel"),
            (self.stored(12, Booking.Status.REJECTED), "approve"),
            (self.stored(13, Booking.Status.PENDING), "complete"),
            (self.stored(14, Booking.Status.COMPLETED, past=True), "cancel"),
        )

        for booking, name in cases:
            with self.subTest(status=booking.status, name=name):
                before = self.snapshot(booking)
                response = self.act(booking, name)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(self.codes(response), {"forbidden_transition"})
                self.assertEqual(self.snapshot(booking), before)

    def test_complete_only_after_end(self) -> None:
        future = self.stored(10, Booking.Status.APPROVED)
        ended = self.stored(10, Booking.Status.APPROVED, past=True)

        early = self.act(future, "complete")
        done = self.act(ended, "complete")

        self.assertEqual(early.status_code, 400, early.content)
        self.assertEqual(self.codes(early), {"not_ended"})
        self.assertEqual(done.status_code, 200, done.content)
        ended.refresh_from_db()
        self.assertEqual(ended.status, Booking.Status.COMPLETED)
        self.assertIsNone(ended.reviewed_by)

    def test_cancel_rules(self) -> None:
        upcoming = self.stored(10, Booking.Status.APPROVED)
        started = self.stored(10, Booking.Status.APPROVED, past=True)

        before_start = self.act(upcoming, "cancel", user=self.owner)
        late = self.act(started, "cancel", user=self.owner)
        by_staff = self.act(started, "cancel")

        self.assertEqual(before_start.status_code, 200, before_start.content)
        self.assertEqual(late.status_code, 403, late.content)
        self.assertEqual(self.codes(late), {"cancel_after_start"})
        self.assertEqual(by_staff.status_code, 200, by_staff.content)
        self.assertIsNone(by_staff.json()["reviewed_by"])
        self.client.force_login(self.owner)
        again = self.client.post(LIST_URL, self.payload(10), format="json")
        self.assertEqual(again.status_code, 201, again.content)

    def test_adjacent_accepted(self) -> None:
        for hour in (10, 11):
            response = self.client.post(LIST_URL, self.payload(hour), format="json")
            self.assertEqual(response.status_code, 201, response.content)


class BookingAvailabilityTest(ActionFixture, APITestCase):

    def query(self, **params: object) -> object:
        data = {
            "space": self.room.pk,
            "start": self.at(10).isoformat(),
            "end": self.at(11).isoformat(),
            **params,
        }
        return self.client.get(
            AVAILABILITY_URL,
            {key: value for key, value in data.items() if value is not None},
        )

    def test_availability_preview(self) -> None:
        self.stored(10, user=self.other)

        busy = self.query()
        adjacent = self.query(
            start=self.at(11).isoformat(), end=self.at(12).isoformat()
        )

        self.assertEqual(busy.status_code, 200, busy.content)
        self.assertEqual(busy.json(), {"available": False, "reasons": ["overlap"]})
        self.assertEqual(adjacent.json(), {"available": True, "reasons": []})
        self.assertEqual(Booking.objects.count(), 1)

    def test_availability_reports_room_state(self) -> None:
        self.room.is_active = False
        self.room.save()

        response = self.query(
            start=self.at(21).isoformat(), end=self.at(22).isoformat()
        )

        self.assertEqual(
            response.json()["reasons"], ["closed_hours", "inactive_space"]
        )

    def test_availability_bad_input(self) -> None:
        cases = (
            {"space": None},
            {"start": None},
            {"start": "tomorrow"},
            {"space": 999999},
            {"space": "abc"},
            {"end": self.at(10).isoformat()},
        )

        for params in cases:
            with self.subTest(params=params):
                self.assertEqual(self.query(**params).status_code, 400)


class BookingQuotaTest(ActionFixture, APITestCase):

    def test_create_quota(self) -> None:
        first = self.client.post(LIST_URL, self.payload(), format="json")
        for _ in range(9):
            response = self.client.post(LIST_URL, self.payload(), format="json")
            self.assertEqual(response.status_code, 400)

        blocked = self.client.post(LIST_URL, self.payload(12), format="json")

        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(blocked.status_code, 429, blocked.content)
        self.assertIn("Retry-After", blocked.headers)
        self.assertEqual(Booking.objects.count(), 1)
        url = detail_url(Booking.objects.get())
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(LIST_URL).status_code, 200)
