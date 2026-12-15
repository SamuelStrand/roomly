from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from apps.bookings.models import Booking
from apps.notifications.models import Notification
from apps.notifications.services import record_notification

def seed_unread_notifications(booking: Booking, recipient_id: int) -> Notification:
    """Add one local notice without email."""

    if settings.ENV_ID != "local":
        raise ImproperlyConfigured("Notification fixtures require local setting.")

    return record_notification(
        Notification(
            booking=booking,
            recipient_id=recipient_id,
            event_key=f"seed-demo:notification:{booking.pk}",
            message="Check your demo booking in Roomly.",
            message_ru="Проверьте своё демонстрационное бронирование в Roomly.",
            message_kk="Roomly жүйесіндегі үлгі брондауыңызды тексеріңіз.",
        ),
        request_email = False,
    )