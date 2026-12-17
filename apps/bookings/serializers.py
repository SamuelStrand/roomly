from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import (
    CharField,
    ChoiceField,
    DateTimeField,
    IntegerField,
    ModelSerializer,
    PrimaryKeyRelatedField,
    Serializer,
    ValidationError,
)

from apps.abstracts.translations import (
    TranslatedFieldsSerializerMixin,
    TranslatedTextField,
    TranslationsSerializer,
    get_language_codes,
)
from apps.bookings.models import Booking
from apps.spaces.models import Space


class BookingReadSerializer(ModelSerializer):
    """What lists, details, actions and successful writes return."""

    purpose = TranslatedTextField()
    rejection_reason = TranslatedTextField()
    status_display = CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Booking
        fields = (
            "id",
            "user",
            "space",
            "purpose",
            "start_time",
            "end_time",
            "status",
            "status_display",
            "rejection_reason",
            "reviewed_by",
            "reviewed_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class BookingWriteSerializer(TranslatedFieldsSerializerMixin, ModelSerializer):
    """POST and PATCH input. Applicant, status and review fields are not here."""

    single_text_fields = ("purpose",)

    class Meta:
        model = Booking
        translated_fields = ("purpose",)
        fields = ("space", "purpose", "start_time", "end_time")

    def to_representation(self, instance: Booking) -> dict[str, object]:
        return BookingReadSerializer(instance, context=self.context).data


class BookingFilter(Serializer):
    """Query parameters of the list."""

    status = ChoiceField(choices=Booking.Status.choices, required=False)
    space = IntegerField(min_value=1, required=False)


class RejectSerializer(Serializer):
    """Accept the moderator's reason or the existing translated payload."""

    rejection_reason = CharField(required=False)
    rejection_reason_translations = TranslationsSerializer(required=False)

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        reason = attrs.pop("rejection_reason", None)
        translations = attrs.get("rejection_reason_translations")
        if reason is not None and translations is not None:
            raise ValidationError(
                {"rejection_reason": _("Provide one text or its translations.")}
            )
        if reason is not None:
            attrs["rejection_reason_translations"] = dict.fromkeys(
                get_language_codes(), reason
            )
        elif translations is None:
            raise ValidationError(
                {
                    "rejection_reason": _(
                        "A rejection reason is required to reject a booking."
                    )
                },
                code="required",
            )
        return attrs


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
