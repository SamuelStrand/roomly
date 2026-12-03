from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from apps.notifications.models import Notification
from apps.abstracts.translations import TRANSLATION_REQUIRED_MESSAGE

@transaction.atomic
def record_notification(notification: Notification) -> Notification:
    """Persist pending notice and reuse an already recorded booking event."""

    booking= notification.booking

    if notification.recipient_id is None:
        notification.recipient_id = booking.user_id

    if not(notification.message_ru or "").strip() or not (
        notification.message_kk or ""
    ).strip():
        raise ValidationError({
            "message_translations": ValidationError(
                TRANSLATION_REQUIRED_MESSAGE, 
                code="translation_required"
            )
        })
    notification.full_clean(validate_unique=False)

    if notification.event_key:
        result, _created = Notification.objects.get_or_create(
            event_key=notification.event_key,
            defaults={
                "booking": booking,
                "recipient_id": notification.recipient_id,
                "message": notification.message,
                "message_ru": notification.message_ru,
                "message_kk": notification.message_kk,
                "delivery_state": Notification.DeliveryState.PENDING,
            },
        )

        if result.booking_id != booking.pk:
            raise ValidationError({
                "event_key": ValidationError(
                    _("This event key belongs to another bookign."), 
                    code="event_mismatch"
                )            
            })
        
        return result

    notification.event_key = None
    notification.delivery_state = Notification.DeliveryState.PENDING 
    notification.save()

    return notification