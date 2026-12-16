import logging
from smtplib import SMTPResponseException, SMTPServerDisconnected

from celery import shared_task
from django.conf import settings
from django.contrib.sessions.backends.db import SessionStore
from django.core.cache import cache
from django.core.mail import get_connection
from django.template.loader import render_to_string
from django.utils import timezone, translation
from django.utils.dateparse import parse_datetime
from django.utils.formats import date_format
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisError
from redis.exceptions import TimeoutError as RedisTimeoutError

from apps.abstracts.email import send_roomly_email
from apps.users.language import get_preferred_language
from apps.users.models import CustomUser

logger = logging.getLogger(__name__)
EMAIL_CLAIM_TTL = 5 * 60
EMAIL_SENT_TTL = 24 * 60 * 60
EMAIL_TIMEOUT = 30


class RetryableEmailError(Exception):
    """Mark an account email failure that may succeed on retry."""


RETRYABLE_EMAIL_ERRORS = (
    RetryableEmailError,
    ConnectionError,
    TimeoutError,
    SMTPServerDisconnected,
    RedisConnectionError,
    RedisTimeoutError,
)


def deliver_account_email(
    user_id: int,
    event_id: str,
    subject: Promise,
    template_name: str,
    changed_at: str | None = None,
    *,
    path: str = "/#explore",
) -> None:
    """Render and send one account email for the given event."""
    if not settings.ROOMLY_EMAIL_ENABLED:
        return

    user = CustomUser.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        logger.info("event=account_email_skipped event_id=%s", event_id)
        return

    language = get_preferred_language(user)
    with translation.override(language):
        context = {"full_name": user.full_name}
        if changed_at is not None:
            moment = parse_datetime(changed_at)
            if moment is None or timezone.is_naive(moment):
                raise ValueError("The email event must use an aware timestamp.")
            context["changed_at"] = date_format(
                timezone.localtime(moment),
                "DATETIME_FORMAT",
            )
        body = render_to_string(template_name, context)

    key = f"users:account-email:{event_id}"
    if not cache.add(key, "sending", timeout=EMAIL_CLAIM_TTL):
        if cache.get(key) == "sent":
            logger.info("event=account_email_already_sent event_id=%s", event_id)
            return
        raise RetryableEmailError("This event is already being processed.")

    try:
        with translation.override(language):
            sent = send_roomly_email(
                str(subject),
                body,
                user.email,
                path=path,
                connection=get_connection(timeout=EMAIL_TIMEOUT),
            )
        if sent != 1:
            raise RetryableEmailError("The email backend returned no delivery.")
    except Exception as error:
        try:
            cache.delete(key)
        except RedisError:
            logger.warning("event=account_email_release_failed event_id=%s", event_id)
        if isinstance(error, SMTPResponseException) and 400 <= error.smtp_code < 500:
            raise RetryableEmailError("SMTP temporarily rejected the email.") from error
        raise

    cache.set(key, "sent", timeout=EMAIL_SENT_TTL)
    logger.info("event=account_email_sent event_id=%s", event_id)


@shared_task(
    autoretry_for=RETRYABLE_EMAIL_ERRORS,
    retry_kwargs={"max_retries": 3},
    retry_backoff=True,
    retry_backoff_max=30,
    retry_jitter=True,
)
def send_welcome_email(user_id: int, event_id: str) -> None:
    """Send sign-in instructions to an account provisioned through the API."""
    deliver_account_email(
        user_id,
        event_id,
        _("Welcome to Roomly"),
        "users/email/welcome.txt",
    )


@shared_task(
    autoretry_for=RETRYABLE_EMAIL_ERRORS,
    retry_kwargs={"max_retries": 3},
    retry_backoff=True,
    retry_backoff_max=30,
    retry_jitter=True,
)
def send_password_change_alert(user_id: int, event_id: str, changed_at: str) -> None:
    """Confirm a committed password change."""
    deliver_account_email(
        user_id,
        event_id,
        _("Roomly password changed"),
        "users/email/password_changed.txt",
        changed_at,
        path="/#account",
    )


@shared_task
def purge_expired_sessions() -> None:
    """Clear expired records from Django's database session store."""
    SessionStore.clear_expired()
    logger.info("event=expired_sessions_purged")
