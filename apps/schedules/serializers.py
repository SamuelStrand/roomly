from rest_framework import serializers

from apps.schedules.models import OpeningHours
from apps.spaces.locking import save_with_locks


class ScheduleSerializer(serializers.ModelSerializer):
    """Provide shared serialization logic for schedule-related models."""

    def create(self, validated_data):
        """Create a schedule instance and save it with the required locks."""
        instance = self.Meta.model(**validated_data)
        save_with_locks(instance)
        return instance

    def update(self, instance, validated_data):
        """Update a schedule instance and save changes with the required locks."""
        for field, value in validated_data.items():
            setattr(instance, field, value)
        save_with_locks(instance)
        return instance


class OpeningHoursSerializer(ScheduleSerializer):
    """Serialize opening hours, including the human-readable weekday label."""

    weekday_label = serializers.CharField(source="get_weekday_display", read_only=True)

    class Meta:
        model = OpeningHours
        fields = ("id", "space", "weekday", "weekday_label", "opens_at", "closes_at")
        validators = []


class HoursFilter(serializers.Serializer):
    """Validate optional filters for retrieving opening hours."""

    space = serializers.IntegerField(min_value=1, required=False)
    weekday = serializers.ChoiceField(choices=OpeningHours.Weekday.choices, required=False)