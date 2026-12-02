from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework.viewsets import ModelViewSet

from apps.api.exceptions import Conflict
from apps.bookings.models import Booking
from apps.schedules.models import OpeningHours
from apps.schedules.permissions import SchedulePermission
from apps.schedules.serializers import HoursFilter, OpeningHoursSerializer
from apps.spaces.locking import lock_for_write


class OpeningHoursViewSet(ModelViewSet):
    """Provide CRUD operations and filtering for space opening hours."""

    queryset = OpeningHours.objects.order_by("space_id", "weekday", "pk")
    serializer_class = OpeningHoursSerializer
    permission_classes = (SchedulePermission,)

    def filter_queryset(self, queryset):
        """Apply validated space and weekday filters to the list action."""
        if self.action != "list":
            return queryset
        filters = HoursFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        return queryset.filter(**filters.validated_data)

    @transaction.atomic
    def perform_destroy(self, instance):
        """Prevent deletion of opening hours used by active bookings."""
        lock_for_write(instance)
        starts = Booking.objects.filter(
            space_id=instance.space_id,
            status__in=Booking.ACTIVE_STATUSES,
            end_time__gt=timezone.now(),
        ).values_list("start_time", flat=True)
        for start in starts:
            if timezone.localtime(start).weekday() == instance.weekday:
                raise Conflict(
                    _("These opening hours are used by an active booking."),
                    code="opening_hours_in_use",
                )
        self.queryset.filter(pk=instance.pk).delete()