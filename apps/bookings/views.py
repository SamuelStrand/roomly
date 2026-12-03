from django.db.models import QuerySet
from rest_framework.viewsets import ModelViewSet

from apps.bookings.models import Booking
from apps.bookings.permissions import BookingPermission
from apps.bookings.serializers import BookingSerializer
from apps.bookings.services import (
    archive_booking,
    can_view_all,
    create_booking,
    update_booking,
)


class BookingViewSet(ModelViewSet):
    """Own booking requests; staff with a booking permission see all."""

    serializer_class = BookingSerializer
    permission_classes = (BookingPermission,)
    http_method_names = ("get", "post", "patch", "delete", "head", "options")

    def get_queryset(self) -> QuerySet[Booking]:
        queryset = Booking.objects.filter(deleted_at__isnull=True).order_by(
            "-start_time", "-pk"
        )
        if can_view_all(self.request.user):
            return queryset
        return queryset.filter(user=self.request.user)

    def perform_create(self, serializer: BookingSerializer) -> None:
        serializer.instance = create_booking(
            self.request.user, serializer.validated_data
        )

    def perform_update(self, serializer: BookingSerializer) -> None:
        update_booking(serializer.instance, serializer.validated_data)

    def perform_destroy(self, instance: Booking) -> None:
        archive_booking(instance, self.request.user)
