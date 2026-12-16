"""Move, cancel and archive rules, judged at the time the write runs."""

from collections.abc import Callable
from contextlib import nullcontext
from datetime import time, timedelta
from threading import Event
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, transaction
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from apps.bookings.models import Booking
from apps.bookings.services import update_booking
from apps.bookings.test_actions import AVAILABILITY_URL, REASON, ActionFixture
from apps.bookings.test_api import detail_url
from apps.bookings.test_rules import RulesFixture
from apps.bookings.tests import ThreadMixin
from apps.notifications.models import Notification
from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.spaces.models import Space


class ClockFixture(ActionFixture):
    """A pending request for 11:00 and a clock the test moves by hand."""

    def setUp(self) -> None:
        super().setUp()
        self.request_ = self.stored(11)
        self.clock(10, 59)
        patcher = patch("django.utils.timezone.now", side_effect=lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)

    def clock(self, hour: int, minute: int) -> None:
        self.now = self.at(hour) + timedelta(minutes=minute)

    def send(
        self,
        method: str = "patch",
        suffix: str = "",
        data: dict | None = None,
        user: object = None,
        booking: Booking | None = None,
    ) -> object:
        client = APIClient()
        client.force_authenticate(user or self.owner)
        url = detail_url(booking or self.request_) + suffix
        return getattr(client, method)(url, data or {}, format="json")

    def move(self, hour: int = 15, **kwargs: object) -> object:
        data = {
            "start_time": self.at(hour).isoformat(),
            "end_time": self.at(hour + 1).isoformat(),
        }
        return self.send(data=data, **kwargs)

    def assert_refused(
        self, request: Callable[[], object], status: int, code: str
    ) -> None:
        """Room, interval, status and event count survive the refusal."""
        before = self.snapshot(self.request_), Notification.objects.count()
        with self.captureOnCommitCallbacks(execute=True):
            response = request()
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(self.codes(response), {code})
        self.assertEqual(
            (self.snapshot(self.request_), Notification.objects.count()), before
        )
        self.receipt.assert_not_called()
        self.decision.assert_not_called()


@skipUnless(connection.vendor == "postgresql", "SQLite ignores row locks")
class WaitingAcrossStartTest(ThreadMixin, ClockFixture, APITransactionTestCase):
    """Sent at 10:59, blocked by another connection's room lock until 11:01."""

    def waited(self, request: Callable[[], object]) -> object:
        responses: list = []
        errors: list = []
        locked, release = Event(), Event()

        def hold() -> None:
            with transaction.atomic():
                Space.objects.select_for_update().get(pk=self.room.pk)
                locked.set()
                release.wait(10)

        holder = self.in_thread(hold, errors)
        self.assertTrue(locked.wait(10), errors)
        contender = self.in_thread(lambda: responses.append(request()), errors)
        contender.join(0.5)
        blocked = contender.is_alive()
        self.clock(11, 1)
        release.set()
        holder.join(10)
        contender.join(10)

        self.assertTrue(blocked, "the write did not wait for the lock")
        self.assertEqual(errors, [])
        return responses[0]

    def captureOnCommitCallbacks(self, execute: bool) -> object:
        # Commits are real here, so callbacks run by themselves.
        return nullcontext()

    def test_move(self) -> None:
        self.assert_refused(
            lambda: self.waited(self.move), 403, "move_after_start"
        )

    def test_cancel(self) -> None:
        self.assert_refused(
            lambda: self.waited(lambda: self.send("post", "cancel/")),
            403,
            "cancel_after_start",
        )

    def test_archive(self) -> None:
        self.assert_refused(
            lambda: self.waited(lambda: self.send("delete")),
            403,
            "cancel_after_start",
        )


