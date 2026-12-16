from collections.abc import Sequence

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.mail.backends.base import BaseEmailBackend
from django.template.loader import render_to_string
from django.utils.translation import gettext as _

from apps.abstracts.translations import get_language_code


def send_roomly_email(
    subject: str,
    body: str,
    address: str,
    *,
    path: str = "/",
    items: Sequence[str] = (),
    connection: BaseEmailBackend | None = None,
) -> int:
    """Send both versions of a Roomly email over the configured backend."""
    action_url = settings.ROOMLY_PUBLIC_URL.rstrip("/") + path
    paragraphs = body.strip().split("\n\n") if body.strip() else []
    action_label = _("Open Roomly")
    plain = "\n\n".join([*paragraphs, *items, f"{action_label}\n{action_url}"])
    html = render_to_string(
        "abstracts/email.html",
        {
            "language": get_language_code(),
            "subject": subject,
            "paragraphs": paragraphs,
            "items": items,
            "action_url": action_url,
            "action_label": action_label,
        },
    )
    message = EmailMultiAlternatives(
        subject, plain, to=[address], connection=connection
    )
    message.attach_alternative(html, "text/html")
    return message.send()
