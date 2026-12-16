from rest_framework.generics import get_object_or_404
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.bookings.models import Booking
from apps.bookings.services import check_can_archive, is_manager

MANAGER_ACTIONS = ("approve", "reject", "complete")


class BookingPermission(IsAuthenticated):
    """The queryset hides foreign rows; this guards writes to visible ones."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        if not (super().has_permission(request, view) and request.user.is_active):
            return False
        if view.action in MANAGER_ACTIONS and not is_manager(request.user):
            # A hidden booking must stay 404; only a visible one answers 403.
            lookup = view.lookup_url_kwarg or view.lookup_field
            get_object_or_404(view.get_queryset(), pk=view.kwargs[lookup])
            return False
        return True

    def has_object_permission(
        self, request: Request, view: APIView, obj: Booking
    ) -> bool:
        if view.action in MANAGER_ACTIONS:
            return is_manager(request.user)
        if view.action == "destroy":
            check_can_archive(obj, request.user)
            return True
        return (
            request.method in SAFE_METHODS
            or obj.user_id == request.user.pk
            or is_manager(request.user)
        )
