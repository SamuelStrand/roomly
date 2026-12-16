from collections.abc import Callable
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from apps.bookings.models import Booking
from apps.bookings.tasks import complete_ended_bookings
from apps.bookings.test_api import BookingApiFixture
from apps.spaces.locking import lock_for_write

Status = Booking.Status


class CompleteEndedBookingsTest(BookingApiFixture, TestCase):

    def run_task(self, **kwargs: int) -> dict[str, int]:
        """Run with the clock at 15:00 of the test day."""
        with patch("django.utils.timezone.now", return_value=self.at(15)):
            return complete_ended_bookings(**kwargs)

    def statuses(self, *bookings: Booking) -> list[str]:
        return [Booking.objects.get(pk=item.pk).status for item in bookings]

    def test_only_ended_approved_change(self) -> None:
        reviewed_at = timezone.now()
        ended = self.stored(10, Status.APPROVED)
        Booking.objects.filter(pk=ended.pk).update(
            reviewed_by=self.manager, reviewed_at=reviewed_at
        )
        at_clock = self.stored(14, Status.APPROVED)  # ends exactly at 15:00
        future = self.stored(16, Status.APPROVED)
        rejected = self.stored(11, Status.REJECTED)
        cancelled = self.stored(12, Status.CANCELLED)
        pending = self.stored(13, Status.PENDING)
        archived = self.stored(9, Status.APPROVED)
        Booking.objects.filter(pk=archived.pk).update(deleted_at=reviewed_at)

        counts = self.run_task()

        self.assertEqual(counts, {"selected": 2, "updated": 2, "skipped": 0})
        self.assertEqual(
            self.statuses(
                ended, at_clock, future, rejected, cancelled, pending, archived
            ),
            [
                "completed",
                "completed",
                "approved",
                "rejected",
                "cancelled",
                "pending",
                "approved",
            ],
        )
        ended.refresh_from_db()
        self.assertEqual(ended.reviewed_by, self.manager)
        self.assertEqual(ended.reviewed_at, reviewed_at)

    def test_second_run_updates_nothing(self) -> None:
        self.stored(10, Status.APPROVED)

        self.run_task()
        counts = self.run_task()

        self.assertEqual(counts, {"selected": 0, "updated": 0, "skipped": 0})

    def test_batches(self) -> None:
        for hour in (9, 10, 11):
            self.stored(hour, Status.APPROVED)

        counts = self.run_task(batch_size=1)

        self.assertEqual(counts, {"selected": 3, "updated": 3, "skipped": 0})

    def test_concurrent_change_is_skipped(self) -> None:
        def cancel(booking: Booking) -> None:
            Booking.objects.filter(pk=booking.pk).update(status=Status.CANCELLED)

        def archive(booking: Booking) -> None:
            Booking.objects.filter(pk=booking.pk).update(deleted_at=self.at(9))

        def edit(booking: Booking) -> None:
            Booking.objects.get(pk=booking.pk).save()  # moves updated_at

        for change, expected in (
            (cancel, Status.CANCELLED),
            (archive, Status.APPROVED),
            (edit, Status.APPROVED),
        ):
            with self.subTest(change=change.__name__):
                booking = self.stored(10, Status.APPROVED)

                def locked(
                    instance: Booking, update: Callable[[Booking], None] = change
                ) -> None:
                    update(instance)
                    lock_for_write(instance)

                with patch("apps.bookings.tasks.lock_for_write", locked):
                    counts = self.run_task()

                self.assertEqual(
                    counts, {"selected": 1, "updated": 0, "skipped": 1}
                )
                self.assertEqual(self.statuses(booking), [expected])
                booking.delete()  # archive it, so the next case selects one row

    def test_counts_are_logged(self) -> None:
        self.stored(10, Status.APPROVED)

        with self.assertLogs("apps.bookings.tasks", "INFO") as logs:
            self.run_task()

        self.assertIn("selected=1 updated=1 skipped=0", logs.output[-1])

    def test_slot_is_active(self) -> None:
        self.assertEqual(
            settings.CELERY_BEAT_SCHEDULE["complete-ended-bookings"]["task"],
            complete_ended_bookings.name,
        )
