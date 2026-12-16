"""The same booking decisions through the API and Admin, in three languages."""

from collections.abc import Callable
from datetime import timedelta
from threading import Event
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from apps.bookings.models import Booking
from apps.bookings.tasks import NOTICE_TEMPLATES
from apps.bookings.test_actions import REASON
from apps.bookings.test_api import (
    LIST_URL,
    BookingApiFixture,
    detail_url,
)
from apps.bookings.tests import ThreadMixin
from apps.schedules.models import BlockedPeriod
from apps.spaces.locking import save_with_locks

LANGUAGES = ("en", "ru", "kk")
Status = Booking.Status


class RulesFixture(BookingApiFixture):

    def setUp(self) -> None:
        super().setUp()
        self.admin = Client()
        self.admin.force_login(self.user)

    def active(self) -> int:
        return Booking.objects.filter(status__in=Booking.ACTIVE_STATUSES).count()

    def api_create(self, hour: int, **extra: object) -> set[str]:
        self.client.force_login(self.owner)
        response = self.client.post(
            LIST_URL, self.payload(hour, **extra), format="json"
        )
        return set() if response.status_code == 201 else self.codes(response)

    def admin_data(self, hour: int, **extra: object) -> dict[str, object]:
        return {
            "user": self.owner.pk,
            "space": self.room.pk,
            "purpose": "Study",
            "purpose_ru": "Учёба",
            "purpose_kk": "Оқу",
            **self.split("start_time", hour),
            **self.split("end_time", hour + 1),
            **extra,
        }

    def form_codes(self, response: object) -> set[str]:
        if response.status_code == 302:
            return set()
        errors = response.context["adminform"].form.errors.as_data()
        return {item.code for items in errors.values() for item in items}

    def admin_create(self, hour: int, **extra: object) -> set[str]:
        return self.form_codes(
            self.admin.post(
                reverse("admin:bookings_booking_add"),
                self.admin_data(hour, **extra),
            )
        )

    def admin_change(self, booking: Booking, hour: int, **extra: object) -> object:
        data = self.admin_data(hour)
        data.update(
            {
                "status": booking.status,
                "rejection_reason": "",
                "rejection_reason_ru": "",
                "rejection_reason_kk": "",
                **extra,
            }
        )
        return self.admin.post(
            reverse("admin:bookings_booking_change", args=[booking.pk]), data
        )


class RuleMatrixTest(RulesFixture, APITestCase):

    def test_rejections_match(self) -> None:
        self.stored(10, Status.APPROVED)
        BlockedPeriod.objects.create(
            space=self.room,
            start_time=self.at(14),
            end_time=self.at(15),
            reason="Repair",
        )
        self.other_room.is_active = False
        self.other_room.save()
        cases = (
            ("overlap", 10, {}),
            ("closed_hours", 21, {}),
            ("blocked", 14, {}),
            ("inactive_space", 12, {"space": self.other_room.pk}),
        )

        for code, hour, extra in cases:
            with self.subTest(code=code):
                self.assertEqual(self.api_create(hour, **extra), {code})
                self.assertEqual(self.admin_create(hour, **extra), {code})
                self.assertEqual(Booking.objects.count(), 1)

    def test_adjacent_accepted(self) -> None:
        self.stored(10, Status.APPROVED)

        self.assertEqual(self.api_create(11), set())
        self.assertEqual(self.admin_create(9), set())
        self.assertEqual(self.active(), 3)

    def test_self_edit_accepted(self) -> None:
        booking = self.stored(10)
        self.client.force_login(self.owner)

        api = self.client.patch(
            detail_url(booking),
            {"end_time": self.at(12).isoformat()},
            format="json",
        )
        booking.refresh_from_db()
        admin = self.admin_change(booking, 10, **self.split("end_time", 13))

        self.assertEqual(api.status_code, 200, api.content)
        self.assertEqual(admin.status_code, 302)
        booking.refresh_from_db()
        self.assertEqual(booking.end_time, self.at(13))

    def test_invalid_transition_refused(self) -> None:
        booking = self.stored(10, Status.APPROVED)
        self.client.force_login(self.manager)

        api = self.client.post(
            f"{detail_url(booking)}reject/",
            {"rejection_reason_translations": REASON},
            format="json",
        )
        # Admin does not even offer a forbidden status.
        admin = self.admin_change(booking, 10, status="rejected")

        self.assertEqual(self.codes(api), {"forbidden_transition"})
        self.assertEqual(self.form_codes(admin), {"invalid_choice"})
        booking.refresh_from_db()
        self.assertEqual(booking.status, Status.APPROVED)

    def test_rejected_and_cancelled_release_time(self) -> None:
        for status in (Status.REJECTED, Status.CANCELLED):
            with self.subTest(status=status):
                Booking.objects.all().delete()
                self.stored(10, status)
                self.stored(12, status)

                self.assertEqual(self.api_create(10), set())
                self.assertEqual(self.admin_create(12), set())


