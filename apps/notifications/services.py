from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from apps.abstracts.dispatch import enqueue_on_commit
from apps.abstracts.translations import TRANSLATION_REQUIRED_MESSAGE
from apps.notifications.models import Notification
from apps.notifications.tasks import deliver_notification_email


@transaction.atomic
def record_notification(
    notification: Notification, *, request_email: bool = True
) -> Notification:
    """Persist an inbox entry and reuse an already recorded booking event."""
    booking = notification.booking

    if notification.recipient_id is None:
        notification.recipient_id = booking.user_id

    if (
        not (notification.message_ru or "").strip()
        or not (notification.message_kk or "").strip()
    ):
        raise ValidationError(
            {
                "message_translations": ValidationError(
                    TRANSLATION_REQUIRED_MESSAGE,
                    code="translation_required",
                )
            }
        )

    notification.full_clean(validate_unique=False)

    created = True
    email_enabled = request_email and settings.ROOMLY_EMAIL_ENABLED
    delivery_state = (
        Notification.DeliveryState.PENDING
        if email_enabled
        else Notification.DeliveryState.NOT_REQUESTED
    )

    if notification.event_key:
        result, created = Notification.objects.get_or_create(
            event_key=notification.event_key,
            defaults={
                "booking": booking,
                "recipient_id": notification.recipient_id,
                "message": notification.message,
                "message_ru": notification.message_ru,
                "message_kk": notification.message_kk,
                "delivery_state": delivery_state,
            },
        )

        if result.booking_id != booking.pk:
            raise ValidationError(
                {
                    "event_key": ValidationError(
                        _("This event key belongs to another booking."),
                        code="event_mismatch",
                    )
                }
            )

    else:
        notification.event_key = None
        notification.delivery_state = delivery_state
        notification.save()
        result = notification

    if created and email_enabled:
        enqueue_on_commit(
            deliver_notification_email,
            event_id=result.event_key or f"notification:{result.pk}",
            args=(result.pk,),
            using=result._state.db,
        )

    return result