class MoveRuleTest(ClockFixture, APITestCase):

    def deactivate_owner(self) -> None:
        self.owner.is_active = False
        self.owner.save()

    def test_owner_cannot_move_from_the_start_onwards(self) -> None:
        changes = {
            "room": {"space": self.other_room.pk},
            "start": {"start_time": self.at(15).isoformat(),
                      "end_time": self.at(16).isoformat()},
            "end": {"end_time": self.at(13).isoformat()},
        }
        for minute in (0, 1):
            self.clock(11, minute)
            for name, data in changes.items():
                with self.subTest(minute=minute, change=name):
                    self.assert_refused(
                        lambda data=data: self.send(data=data), 403, "move_after_start"
                    )

    def test_owner_can_move_before_the_start(self) -> None:
        response = self.move()

        self.assertEqual(response.status_code, 200, response.content)

    def test_purpose_is_not_a_move(self) -> None:
        self.clock(11, 1)

        response = self.send(
            data={
                "purpose_translations": {"en": "Exam", "ru": "Экзамен", "kk": "Емтихан"}
            }
        )

        self.assertEqual(response.status_code, 200, response.content)

    def test_staff_can_move_a_started_request_to_the_future(self) -> None:
        self.clock(11, 1)

        response = self.move(user=self.manager)

        self.assertEqual(response.status_code, 200, response.content)

    def test_staff_room_move_needs_a_future_interval(self) -> None:
        self.clock(11, 1)

        self.assert_refused(
            lambda: self.send(data={"space": self.other_room.pk}, user=self.manager),
            400,
            "start_in_past",
        )

    def test_staff_own_request_follows_the_owner_rule(self) -> None:
        Booking.objects.filter(pk=self.request_.pk).update(user=self.manager)
        self.clock(11, 1)

        self.assert_refused(
            lambda: self.move(user=self.manager), 403, "move_after_start"
        )

    def test_staff_move_keeps_the_pending_only_rule(self) -> None:
        Booking.objects.filter(pk=self.request_.pk).update(
            status=Booking.Status.APPROVED
        )
        self.clock(11, 1)

        self.assert_refused(
            lambda: self.move(user=self.manager), 400, "details_locked"
        )

    def test_room_only_move_needs_an_active_applicant(self) -> None:
        self.deactivate_owner()

        self.assert_refused(
            lambda: self.send(data={"space": self.other_room.pk}, user=self.manager),
            400,
            "inactive_user",
        )

    def test_staff_move_needs_an_active_applicant(self) -> None:
        self.deactivate_owner()
        self.clock(11, 1)

        self.assert_refused(
            lambda: self.move(user=self.manager), 400, "inactive_user"
        )

    def test_staff_move_needs_an_active_target(self) -> None:
        self.other_room.is_active = False
        self.other_room.save()
        data = {
            "space": self.other_room.pk,
            "start_time": self.at(15).isoformat(),
            "end_time": self.at(16).isoformat(),
        }

        self.assert_refused(
            lambda: self.send(data=data, user=self.manager), 400, "inactive_space"
        )

    def test_the_stored_start_is_read_under_the_lock(self) -> None:
        """update() leaves updated_at alone, so only a re-read sees it."""
        loaded = Booking.objects.get(pk=self.request_.pk)
        Booking.objects.filter(pk=loaded.pk).update(
            start_time=self.at(10), end_time=self.at(11)
        )

        with self.assertRaises(PermissionDenied):
            update_booking(loaded, {"space": self.other_room}, self.owner)


class AdminMoveRuleTest(ClockFixture, RulesFixture, APITestCase):

    def setUp(self) -> None:
        super().setUp()
        self.clock(11, 1)

    def test_own_started_request_cannot_be_moved(self) -> None:
        Booking.objects.filter(pk=self.request_.pk).update(user=self.user)

        response = self.admin_change(self.request_, 15)

        self.assertEqual(self.form_codes(response), {"move_after_start"})
        self.request_.refresh_from_db()
        self.assertEqual(self.request_.start_time, self.at(11))

    def test_a_field_error_is_not_reported_as_a_move(self) -> None:
        Booking.objects.filter(pk=self.request_.pk).update(user=self.user)

        response = self.admin_change(
            self.request_, 11, user=self.user.pk, start_time_1="not a time"
        )

        self.assertNotIn("move_after_start", self.form_codes(response))
        self.assertIn("invalid", self.form_codes(response))

    def test_room_only_move_needs_an_active_applicant(self) -> None:
        self.clock(10, 59)
        self.deactivate()

        response = self.admin_change(self.request_, 11, space=self.other_room.pk)

        self.assertEqual(self.form_codes(response), {"inactive_user"})

    def deactivate(self) -> None:
        self.owner.is_active = False
        self.owner.save()


