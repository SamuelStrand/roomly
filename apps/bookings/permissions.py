from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.bookings.models import Booking
from apps.bookings.services import is_manager


MANAGER_ACTIONS = ("approve", "reject", "complete")


class BookingPermission(IsAuthenticated):
    """The queryset hides foreign rows; this guards writes to visible ones."""

    def has_object_permission(
        self, request: Request, view: APIView, obj: Booking
    ) -> bool:
        if view.action in MANAGER_ACTIONS:
            return is_manager(request.user)
        return (
            request.method in SAFE_METHODS
            or obj.user_id == request.user.pk
            or is_manager(request.user)
        )
