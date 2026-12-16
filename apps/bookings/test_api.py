from datetime import timedelta
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.bookings.models import Booking
from apps.bookings.tests import RoomFixture
from apps.schedules.models import BlockedPeriod
from apps.users.models import CustomUser

LIST_URL = "/api/v1/bookings/"
PURPOSE = {"en": "Study", "ru": "Учёба", "kk": "Оқу"}


def detail_url(booking: Booking) -> str:
    return f"{LIST_URL}{booking.pk}/"


class BookingApiFixture(RoomFixture):
    """An owner, another account, a view-only staff and a managing staff."""

    def setUp(self) -> None:
        super().setUp()
        # Rate counters live in Redis and user ids repeat between runs.
        quota = override_settings(RATE_KEY_PREFIX=f"test:{uuid4().hex}")
        quota.enable()
        self.addCleanup(quota.disable)
        self.owner = self.account("owner@example.com")
        self.other = self.account("other@example.com")
        self.viewer = self.account("viewer@example.com", "view_booking")
        self.manager = self.account(
            "manager@example.com", "view_booking", "change_booking"
        )
        self.client.force_login(self.owner)

    def account(self, email: str, *codenames: str) -> CustomUser:
        user = CustomUser.objects.create_user(
            email=email,
            full_name=email,
            password="password",
        )
        if codenames:
            user.is_staff = True
            user.save()
            user.user_permissions.set(
                Permission.objects.filter(
                    content_type__app_label="bookings",
                    codename__in=codenames,
                )
            )
        return user

    def payload(self, hour: int = 10, **extra: object) -> dict[str, object]:
        return {
            "space": self.room.pk,
            "purpose_translations": PURPOSE,
            "start_time": self.at(hour).isoformat(),
            "end_time": self.at(hour + 1).isoformat(),
            **extra,
        }

    def stored(
        self,
        hour: int = 10,
        status: str = Booking.Status.PENDING,
        user: CustomUser | None = None,
        past: bool = False,
    ) -> Booking:
        """Insert a row directly, so it can be in any state or already over."""
        shift = timedelta(days=14) if past else timedelta()
        return Booking.objects.create(
            user=user or self.owner,
            space=self.room,
            purpose="Study",
            start_time=self.at(hour) - shift,
            end_time=self.at(hour + 1) - shift,
            status=status,
            rejection_reason="No" if status == Booking.Status.REJECTED else "",
        )

    def codes(self, response: object) -> set[str]:
        found = set()
        for value in response.json()["errors"].values():
            items = value if isinstance(value, list) else [value]
            found.update(item["code"] for item in items if "code" in item)
        return found


