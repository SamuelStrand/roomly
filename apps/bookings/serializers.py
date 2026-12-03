from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import (
    DateTimeField,
    ModelSerializer,
    PrimaryKeyRelatedField,
    Serializer,
    ValidationError,
)

from apps.abstracts.translations import (
    TranslatedFieldsSerializerMixin,
    TranslatedTextField,
    TranslationsSerializer,
)
from apps.bookings.models import Booking
from apps.spaces.models import Space


class BookingSerializer(TranslatedFieldsSerializerMixin, ModelSerializer):
    """The applicant, status and review fields are set by the server."""

    rejection_reason = TranslatedTextField()

    class Meta:
        model = Booking
        translated_fields = ("purpose",)
        fields = (
            "id",
            "user",
            "space",
            "purpose",
            "start_time",
            "end_time",
            "status",
            "rejection_reason",
            "reviewed_by",
            "reviewed_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "user",
            "status",
            "reviewed_by",
            "reviewed_at",
            "created_at",
            "updated_at",
        )


class RejectSerializer(Serializer):
    """The reason is stored in all three languages."""

    rejection_reason_translations = TranslationsSerializer()


class AvailabilitySerializer(Serializer):
    """Query parameters of the availability preview."""

    space = PrimaryKeyRelatedField(queryset=Space.objects.all())
    start = DateTimeField()
    end = DateTimeField()

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        if attrs["start"] >= attrs["end"]:
            raise ValidationError(
                _("End time must be after start time."), code="time_order"
            )
        return attrs
