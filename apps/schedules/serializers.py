from datetime import date, datetime, timedelta
from typing import Any, ClassVar

from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.abstracts.translations import (
    TranslatedFieldsSerializerMixin,
    TranslatedTextField,
)
from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.spaces.locking import save_with_locks

MIN_TIMETABLE_DAYS = 1
MAX_TIMETABLE_DAYS = 14
DEFAULT_TIMETABLE_DAYS = 7

Schedule = OpeningHours | BlockedPeriod


class ScheduleSerializer(serializers.ModelSerializer):
    """Provide shared serialization logic for schedule-related models."""

    def create(self, validated_data: dict[str, Any]) -> Schedule:
        """Create a schedule instance and save it with the required locks."""
        instance = self.Meta.model(**validated_data)
        save_with_locks(instance)
        return instance

    def update(self, instance: Schedule, validated_data: dict[str, Any]) -> Schedule:
        """Update a schedule instance and save changes with the required locks."""
        for field, value in validated_data.items():
            setattr(instance, field, value)
        save_with_locks(instance)
        return instance


class OpeningHoursReadSerializer(serializers.ModelSerializer):
    """Show the hours and the day name."""

    weekday_label = serializers.CharField(
        source="get_weekday_display",
        read_only=True,
    )

    class Meta:
        model = OpeningHours
        fields = (
            "id",
            "space",
            "weekday",
            "weekday_label",
            "opens_at",
            "closes_at",
        )
        read_only_fields = fields


class OpeningHoursWriteSerializer(ScheduleSerializer):
    """Read the hours to save."""

    class Meta:
        model = OpeningHours
        fields = ("space", "weekday", "opens_at", "closes_at")
        validators = ()


class HoursFilter(serializers.Serializer):
    """Validate optional filters for retrieving opening hours."""

    space = serializers.IntegerField(min_value=1, required=False)
    weekday = serializers.ChoiceField(
        choices=OpeningHours.Weekday.choices,
        required=False,
    )


class AwareDateTimeField(serializers.DateTimeField):
    """Require an explicit time zone offset in datetime input."""

    default_error_messages: ClassVar[dict[str, str]] = {
        "offset_required": _("Include a time zone offset."),
    }

    def enforce_timezone(self, value: datetime) -> datetime:
        """Reject naive datetime values without timezone information."""
        if timezone.is_naive(value):
            self.fail("offset_required")
        return super().enforce_timezone(value)


class BlockedPeriodReadSerializer(serializers.ModelSerializer):
    """Show the reason in one language."""

    reason = TranslatedTextField()

    class Meta:
        model = BlockedPeriod
        fields = (
            "id",
            "space",
            "start_time",
            "end_time",
            "reason",
        )
        read_only_fields = fields


class BlockedPeriodWriteSerializer(
    TranslatedFieldsSerializerMixin,
    ScheduleSerializer,
):
    """Write a block with a reason and keep existing localized reads."""

    single_text_fields = ("reason",)

    start_time = AwareDateTimeField()
    end_time = AwareDateTimeField()

    class Meta:
        model = BlockedPeriod
        fields = (
            "id",
            "space",
            "start_time",
            "end_time",
            "reason",
        )
        translated_fields = ("reason",)


class BlockFilter(serializers.Serializer):
    """Validate optional filters for blocked-period lists."""

    space = serializers.IntegerField(min_value=1, required=False)
    date = serializers.DateField(required=False)


class TimetableWindow(serializers.Serializer):
    """Validate the date range requested for a room timetable."""

    start = serializers.DateField(default=timezone.localdate)
    days = serializers.IntegerField(
        min_value=MIN_TIMETABLE_DAYS,
        max_value=MAX_TIMETABLE_DAYS,
        default=DEFAULT_TIMETABLE_DAYS,
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Check the end date before adding days."""
        start = attrs["start"]
        days = attrs["days"]
        if start == date.min or start > date.max - timedelta(days=days):
            raise serializers.ValidationError(
                {"start": _("The date is outside the supported range.")}
            )
        return attrs


class TimetableQuery(TimetableWindow):
    """Read the GET query."""


class TimetableEmailInput(TimetableWindow):
    """Read the POST body."""