class TranslationTest(RulesFixture, APITestCase):

    def speak(self, language: str) -> None:
        for user in (self.owner, self.manager, self.user):
            user.preferred_language = language
            user.save()

    def errors(self) -> dict[str, tuple[str, str]]:
        """Collect one (code, message) for each business error."""
        pending, approved = self.pending, self.approved
        started = self.started

        def post(user: object, url: str, data: dict) -> object:
            self.client.force_login(user)
            return self.client.post(url, data, format="json")

        def patch_(url: str, data: dict) -> object:
            self.client.force_login(self.owner)
            return self.client.patch(url, data, format="json")

        past = timezone.now() - timedelta(days=1)
        responses = {
            "overlap": post(self.owner, LIST_URL, self.payload(10)),
            "closed_hours": post(self.owner, LIST_URL, self.payload(21)),
            "blocked": post(self.owner, LIST_URL, self.payload(14)),
            "inactive_space": post(
                self.owner, LIST_URL, self.payload(16, space=self.other_room.pk)
            ),
            "start_in_past": post(
                self.owner,
                LIST_URL,
                self.payload(
                    16,
                    start_time=past.isoformat(),
                    end_time=(past + timedelta(minutes=30)).isoformat(),
                ),
            ),
            "time_order": post(
                self.owner,
                LIST_URL,
                self.payload(16, end_time=self.at(15).isoformat()),
            ),
            "details_locked": patch_(
                detail_url(approved), {"end_time": self.at(14).isoformat()}
            ),
            "forbidden_transition": post(
                self.manager, f"{detail_url(approved)}approve/", {}
            ),
            "not_ended": post(
                self.manager, f"{detail_url(approved)}complete/", {}
            ),
            "move_after_start": patch_(
                detail_url(self.started_pending), {"space": self.other_room.pk}
            ),
            "cancel_after_start": post(
                self.owner, f"{detail_url(started)}cancel/", {}
            ),
        }
        self.assertIsNotNone(pending)
        found = {}
        for name, response in responses.items():
            self.assertGreaterEqual(response.status_code, 400, name)
            (value,) = response.json()["errors"].values()
            item = value[0] if isinstance(value, list) else value
            found[name] = (item["code"], item["message"])
        return found

    def test_errors_translated_codes_stable(self) -> None:
        self.pending = self.stored(10)
        self.approved = self.stored(12, Status.APPROVED)
        self.started = self.stored(10, Status.APPROVED, past=True)
        self.started_pending = self.stored(12, past=True)
        BlockedPeriod.objects.create(
            space=self.room,
            start_time=self.at(14),
            end_time=self.at(15),
            reason="Repair",
        )
        self.other_room.is_active = False
        self.other_room.save()
        results = {}

        for language in LANGUAGES:
            self.speak(language)
            # Each pass creates six times; keep it under the create quota.
            with override_settings(RATE_KEY_PREFIX=f"test:{uuid4().hex}"):
                results[language] = self.errors()

        for name in results["en"]:
            with self.subTest(name=name):
                codes = {results[language][name][0] for language in LANGUAGES}
                texts = {results[language][name][1] for language in LANGUAGES}
                self.assertEqual(codes, {name})
                self.assertEqual(len(texts), 3, texts)

    def test_admin_shows_the_same_translated_message(self) -> None:
        self.stored(10, Status.APPROVED)
        self.speak("ru")

        response = self.admin.post(
            reverse("admin:bookings_booking_add"), self.admin_data(10)
        )
        self.client.force_login(self.owner)
        api = self.client.post(LIST_URL, self.payload(10), format="json")

        message = api.json()["errors"]["non_field_errors"][0]["message"]
        self.assertIn("бронирование", message)
        self.assertContains(response, message)

    def test_status_labels_and_notices_translated(self) -> None:
        texts = {}
        for language in LANGUAGES:
            with translation.override(language):
                texts[language] = [str(label) for label in Status.labels] + [
                    str(template) for template in NOTICE_TEMPLATES.values()
                ]

        for english, russian, kazakh in zip(*texts.values()):
            with self.subTest(text=english):
                self.assertEqual(len({english, russian, kazakh}), 3)


