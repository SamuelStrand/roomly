from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import ModelSerializer, ValidationError

from apps.notifications.models import Notification
from apps.abstracts.translations import TranslatedFieldsSerializerMixin

class NotificationSerializer(TranslatedFieldsSerializerMixin, ModelSerializer):
    """Render localized inbox item and accept translated text on creation."""

    class Meta:
        model = Notification
        fields = ("id", "booking", "recipient", "message", "is_read", "created_at")
        translated_fields = ("message", )
        read_only_fields = ("id", "created_at")

    def get_fields(self):
        """make a read statet writable only when editing existing notice."""
        fields = super().get_fields()
        fields["is_read"].read_only = self.instance is None
        return fields

    def to_internal_value(self, data):
        """Reject attempts to edite immutable details."""
        if self.instance is not None and hasattr(data, "keys"):
            errors = {
                field: [_("Only the read state can be changed.")]
                for field in set(data) - {"is_read"}
            }
            if errors:
                raise ValidationError(errors, code="immutable")

        return super().to_internal_value(data)

    def create(self, validated_data):
        """Run the existing booking and message checks before saving."""
        notification = Notification(**validated_data)
        notification.clean()
        notification.save()

        return notification

    def update(self, instance, validated_data):
        """Persist just read and its update timestamp."""

        if "is_read" in validated_data:
            instance.is_read = validated_data["is_read"]
            instance.save(update_fields=("is_read", "updated_at"))

        return instance