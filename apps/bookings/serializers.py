from rest_framework.serializers import ModelSerializer

from apps.abstracts.translations import (
    TranslatedFieldsSerializerMixin,
    TranslatedTextField,
)
from apps.bookings.models import Booking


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
