from rest_framework.test import APITestCase

from apps.bookings.test_api import BookingApiFixture
from apps.notifications.models import Notification

URL = "/api/v1/notifications/"
TEXT = {"en": "Approved", "ru": "Одобрено", "kk": "Мақұлданды"}


class NotificationTests(BookingApiFixture, APITestCase):
    def setUp(self) -> None:
        super().setUp()
        self.booking = self.stored()
        self.notice = Notification.objects.create(
            booking=self.booking,
            recipient=self.owner,
            message=TEXT["en"],
            message_kk=TEXT["kk"],
        )
        self.detail = f"{URL}{self.notice.pk}/"

    def test_create_requires_permission_and_accepts_legacy_translations(self) -> None:
        data = {"booking": self.booking.pk, "recipient": self.owner.pk}
        self.assertEqual(self.client.post(URL, data, format="json").status_code, 403)
        self.user.preferred_language = "ru"
        self.user.save()
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(URL, data, format="json").status_code, 400)
        data["message_translations"] = TEXT
        response = self.client.post(URL, data, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["message"], TEXT["ru"])
        created = Notification.objects.get(pk=response.data["id"])
        self.assertEqual(created.message_kk, TEXT["kk"])

    def test_single_text_notice_defaults_to_booking_applicant(self) -> None:
        self.client.force_login(self.user)
        response = self.client.post(
            URL,
            {"booking": self.booking.pk, "message": "Bring a student ID"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        created = Notification.objects.get(pk=response.data["id"])
        self.assertEqual(created.recipient_id, self.owner.pk)
        self.assertEqual(created.message_ru, "Bring a student ID")

    def test_patch_only_read_state(self) -> None:
        self.owner.preferred_language = "kk"
        self.owner.save()
        response = self.client.patch(self.detail, {"is_read": True}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["message"], TEXT["kk"])
        for field in ("recipient", "booking", "message", "message_translations", "id"):
            response = self.client.patch(
                self.detail, {"is_read": False, field: 1}, format="json"
            )
            self.assertEqual(response.status_code, 400)
        self.notice.refresh_from_db()
        self.assertTrue(self.notice.is_read)
        response = self.client.patch(self.detail, {"is_read": False}, format="json")
        self.assertFalse(response.data["is_read"])

    def test_recipient_and_deleted_items(self) -> None:
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(URL).data["count"], 0)
        self.assertEqual(
            self.client.patch(self.detail, {"is_read": True}).status_code, 404
        )
        self.client.force_login(self.owner)
        self.assertEqual(self.client.delete(self.detail).status_code, 204)
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.assertEqual(self.client.get(URL).data["count"], 0)

    def test_filter_before_pagination(self) -> None:
        for _ in range(2):
            Notification.objects.create(
                booking=self.booking, recipient=self.owner, message="Read", is_read=True
            )
        page = self.client.get(URL, {"is_read": "true", "page_size": 1}).data
        self.assertEqual(page["count"], 2)
        self.assertTrue(page["next"])
        self.assertTrue(page["results"][0]["is_read"])
        unread = self.client.get(URL, {"is_read": "false"}).data
        self.assertEqual(unread["count"], 1)
        self.assertEqual(unread["results"][0]["id"], self.notice.pk)
        for value in ("", "1", "invalid"):
            self.assertEqual(self.client.get(URL, {"is_read": value}).status_code, 400)