@skipUnless(connection.vendor == "postgresql", "SQLite ignores row locks")
class EntryPointRaceTest(ThreadMixin, RulesFixture, APITransactionTestCase):
    """The first write is saved but not committed while the second arrives."""

    def setUp(self) -> None:
        super().setUp()
        self.first_api, self.second_api = APIClient(), APIClient()
        self.first_api.force_login(self.owner)
        self.second_api.force_login(self.other)

    def race(
        self, first: Callable, second: Callable, pause_at: str
    ) -> tuple[object, object, list]:
        saved, release = Event(), Event()
        results: dict[str, object] = {}
        errors: list = []

        def pause(*args: object) -> None:
            saved.set()
            release.wait(10)

        with patch(pause_at, pause):
            holder = self.in_thread(
                lambda: results.update(first=first()), errors
            )
            self.assertTrue(saved.wait(10), errors)
            contender = self.in_thread(
                lambda: results.update(second=second()), errors
            )
            contender.join(0.5)
            blocked = contender.is_alive()
            release.set()
            holder.join(10)
            contender.join(10)

        self.assertTrue(blocked, "the second write did not wait for the lock")
        return results.get("first"), results.get("second"), errors

    def api_post(self, client: APIClient) -> Callable:
        return lambda: client.post(LIST_URL, self.payload(10), format="json")

    def admin_post(self) -> object:
        return self.admin.post(
            reverse("admin:bookings_booking_add"), self.admin_data(10)
        )

    def block(self) -> BlockedPeriod:
        return BlockedPeriod(
            space=self.room,
            reason="Repair",
            start_time=self.at(10),
            end_time=self.at(11),
        )

    def test_two_overlapping_requests(self) -> None:
        first, second, errors = self.race(
            self.api_post(self.first_api),
            self.api_post(self.second_api),
            "apps.bookings.services.queue_notice",
        )

        self.assertEqual(errors, [])
        self.assertEqual((first.status_code, second.status_code), (201, 400))
        self.assertEqual(self.codes(second), {"overlap"})
        self.assertEqual(Booking.objects.get().user, self.owner)

    def test_booking_then_schedule_mutation(self) -> None:
        first, _, errors = self.race(
            self.api_post(self.first_api),
            lambda: save_with_locks(self.block()),
            "apps.bookings.services.queue_notice",
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(len(errors), 1, errors)
        self.assertFalse(BlockedPeriod.objects.exists())
        self.assertEqual(self.active(), 1)

    def test_schedule_mutation_then_booking(self) -> None:
        # Hold the block inside its transaction, after the locks and the save.
        original = BlockedPeriod.save
        saved, release = Event(), Event()
        errors: list = []
        responses: list = []

        def slow_save(block: BlockedPeriod, *args: object, **kwargs: object) -> None:
            original(block, *args, **kwargs)
            saved.set()
            release.wait(10)

        with patch.object(BlockedPeriod, "save", slow_save):
            holder = self.in_thread(lambda: save_with_locks(self.block()), errors)
            self.assertTrue(saved.wait(10), errors)
            contender = self.in_thread(
                lambda: responses.append(self.api_post(self.first_api)()), errors
            )
            contender.join(0.5)
            blocked = contender.is_alive()
            release.set()
            holder.join(10)
            contender.join(10)

        self.assertTrue(blocked)
        self.assertEqual(errors, [])
        self.assertEqual(self.codes(responses[0]), {"blocked"})
        self.assertFalse(Booking.objects.exists())
        self.assertEqual(BlockedPeriod.objects.count(), 1)

    def test_api_then_admin(self) -> None:
        first, second, errors = self.race(
            self.api_post(self.first_api),
            self.admin_post,
            "apps.bookings.services.queue_notice",
        )

        self.assertEqual(errors, [])
        self.assertEqual(first.status_code, 201)
        self.assertEqual(self.form_codes(second), {"overlap"})
        self.assertEqual(self.active(), 1)

    def test_admin_then_api(self) -> None:
        first, second, errors = self.race(
            self.admin_post,
            self.api_post(self.second_api),
            "apps.bookings.admin.queue_notice",
        )

        self.assertEqual(errors, [])
        self.assertEqual(first.status_code, 302)
        self.assertEqual(self.codes(second), {"overlap"})
        self.assertEqual(self.active(), 1)