class BookingCreateTest(BookingApiFixture, APITestCase):
    def test_create_assigns_user_and_pending(self) -> None:
        response = self.client.post(
            LIST_URL,
            self.payload(
                user=self.other.pk,
                status="approved",
                reviewed_by=self.other.pk,
                rejection_reason="nope",
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        booking = Booking.objects.get()
        self.assertEqual(booking.user, self.owner)
        self.assertEqual(booking.status, Booking.Status.PENDING)
        self.assertIsNone(booking.reviewed_by)
        self.assertEqual(booking.rejection_reason, "")
        self.assertEqual(
            (booking.purpose, booking.purpose_ru, booking.purpose_kk),
            ("Study", "Учёба", "Оқу"),
        )

    def test_legacy_payload_requires_all_languages(self) -> None:
        response = self.client.post(
            LIST_URL,
            self.payload(purpose_translations={"en": "Study"}),
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Booking.objects.count(), 0)

    def test_booking_accepts_and_edits_single_text(self) -> None:
        payload = self.payload(purpose="  Подготовка к экзамену  ")
        payload.pop("purpose_translations")
        created = self.client.post(LIST_URL, payload, format="json")
        self.assertEqual(created.status_code, 201, created.content)
        booking = Booking.objects.get()
        self.assertEqual(created.data["purpose"], "Подготовка к экзамену")
        updated = self.client.patch(
            detail_url(booking), {"purpose": "Жоба талқылауы"}, format="json"
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        booking.refresh_from_db()
        self.assertEqual(
            (booking.purpose, booking.purpose_ru, booking.purpose_kk),
            ("Жоба талқылауы",) * 3,
        )

    def test_invalid_rooms_dates_overlap(self) -> None:
        self.stored(hour=10)
        BlockedPeriod.objects.create(
            space=self.room,
            start_time=self.at(14),
            end_time=self.at(15),
            reason="Repair",
        )
        self.other_room.is_active = False
        self.other_room.save()
        past = timezone.now() - timedelta(days=1)
        cases = {
            "inactive_space": self.payload(12, space=self.other_room.pk),
            "time_order": self.payload(12, end_time=self.at(11).isoformat()),
            "start_in_past": self.payload(
                12,
                start_time=past.isoformat(),
                end_time=(past + timedelta(hours=1)).isoformat(),
            ),
            "closed_hours": self.payload(21),
            "blocked": self.payload(14),
            "overlap": self.payload(10),
        }

        for code, data in cases.items():
            with self.subTest(code=code):
                response = self.client.post(LIST_URL, data, format="json")
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn(code, self.codes(response))
                self.assertEqual(Booking.objects.count(), 1)


class BookingAccessTest(BookingApiFixture, APITestCase):
    def test_owner_reads_and_updates_pending(self) -> None:
        booking = self.stored()

        listed = self.client.get(LIST_URL).json()
        response = self.client.patch(
            detail_url(booking),
            {"purpose_translations": {"en": "Exam", "ru": "Экзамен", "kk": "Емтихан"}},
            format="json",
        )

        self.assertEqual([row["id"] for row in listed["results"]], [booking.pk])
        self.assertEqual(response.status_code, 200, response.content)
        booking.refresh_from_db()
        self.assertEqual(booking.purpose, "Exam")
        self.assertEqual(booking.purpose_kk, "Емтихан")

    def test_patch_does_not_overlap_itself(self) -> None:
        booking = self.stored(hour=10)

        response = self.client.patch(
            detail_url(booking),
            {"end_time": self.at(12).isoformat()},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.content)

    def test_details_locked_after_approval(self) -> None:
        booking = self.stored(status=Booking.Status.APPROVED)
        changes = (
            {"end_time": self.at(12).isoformat()},
            {"purpose_translations": {"en": "Study", "ru": "Другое", "kk": "Басқа"}},
        )

        for data in changes:
            with self.subTest(data=data):
                response = self.client.patch(detail_url(booking), data, format="json")
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn("details_locked", self.codes(response))
        booking.refresh_from_db()
        self.assertEqual(booking.purpose_ru, "")
        self.assertEqual(booking.end_time, self.at(11))

    def test_other_user_gets_404(self) -> None:
        booking = self.stored()
        self.client.force_login(self.other)

        self.assertEqual(self.client.get(LIST_URL).json()["results"], [])
        self.assertEqual(self.client.get(detail_url(booking)).status_code, 404)
        self.assertEqual(
            self.client.patch(detail_url(booking), {}, format="json").status_code,
            404,
        )
        self.assertEqual(self.client.delete(detail_url(booking)).status_code, 404)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.PENDING)
        self.assertIsNone(booking.deleted_at)

    def test_anonymous_is_rejected(self) -> None:
        self.client.logout()

        self.assertEqual(self.client.get(LIST_URL).status_code, 401)

    def test_staff_view_only_gets_403_on_write(self) -> None:
        booking = self.stored()
        self.client.force_login(self.viewer)

        self.assertEqual(self.client.get(detail_url(booking)).status_code, 200)
        self.assertEqual(
            self.client.patch(detail_url(booking), {}, format="json").status_code,
            403,
        )
        self.assertEqual(self.client.delete(detail_url(booking)).status_code, 403)
        booking.refresh_from_db()
        self.assertIsNone(booking.deleted_at)

    def test_staff_change_can_manage(self) -> None:
        booking = self.stored()
        self.client.force_login(self.manager)

        response = self.client.patch(
            detail_url(booking),
            {"end_time": self.at(12).isoformat()},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.content)
        booking.refresh_from_db()
        self.assertEqual(booking.user, self.owner)

    def test_put_is_not_allowed(self) -> None:
        booking = self.stored()

        response = self.client.put(detail_url(booking), self.payload(), format="json")

        self.assertEqual(response.status_code, 405)


class BookingArchiveTest(BookingApiFixture, APITestCase):
    def test_delete_cancels_and_archives(self) -> None:
        booking = self.stored(status=Booking.Status.APPROVED)

        response = self.client.delete(detail_url(booking))

        self.assertEqual(response.status_code, 204, response.content)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)
        self.assertIsNotNone(booking.deleted_at)
        self.assertEqual(self.client.delete(detail_url(booking)).status_code, 404)
        self.assertEqual(self.client.get(LIST_URL).json()["results"], [])
        again = self.client.post(LIST_URL, self.payload(10), format="json")
        self.assertEqual(again.status_code, 201, again.content)

    def test_owner_cannot_archive_started(self) -> None:
        booking = self.stored(status=Booking.Status.APPROVED, past=True)

        response = self.client.delete(detail_url(booking))

        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(self.codes(response), {"cancel_after_start"})
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.APPROVED)
        self.assertIsNone(booking.deleted_at)

    def test_manager_archives_started(self) -> None:
        booking = self.stored(status=Booking.Status.APPROVED, past=True)
        self.client.force_login(
            self.account(
                "archivist@example.com",
                "view_booking",
                "change_booking",
                "delete_booking",
            )
        )

        response = self.client.delete(detail_url(booking))

        self.assertEqual(response.status_code, 204, response.content)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)

    def test_finished_bookings_keep_their_status(self) -> None:
        for status in (Booking.Status.COMPLETED, Booking.Status.REJECTED):
            with self.subTest(status=status):
                booking = self.stored(status=status, past=True)

                response = self.client.delete(detail_url(booking))

                self.assertEqual(response.status_code, 204, response.content)
                booking.refresh_from_db()
                self.assertEqual(booking.status, status)
                self.assertIsNotNone(booking.deleted_at)


class BookingAdminTextTest(BookingApiFixture, APITestCase):
    def test_admin_can_add_a_booking_in_one_language(self) -> None:
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("admin:bookings_booking_add"),
            {
                "user": self.user.pk,
                "space": self.room.pk,
                "purpose": "Study",
                **self.split("start_time", 10),
                **self.split("end_time", 11),
            },
        )

        self.assertEqual(response.status_code, 302)
        booking = Booking.objects.get()
        self.assertEqual(
            (booking.purpose, booking.purpose_ru, booking.purpose_kk), ("Study",) * 3
        )
