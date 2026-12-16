"""Move, cancel and archive rules, judged at the time the write runs."""

from collections.abc import Callable
from contextlib import nullcontext
from datetime import timedelta
from threading import Event
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, transaction
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from apps.bookings.models import Booking
from apps.bookings.test_actions import ActionFixture
from apps.bookings.test_api import detail_url
from apps.bookings.tests import ThreadMixin
from apps.notifications.models import Notification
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
