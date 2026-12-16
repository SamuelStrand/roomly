from django.utils import timezone
from rest_framework.test import APITestCase

from apps.bookings.models import Booking
from apps.bookings.test_api import LIST_URL, BookingApiFixture, detail_url


class BookingFilterTest(BookingApiFixture, APITestCase):
    """FIN-BKG-01.2: validated status and space on the visible list."""

    def setUp(self) -> None:
        super().setUp()
        self.pending = self.stored(10)
        self.rejected = self.stored(12, Booking.Status.REJECTED)
        self.elsewhere = self.stored(14)
        Booking.objects.filter(pk=self.elsewhere.pk).update(space=self.other_room)

    def ids(self, query: str) -> list[int]:
        response = self.client.get(LIST_URL + query)
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual(body["count"], len(body["results"]))
        return [row["id"] for row in body["results"]]

    def test_unfiltered(self) -> None:
        self.assertEqual(
            self.ids(""), [self.elsewhere.pk, self.rejected.pk, self.pending.pk]
        )

    def test_status(self) -> None:
        self.assertEqual(self.ids("?status=rejected"), [self.rejected.pk])

    def test_space(self) -> None:
        self.assertEqual(self.ids(f"?space={self.other_room.pk}"), [self.elsewhere.pk])

    def test_status_and_space(self) -> None:
        self.assertEqual(
            self.ids(f"?status=pending&space={self.room.pk}"), [self.pending.pk]
        )

    def test_filter_applies_before_pagination(self) -> None:
        body = self.client.get(LIST_URL + "?status=pending&page_size=1").json()

        self.assertEqual(body["count"], 2)
        self.assertEqual([row["id"] for row in body["results"]], [self.elsewhere.pk])

    def test_invalid_values(self) -> None:
        for query in ("status=nope", "status=", "space=abc", "space=0", "space="):
            with self.subTest(query=query):
                response = self.client.get(f"{LIST_URL}?{query}")
                self.assertEqual(response.status_code, 400, response.content)

    def test_unknown_room_is_an_empty_list(self) -> None:
        self.assertEqual(self.ids("?space=999999"), [])

    def test_student_sees_only_own_bookings(self) -> None:
        self.client.force_login(self.other)

        self.assertEqual(self.ids(f"?space={self.other_room.pk}"), [])
        self.assertEqual(self.ids("?status=pending"), [])

    def test_archived_stays_hidden(self) -> None:
        Booking.objects.filter(pk=self.rejected.pk).update(deleted_at=timezone.now())

        self.assertEqual(self.ids("?status=rejected"), [])

    def test_filters_do_not_apply_to_detail(self) -> None:
        response = self.client.get(detail_url(self.pending) + "?status=rejected")

        self.assertEqual(response.status_code, 200)


class BookingSerializerSplitTest(BookingApiFixture, APITestCase):
    """FIN-BKG-01.1 and 01.3: write input, read output."""

    def privileged(self) -> dict[str, object]:
        return {
            "status": "approved",
            "user": self.other.pk,
            "reviewed_by": self.manager.pk,
            "reviewed_at": timezone.now().isoformat(),
        }

    def assert_untouched(self) -> None:
        booking = Booking.objects.get()
        self.assertEqual(booking.user, self.owner)
        self.assertEqual(booking.status, Booking.Status.PENDING)
        self.assertIsNone(booking.reviewed_by)
        self.assertIsNone(booking.reviewed_at)

    def test_privileged_post_grants_nothing(self) -> None:
        response = self.client.post(
            LIST_URL, self.payload(**self.privileged()), format="json"
        )

        self.assertEqual(response.status_code, 201, response.content)
        self.assert_untouched()

    def test_privileged_patch_grants_nothing(self) -> None:
        booking = self.stored()

        response = self.client.patch(
            detail_url(booking), self.privileged(), format="json"
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assert_untouched()

    def test_post_returns_what_detail_returns(self) -> None:
        created = self.client.post(LIST_URL, self.payload(), format="json")

        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()["status_display"], "Pending")
        detail = self.client.get(detail_url(Booking.objects.get())).json()
        self.assertEqual(created.json(), detail)

    def test_patch_returns_what_detail_returns(self) -> None:
        booking = self.stored()

        updated = self.client.patch(
            detail_url(booking), {"end_time": self.at(12).isoformat()}, format="json"
        )

        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertIn("status_display", updated.json())
        self.assertEqual(updated.json(), self.client.get(detail_url(booking)).json())

    def test_action_returns_the_read_serializer(self) -> None:
        booking = self.stored()
        self.client.force_login(self.manager)

        response = self.client.post(f"{detail_url(booking)}approve/")

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["status_display"], "Approved")

    def test_status_display_is_translated(self) -> None:
        booking = self.stored()
        seen = {}
        for language in ("en", "ru", "kk"):
            self.owner.preferred_language = language
            self.owner.save()
            row = self.client.get(
                detail_url(booking), headers={"accept-language": language}
            ).json()
            self.assertEqual(row["status"], "pending")
            seen[language] = row["status_display"]

        self.assertEqual(seen["en"], "Pending")
        self.assertEqual(len(set(seen.values())), 3, seen)
