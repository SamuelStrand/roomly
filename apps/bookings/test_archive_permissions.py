"""FIN-BKG-02: who may archive, cancel and moderate which booking."""

from django.contrib.auth.models import AnonymousUser
from django.urls import reverse
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIRequestFactory, APITestCase

from apps.bookings.models import Booking
from apps.bookings.permissions import BookingPermission
from apps.bookings.services import archive_booking
from apps.bookings.test_api import LIST_URL, detail_url
from apps.bookings.test_notices import NoticeFixture
from apps.users.models import CustomUser

S = Booking.Status


class ArchivePermissionTest(NoticeFixture, APITestCase):
    def setUp(self) -> None:
        super().setUp()
        self.moderator = self.account("change@example.com", "change_booking")
        self.cleaner = self.account(
            "cleaner@example.com", "view_booking", "delete_booking"
        )
        self.archivist = self.account(
            "archivist@example.com", "view_booking", "change_booking", "delete_booking"
        )
        self.blind = self.account("blind@example.com", "delete_booking")

    def status_of(
        self, actor: CustomUser, operation: str, owner: CustomUser | None = None
    ) -> int:
        """Run one operation on a fresh upcoming booking, then remove the row."""
        terminal = operation == "DELETE terminal"
        booking = self.stored(status=S.CANCELLED if terminal else S.PENDING, user=owner)
        self.client.force_login(actor)
        url = detail_url(booking)
        if operation == "GET":
            response = self.client.get(url)
        elif operation.startswith("DELETE"):
            response = self.client.delete(url)
        else:
            response = self.client.post(f"{url}{operation}/")
        Booking.objects.filter(pk=booking.pk)._raw_delete("default")
        return response.status_code

    def test_matrix(self) -> None:
        operations = ("GET", "approve", "cancel", "DELETE active", "DELETE terminal")
        matrix = (
            ("owner", self.owner, (200, 403, 200, 204, 204)),
            ("unrelated student", self.other, (404, 404, 404, 404, 404)),
            ("delete-only staff", self.blind, (404, 404, 404, 404, 404)),
            ("view-only", self.viewer, (200, 403, 403, 403, 403)),
            ("view+delete", self.cleaner, (200, 403, 403, 403, 204)),
            ("change-only", self.moderator, (200, 200, 200, 403, 403)),
            ("view+change+delete", self.archivist, (200, 200, 200, 204, 204)),
        )
        for label, actor, expected in matrix:
            with self.subTest(actor=label):
                actual = tuple(self.status_of(actor, op) for op in operations)
                self.assertEqual(actual, expected)

    def test_denied_delete_changes_nothing(self) -> None:
        for status in (S.APPROVED, S.REJECTED):
            with self.subTest(status=status):
                booking = self.stored(status=status, past=status == S.REJECTED)
                before = self.snapshot(booking)
                self.client.force_login(self.moderator)
                queued = self.queued(
                    lambda booking=booking: self.client.delete(detail_url(booking))
                )
                self.assertEqual(self.response.status_code, 403)
                self.assertEqual(queued, [])
                self.assertEqual(self.snapshot(booking), before)

    def test_service_enforces_the_rule(self) -> None:
        booking = self.stored()
        before = self.snapshot(booking)
        with self.assertRaises(PermissionDenied):
            archive_booking(booking, self.moderator)
        self.assertEqual(self.snapshot(booking), before)

    def test_active_archive_cancels_once_and_hides(self) -> None:
        booking = self.stored(status=S.APPROVED)
        self.client.force_login(self.archivist)

        def delete() -> object:
            return self.client.delete(detail_url(booking))

        self.assertEqual(
            self.queued(delete), [("decision", f"booking-cancelled:{booking.pk}")]
        )
        self.assertEqual(self.response.status_code, 204)
        self.assertEqual(self.client.get(LIST_URL).json()["results"], [])
        self.assertEqual(self.queued(delete), [])
        self.assertEqual(self.response.status_code, 404)

    def test_manager_owned_started_follows_customer_rules(self) -> None:
        booking = self.stored(status=S.APPROVED, user=self.archivist, past=True)
        before = self.snapshot(booking)
        self.client.force_login(self.archivist)
        url = detail_url(booking)

        for response in (self.client.post(f"{url}cancel/"), self.client.delete(url)):
            self.assertEqual(response.status_code, 403)
            self.assertEqual(self.codes(response), {"cancel_after_start"})
        self.assertEqual(self.snapshot(booking), before)

    def test_manager_owned_upcoming(self) -> None:
        me = self.moderator
        for operation, expected in (
            ("approve", 200),
            ("cancel", 200),
            ("DELETE active", 204),
            ("DELETE terminal", 204),
        ):
            with self.subTest(operation=operation):
                self.assertEqual(self.status_of(me, operation, owner=me), expected)

    def test_malformed_id_on_manager_action(self) -> None:
        response = self.client.post(f"{LIST_URL}abc/approve/")

        self.assertEqual(response.status_code, 404)

    def test_request_check(self) -> None:
        def allowed(user: object) -> bool:
            request = APIRequestFactory().get(LIST_URL)
            request.user = user
            view = type("View", (), {"action": "list"})()
            return BookingPermission().has_permission(request, view)

        self.assertTrue(allowed(self.owner))
        self.assertFalse(allowed(AnonymousUser()))
        self.owner.is_active = False
        self.assertFalse(allowed(self.owner))

    def test_admin_cancel_of_own_started_is_a_form_error(self) -> None:
        for owner, expected in ((self.user, 200), (self.owner, 302)):
            with self.subTest(owner=owner.email):
                booking = self.stored(status=S.APPROVED, user=owner, past=True)
                before = self.snapshot(booking)
                self.client.force_login(self.user)
                response = self.client.post(
                    reverse("admin:bookings_booking_change", args=[booking.pk]),
                    {"status": "cancelled"},
                )
                self.assertEqual(response.status_code, expected)
                if expected == 200:
                    errors = response.context["adminform"].form.errors.as_data()
                    self.assertEqual(
                        [e.code for e in errors["status"]], ["cancel_after_start"]
                    )
                    self.assertEqual(self.snapshot(booking), before)
                Booking.objects.filter(pk=booking.pk)._raw_delete("default")
