from datetime import time, timedelta

from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.bookings.fixtures import seed_bookings
from apps.bookings.models import Booking
from apps.bookings.test_api import BookingApiFixture
from apps.spaces.usage import build_usage_summary


class SeedBookingsTest(BookingApiFixture, TestCase):
    """FIN-BKG-05: the demo bookings survive any number of seed runs."""

    def setUp(self) -> None:
        super().setUp()
        self.day = timezone.localtime(self.at(10)).date()
        self.first = self.seed()

    def seed(self, days_later: int = 0) -> object:
        return seed_bookings(
            student=self.owner,
            room=self.room,
            day=self.day + timedelta(days=days_later),
        )

    def test_same_day_rerun(self) -> None:
        again = self.seed()

        self.assertEqual(again.pending.pk, self.first.pending.pk)
        self.assertEqual(again.completed.pk, self.first.completed.pk)
        self.assertEqual(Booking.objects.count(), 2)

    def test_later_day_moves_pending(self) -> None:
        again = self.seed(days_later=7)

        start = timezone.localtime(again.pending.start_time)
        self.assertEqual(again.pending.pk, self.first.pending.pk)
        self.assertEqual(start.date(), self.day + timedelta(days=7))
        self.assertEqual(start.time(), time(10))

    def test_approved_is_left_alone(self) -> None:
        approved = self.first.pending
        approved.status = Booking.Status.APPROVED
        approved.save()

        again = self.seed(days_later=7)

        self.assertNotEqual(again.pending.pk, approved.pk)
        self.assertEqual(again.pending.status, Booking.Status.PENDING)
        approved.refresh_from_db()
        self.assertEqual(approved.status, Booking.Status.APPROVED)
        self.assertEqual(approved.start_time, self.first.pending.start_time)

    def test_approved_same_day_is_reused(self) -> None:
        approved = self.first.pending
        approved.status = Booking.Status.APPROVED
        approved.save()

        again = self.seed()

        self.assertEqual(again.pending.pk, approved.pk)
        self.assertEqual(Booking.objects.count(), 2)

    def test_archived_pending_is_replaced(self) -> None:
        Booking.objects.filter(pk=self.first.pending.pk).update(
            status=Booking.Status.CANCELLED, deleted_at=timezone.now()
        )

        again = self.seed()

        self.assertNotEqual(again.pending.pk, self.first.pending.pk)
        self.assertIsNone(again.pending.deleted_at)

    def test_completed_is_counted_once_after_a_month(self) -> None:
        old = self.first.completed
        Booking.objects.filter(pk=old.pk).update(
            start_time=old.start_time - timedelta(days=30),
            end_time=old.end_time - timedelta(days=30),
            deleted_at=timezone.now(),
        )

        again = self.seed()

        self.assertEqual(again.completed.pk, old.pk)
        self.assertEqual(again.completed.start_time, old.start_time)
        self.assertIsNone(again.completed.deleted_at)
        self.assertEqual(build_usage_summary()["total_bookings"], 1)

    def test_busy_slot_is_a_command_error(self) -> None:
        Booking.objects.filter(pk=self.first.pending.pk).update(
            status=Booking.Status.CANCELLED, deleted_at=timezone.now()
        )
        self.stored(10, user=self.other)

        with self.assertRaises(CommandError):
            self.seed()

    def test_next_hour_stays_free(self) -> None:
        self.stored(11, user=self.other).full_clean()
