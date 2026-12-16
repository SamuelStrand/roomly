from django.db.models import QuerySet
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.api.rate_limit import rate_limit
from apps.bookings.models import Booking
from apps.bookings.permissions import BookingPermission
from apps.bookings.serializers import (
    AvailabilitySerializer,
    BookingSerializer,
    RejectSerializer,
)
from apps.bookings.services import (
    archive_booking,
    blocking_codes,
    can_view_all,
    change_status,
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

    @rate_limit(scope="user_or_ip", limit=10, per="minute", bucket="booking-create")
    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer: BookingSerializer) -> None:
        serializer.instance = create_booking(
            self.request.user, serializer.validated_data
        )

    def perform_update(self, serializer: BookingSerializer) -> None:
        update_booking(
            serializer.instance, serializer.validated_data, self.request.user
        )

    def perform_destroy(self, instance: Booking) -> None:
        archive_booking(instance, self.request.user)

    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str) -> Response:
        return self._change(self.get_object(), Booking.Status.APPROVED)

    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: str) -> Response:
        booking = self.get_object()
        serializer = RejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._change(
            booking,
            Booking.Status.REJECTED,
            serializer.validated_data["rejection_reason_translations"],
        )

    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: str) -> Response:
        return self._change(self.get_object(), Booking.Status.CANCELLED)

    @action(detail=True, methods=["post"])
    def complete(self, request: Request, pk: str) -> Response:
        return self._change(self.get_object(), Booking.Status.COMPLETED)

    @action(detail=False)
    def availability(self, request: Request) -> Response:
        """A preview only: creating re-checks everything under the room lock."""
        serializer = AvailabilitySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        codes = blocking_codes(request.user, **serializer.validated_data)
        return Response({"available": not codes, "reasons": codes})

    def _change(
        self,
        booking: Booking,
        new_status: str,
        reason: dict[str, str] | None = None,
    ) -> Response:
        change_status(booking, new_status, self.request.user, reason)
        return Response(self.get_serializer(booking).data)
