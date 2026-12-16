from django.core import mail
from django.test import SimpleTestCase, override_settings
from django.utils.translation import override

from apps.abstracts.email import send_roomly_email


@override_settings(ROOMLY_PUBLIC_URL="https://roomly.example")
class RoomlyEmailTests(SimpleTestCase):
    def test_message_contains_safe_html_and_plain_text(self) -> None:
        text = "<img src=x onerror=alert(1)>"
        with override("ru"):
            count = send_roomly_email(
                "Заявка",
                text,
                "recipient@example.com",
                path="/#inbox",
                items=["Первое уведомление", "Второе уведомление"],
            )

        self.assertEqual(count, 1)
        message = mail.outbox[0]
        self.assertIn(text, message.body)
        self.assertIn("https://roomly.example/#inbox", message.body)
        html, mime_type = message.alternatives[0]
        self.assertEqual(mime_type, "text/html")
        self.assertIn('lang="ru"', html)
        self.assertIn("&lt;img", html)
        self.assertNotIn(text, html)
        self.assertIn("Второе уведомление", html)
        self.assertIn('href="https://roomly.example/#inbox"', html)
