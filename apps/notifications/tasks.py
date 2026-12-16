import logging
from collections.abc import Sequence
from contextlib import suppress
from datetime import datetime, timedelta
from smtplib import (
    SMTPDataError,
    SMTPException,
    SMTPRecipientsRefused,
    SMTPResponseException,
    SMTPSenderRefused,
    SMTPServerDisconnected,
)
from uuid import uuid4

from celery import Task, shared_task
from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from kombu.exceptions import OperationalError

from apps.abstracts.email import send_roomly_email
from apps.abstracts.translations import get_translated_value
from apps.api.rate_limit import get_client
from apps.notifications.models import Notification
from apps.users.language import get_preferred_language
from apps.users.models import CustomUser

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
EMAIL_TIMEOUT_SECONDS = 30
CLAIM_DURATION = timedelta(minutes=5)
RETRY_DELAY = timedelta(minutes=5)

RETRY_GRACE = timedelta(minutes=1)
RETRY_BATCH_SIZE = 100

DIGEST_SIZE = 20

DIGEST_CLAIM_TTL = 24 * 60 * 60

FINISH_DIGEST_CLAIM = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then
    return 0
end
if ARGV[2] == '0' then
    return redis.call('DEL', KEYS[1])
end
redis.call('SET', KEYS[1], 'sent', 'EX', ARGV[2])
return 1
"""


def due_deliveries(now: datetime) -> QuerySet[Notification]:
    """Select due work, including expired claims that need terminal cleanup."""
    state = Notification.DeliveryState
    due = Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now)
    pending = Q(delivery_state=state.PENDING) & due
    failed = Q(delivery_state=state.FAILED, next_attempt_at__lte=now)
    expired = Q(delivery_state=state.SENDING, claimed_until__lte=now)
    return Notification.objects.filter(deleted_at__isnull=True).filter(
        ((pending | failed) & Q(attempt_count__lt=MAX_ATTEMPTS)) | expired
    )


def send_notice_email(
    address: str,
    subject: str,
    body: str,
    *,
    connection: BaseEmailBackend | None = None,
    items: Sequence[str] = (),
) -> None:
    """Send one message."""

    sent = send_roomly_email(
        subject,
        body,
        address,
        path="/#inbox",
        items=items,
        connection=connection or get_connection(timeout=EMAIL_TIMEOUT_SECONDS),
    )

    if sent != 1:
        raise OSError("Email backend did not accept the message.")


def is_transient_email_error(
    exc: Exception,
    *,
    before_send: bool,
) -> bool:
    """Retry temporary SMTP replies and network failures."""
    if isinstance(exc, SMTPServerDisconnected):
        return before_send

    if isinstance(exc, SMTPResponseException):
        return 400 <= exc.smtp_code < 500

    if isinstance(exc, SMTPRecipientsRefused):
        return any(400 <= code < 500 for code, _reply in exc.recipients.values())

    return isinstance(exc, OSError) and not isinstance(exc, SMTPException)


@shared_task
def deliver_notification_email(notification_id: int) -> str:
    """Send a notification email and save the result."""
    if not settings.ROOMLY_EMAIL_ENABLED:
        return "disabled"

    state = Notification.DeliveryState

    with transaction.atomic():
        now = timezone.now()
        notice = (
            due_deliveries(now).select_for_update().filter(pk=notification_id).first()
        )

        if notice is None:
            return "skipped"

        if not notice.recipient.is_active or notice.attempt_count >= MAX_ATTEMPTS:
            notice.delivery_state = state.FAILED
            notice.next_attempt_at = None
            notice.claimed_until = None
            notice.save(
                update_fields=(
                    "delivery_state",
                    "next_attempt_at",
                    "claimed_until",
                    "updated_at",
                )
            )
            return "failed"

        notice.attempt_count += 1
        notice.delivery_state = state.SENDING
        notice.claimed_until = now + CLAIM_DURATION
        notice.next_attempt_at = None
        notice.save(
            update_fields=(
                "attempt_count",
                "delivery_state",
                "claimed_until",
                "next_attempt_at",
                "updated_at",
            )
        )

    claim = Notification.objects.filter(
        pk=notice.pk,
        delivery_state=state.SENDING,
        attempt_count=notice.attempt_count,
    )

    now = timezone.now()

    if not claim.filter(
        deleted_at__isnull=True, recipient__is_active=True, claimed_until__gt=now
    ).exists():
        claim.filter(claimed_until__gt=now).update(
            delivery_state=state.FAILED,
            claimed_until=None,
            updated_at=now,
        )
        return "skipped"

    connection: BaseEmailBackend | None = None
    before_send = True

    try:
        connection = get_connection(timeout=EMAIL_TIMEOUT_SECONDS)
        connection.open()
        before_send = False

        with translation.override(get_preferred_language(notice.recipient)):
            subject = {
                "booking-submitted": _("Booking request received"),
                "booking-approved": _("Booking confirmed"),
                "booking-rejected": _("Booking declined"),
                "booking-cancelled": _("Booking cancelled"),
            }.get((notice.event_key or "").partition(":")[0], _("Roomly booking notice"))
            send_notice_email(
                notice.recipient.email,
                subject,
                get_translated_value(notice, "message"),
                connection=connection,
            )

    except (SMTPException, OSError) as exc:
        now = timezone.now()
        next_attempt_at = None

        if notice.attempt_count < MAX_ATTEMPTS and is_transient_email_error(
            exc, before_send=before_send
        ):
            next_attempt_at = now + RETRY_DELAY

        claim.update(
            delivery_state=state.FAILED,
            claimed_until=None,
            next_attempt_at=next_attempt_at,
            updated_at=now,
        )

        logger.warning(
            (
                "event=notification_email_failed notification_id=%s "
                "attempt=%s error_type=%s"
            ),
            notice.pk,
            notice.attempt_count,
            type(exc).__name__,
        )

        return "retryable" if next_attempt_at else "failed"

    finally:
        if connection is not None:
            with suppress(OSError):
                connection.close()

    now = timezone.now()

    if claim.update(
        delivery_state=state.SENT,
        sent_at=now,
        claimed_until=None,
        updated_at=now,
    ):
        return "sent"

    return "claim_expired"


@shared_task
def retry_pending_deliveries() -> dict[str, int]:
    """Queue a small batch of due notices through normal delivery task."""
    if not settings.ROOMLY_EMAIL_ENABLED:
        return {"selected": 0, "queued": 0, "skipped": 0}

    now = timezone.now()

    ids = list(
        due_deliveries(now)
        .filter(created_at__lte=now - RETRY_GRACE)
        .order_by("created_at", "pk")
        .values_list("pk", flat=True)[:RETRY_BATCH_SIZE]
    )

    queued = 0

    for notification_id in ids:
        try:
            deliver_notification_email.delay(notification_id)
        except OperationalError as exc:
            logger.warning(
                (
                    "event=notification_retry_publish_failed "
                    "notification_id=%s error_type=%s"
                ),
                notification_id,
                type(exc).__name__,
            )
            break
        queued += 1

    result = {
        "selected": len(ids),
        "queued": queued,
        "skipped": len(ids) - queued,
    }

    logger.info("event=notification_retry_sweep counts=%s", result)

    return result


@shared_task(bind=True)
def send_unread_digest(self: Task, user_id: int) -> str:
    """Send current unread notifications to user."""
    if not settings.ROOMLY_EMAIL_ENABLED:
        return "disabled"

    request_id = self.request.id
    if not request_id:
        return "missing_request_id"

    recipient = CustomUser.objects.filter(
        pk=user_id,
        is_active=True,
    ).first()

    if recipient is None:
        logger.info(
            "event=digest_inactive request_id=%s",
            request_id,
        )
        return "inactive"

    notices = list(
        Notification.objects.filter(
            recipient=recipient,
            deleted_at__isnull=True,
            is_read=False,
        ).order_by("-created_at", "-pk")[:DIGEST_SIZE]
    )

    if not notices:
        logger.info(
            "event=digest_empty request_id=%s",
            request_id,
        )
        return "empty"

    with translation.override(get_preferred_language(recipient)):
        subject = _("Roomly unread notifications")
        items = [get_translated_value(notice, "message") for notice in notices]

        connection = get_connection(timeout=EMAIL_TIMEOUT_SECONDS)

        client = get_client(settings.REDIS_CACHE_URL)
        key = f"{settings.REDIS_KEY_PREFIX}:digest:{user_id}:{request_id}"
        owner = f"running:{uuid4().hex}"

        previous = client.set(
            key,
            owner,
            nx=True,
            get=True,
            ex=DIGEST_CLAIM_TTL,
        )

        if previous is not None:
            return "duplicate" if previous == b"sent" else "running"

        try:
            try:
                connection.open()
            except Exception:
                client.eval(FINISH_DIGEST_CLAIM, 1, key, owner, 0)
                raise

            try:
                send_notice_email(
                    recipient.email,
                    subject,
                    _("Your latest unread booking notifications:"),
                    connection=connection,
                    items=items,
                )
            except (SMTPRecipientsRefused, SMTPSenderRefused, SMTPDataError) as exc:
                # An SMTP refusal confirms the message was not accepted.
                if is_transient_email_error(exc, before_send=False):
                    client.eval(FINISH_DIGEST_CLAIM, 1, key, owner, 0)
                raise

            if not client.eval(
                FINISH_DIGEST_CLAIM,
                1,
                key,
                owner,
                DIGEST_CLAIM_TTL,
            ):
                logger.warning(
                    "event=digest_claim_lost request_id=%s",
                    request_id,
                )
                return "claim_lost"
        finally:
            with suppress(OSError):
                connection.close()

        logger.info(
            "event=digest_claim_sent request_id=%s count=%s",
            request_id,
            len(notices),
        )

        return "sent"
