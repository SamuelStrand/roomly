from collections.abc import Mapping
from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import (
    ModelSerializer,
    PrimaryKeyRelatedField,
    ValidationError,
)

from apps.abstracts.translations import (
    TranslatedFieldsSerializerMixin,
    TranslatedTextField,
)
from apps.bookings.models import Booking
from apps.notifications.models import Notification
from apps.notifications.services import record_notification
from apps.users.models import CustomUser


class NotificationReadSerializer(ModelSerializer):
    """Show a localized inbox item."""

    message = TranslatedTextField()

    class Meta:
        model = Notification
        fields = (
            "id",
            "booking",
            "recipient",
            "message",
            "is_read",
            "created_at",
        )
        read_only_fields = fields


class NotificationCreateSerializer(TranslatedFieldsSerializerMixin, ModelSerializer):
    """Send a notice to the applicant unless a recipient is selected explicitly."""

    booking = PrimaryKeyRelatedField(
        queryset=Booking.objects.filter(deleted_at__isnull=True)
    )
    recipient = PrimaryKeyRelatedField(
        queryset=CustomUser.objects.all(), required=False
    )
    single_text_fields = ("message",)

    class Meta:
        model = Notification
        fields = ("booking", "recipient", "message")
        translated_fields = ("message",)

    def create(self, validated_data: dict[str, Any]) -> Notification:
        return record_notification(Notification(**validated_data))


class NotificationReadStateSerializer(ModelSerializer):
    """Change only the read state."""

    class Meta:
        model = Notification
        fields = ("is_read",)

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        """Reject attempts to edit immutable details."""
        if isinstance(data, Mapping):
            errors = {
                field: [_("Only the read state can be changed.")]
                for field in data
                if field != "is_read"
            }
            if errors:
                raise ValidationError(errors, code="immutable")

        return super().to_internal_value(data)

    def update(
        self,
        instance: Notification,
        validated_data: dict[str, Any],
    ) -> Notification:
        """Persist just read and its update timestamp."""

        if "is_read" in validated_data:
            instance.is_read = validated_data["is_read"]
            instance.save(update_fields=("is_read", "updated_at"))

        return instance