class MoveRecheckTest(ClockFixture, APITestCase):
    """Slot checks and events around a move requested before the start."""

    def availability(self, hour: int) -> dict[str, object]:
        response = self.client.get(
            AVAILABILITY_URL,
            {
                "space": self.room.pk,
                "start": self.at(hour).isoformat(),
                "end": self.at(hour + 1).isoformat(),
            },
        )
        return response.json()

    def test_move_onto_another_booking(self) -> None:
        self.stored(15, user=self.other)

        self.assert_refused(self.move, 400, "overlap")

    def test_move_outside_opening_hours(self) -> None:
        self.assert_refused(lambda: self.move(21), 400, "closed_hours")

    def test_move_into_a_blocked_period(self) -> None:
        BlockedPeriod.objects.create(
            space=self.room,
            start_time=self.at(15),
            end_time=self.at(16),
            reason="Repair",
        )

        self.assert_refused(self.move, 400, "blocked")

    def test_move_next_to_another_booking(self) -> None:
        self.stored(15, user=self.other)

        response = self.move(16)

        self.assertEqual(response.status_code, 200, response.content)

    def test_move_over_its_own_slot(self) -> None:
        response = self.send(
            data={
                "start_time": (self.at(11) + timedelta(minutes=30)).isoformat(),
                "end_time": (self.at(12) + timedelta(minutes=30)).isoformat(),
            }
        )

        self.assertEqual(response.status_code, 200, response.content)

    def test_original_slot_is_still_held_after_a_refused_move(self) -> None:
        BlockedPeriod.objects.create(
            space=self.room,
            start_time=self.at(15),
            end_time=self.at(16),
            reason="Repair",
        )
        taken = {"available": False, "reasons": ["overlap"]}
        self.assertEqual(self.availability(11), taken)

        self.assert_refused(self.move, 400, "blocked")

        self.assertEqual(self.availability(11), taken)
        self.assertEqual(self.availability(16), {"available": True, "reasons": []})

    def test_inactive_applicant_can_still_be_closed_out(self) -> None:
        self.owner.is_active = False
        self.owner.save()
        rejected = self.stored(13)
        cases = (
            ("cancel/", self.request_, {}),
            ("reject/", rejected, {"rejection_reason_translations": REASON}),
        )

        for suffix, booking, data in cases:
            with self.subTest(action=suffix):
                self.decision.reset_mock()
                with self.captureOnCommitCallbacks() as callbacks:
                    response = self.send(
                        "post", suffix, data, user=self.manager, booking=booking
                    )
                self.assertEqual(response.status_code, 200, response.content)
                self.decision.assert_not_called()
                for callback in callbacks:
                    callback()
                self.decision.assert_called_once()


@skipUnless(connection.vendor == "postgresql", "SQLite ignores row locks")
class ConcurrentMoveTest(ThreadMixin, ClockFixture, APITransactionTestCase):

    def test_two_moves_into_one_slot(self) -> None:
        """From rooms A and B into room C, so only the target lock is shared."""
        third = Space.objects.create(
            building=self.room.building,
            space_type=self.room.space_type,
            name="Room",
            number="103",
            floor=1,
            capacity=10,
        )
        OpeningHours.objects.create(
            space=third,
            weekday=self.day.weekday(),
            opens_at=time(8),
            closes_at=time(20),
        )
        first = self.request_
        second = self.stored(13, user=self.other)
        Booking.objects.filter(pk=second.pk).update(space=self.other_room)
        second.refresh_from_db()
        data = {
            "space": third.pk,
            "start_time": self.at(15).isoformat(),
            "end_time": self.at(16).isoformat(),
        }
        saved, release = Event(), Event()
        responses: dict[int, object] = {}
        errors: list = []
        original = Booking.save

        def save(booking: Booking, *args: object, **kwargs: object) -> None:
            original(booking, *args, **kwargs)
            if booking.pk == first.pk:
                saved.set()
                release.wait(10)

        def moving(booking: Booking, user: object) -> Callable[[], None]:
            def work() -> None:
                responses[booking.pk] = self.send(
                    data=data, user=user, booking=booking
                )

            return work

        with patch.object(Booking, "save", save):
            holder = self.in_thread(moving(first, self.owner), errors)
            self.assertTrue(saved.wait(10), errors)
            contender = self.in_thread(moving(second, self.other), errors)
            contender.join(0.5)
            blocked = contender.is_alive()
            release.set()
            holder.join(10)
            contender.join(10)

        self.assertTrue(blocked, "the second move did not wait for the target room")
        self.assertEqual(errors, [])
        self.assertEqual(responses[first.pk].status_code, 200)
        self.assertEqual(responses[second.pk].status_code, 400)
        self.assertEqual(self.codes(responses[second.pk]), {"overlap"})
        self.assertEqual(Booking.objects.get(space=third).pk, first.pk)
        self.assertEqual(Booking.objects.get(pk=second.pk).space, self.other_room)
