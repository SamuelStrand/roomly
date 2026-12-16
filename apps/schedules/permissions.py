from typing import ClassVar

from django.contrib.auth.models import AnonymousUser
from django.db.models import Model, QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from apps.schedules.models import OpeningHours
from apps.spaces.models import Space
from apps.users.models import CustomUser

User = CustomUser | AnonymousUser


def staff_can(user: User, model: type[Model], action: str) -> bool:
    """Check whether an active staff user has the specified model permission."""
    return (
        user.is_authenticated
        and user.is_active
        and user.is_staff
        and user.has_perm(f"{model._meta.app_label}.{action}_{model._meta.model_name}")
    )


class SchedulePermission(BasePermission):
    """Restrict schedule access to staff users with the required model permissions."""

    message = _("You do not have permission to access this schedule.")
    actions: ClassVar[dict[str, str]] = {
        "GET": "view",
        "HEAD": "view",
        "OPTIONS": "view",
        "POST": "add",
        "PUT": "change",
        "PATCH": "change",
        "DELETE": "delete",
    }

    def has_permission(self, request: Request, view: ModelViewSet) -> bool:
        """Check model-level permissions based on the HTTP request method."""
        action = self.actions.get(request.method)
        return action is not None and staff_can(
            request.user, view.queryset.model, action
        )

    def has_object_permission(
        self, request: Request, view: ModelViewSet, obj: Model
    ) -> bool:
        """Check permissions for a specific schedule object."""
        action = self.actions.get(request.method)
        return action is not None and staff_can(request.user, type(obj), action)


def visible_timetable_rooms(user: User) -> QuerySet[Space]:
    """Return rooms visible to the user in the timetable."""
    rooms = Space.objects.all()

    if staff_can(user, OpeningHours, "view"):
        return rooms

    return rooms.filter(is_active=True)


class TimetablePermission(BasePermission):
    """Control access to timetable data based on user permissions."""

    message = _("You do not have permission to access this timetable.")

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Allow access only to authenticated and active users."""
        return request.user.is_authenticated and request.user.is_active

    def has_object_permission(
        self, request: Request, view: APIView, obj: Space
    ) -> bool:
        """Allow access to active rooms or rooms visible to authorized staff."""
        return obj.is_active or staff_can(request.user, OpeningHours, "view")


class TimetableEmailPermission(TimetablePermission):
    """Restrict timetable email access to authorized staff members."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Check whether the user can view opening hours."""
        return staff_can(request.user, OpeningHours, "view")
