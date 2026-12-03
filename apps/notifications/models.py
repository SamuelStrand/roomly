from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db.models import (
    PROTECT, 
    BooleanField,
    CharField, 
    DateTimeField,
    ForeignKey, 
    PositiveSmallIntegerField,
    TextField, 
    TextChoices,
    

)

from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from apps.abstracts.models import AbstractBaseModel


class Notification(AbstractBaseModel):
    """Manually created notifications for bookings."""

    class DeliveryState(TextChoices):
        NOT_REQUESTED = "not_requested", _("Not requested")
        PENDING = "pending", pgettext_lazy("notification delivery", "Pending")
        SENDING = "sending", _("Sending")
        SENT = "sent", _("Sent")
        FAILED = "failed", _("Failed")

    EVENT_KEY_MAX_LENGTH = 120
    DELIVERY_STATE_MAX_LENGTH = 16

    recipient = ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=PROTECT,
        related_name="notifications",
        verbose_name=_("Recipient")
    )

    booking = ForeignKey(
        to="bookings.Booking",
        on_delete=PROTECT,
        related_name="notifications",
        verbose_name=_("Booking")
    )

    message = TextField(
        verbose_name=_("Message")
    )
    
    message_ru = TextField(
        verbose_name=_("Message in Russian"),
        blank=True
        )
    
    message_kk = TextField(
        verbose_name=_("Message in Kazakh"),
        blank=True
    )

    is_read = BooleanField(
        verbose_name=_("Is read"),
        default=False,
    )

    event_key = CharField(
        verbose_name=_("Event key"),
        max_length=EVENT_KEY_MAX_LENGTH,
        unique=True,
        null=True,
        blank=True
    )

    delivery_state = CharField(
        verbose_name=_("Delivery state"),
        max_length=DELIVERY_STATE_MAX_LENGTH,
        choices=DeliveryState.choices,
        default=DeliveryState.NOT_REQUESTED  
    )

    attempt_count = PositiveSmallIntegerField(
        verbose_name=_("Attempt count"),
        default=0
    )

    next_attempt_at = DateTimeField(
        verbose_name=_("Next attempt at"),
        blank=True,
        null=True,
    )

    claimed_until = DateTimeField(
        verbose_name=_("Claimed until"),
        blank=True,
        null=True,
    )

    sent_at = DateTimeField(
        verbose_name=_("Sent at"),
        blank=True,
        null=True,
    )

    class Meta:
        """Admin visible name and ordering."""
        verbose_name = _("Notification")
        verbose_name_plural = _("Notifications")
        ordering = ("-created_at",)

    def clean(self) -> None:
        """Require nonblank text and recipient related to booking."""
        
        super().clean()
        errors: dict[str, ValidationError] = {}

        if not (self.message or "").strip():
            errors["message"] = ValidationError(_("Message need to be filled."), code="blank")

        if (self.recipient_id is not None and self.booking_id is not None):
            try:
                booking_user_id = self.booking.user_id
            except ObjectDoesNotExist:
                booking_user_id = None

            if (
                booking_user_id is not None
                and self.recipient_id != booking_user_id
            ):
                errors["recipient"] = ValidationError(
                    _("Recipient should match booking creator"),
                    code="invalid_recipient"
            )
        
        if errors:
            raise ValidationError(errors)



    def __str__(self) -> str:
        """Readable value."""
        return f"Notification #{self.pk}"
