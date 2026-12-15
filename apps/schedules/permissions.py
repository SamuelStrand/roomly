from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission

from apps.schedules.models import OpeningHours
from apps.spaces.models import Space


def staff_can(user, model, action):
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
    actions = {
        "GET": "view",
        "HEAD": "view",
        "OPTIONS": "view",
        "POST": "add",
        "PUT": "change",
        "PATCH": "change",
        "DELETE": "delete",
    }

    def has_permission(self, request, view):
        """Check model-level permissions based on the HTTP request method."""
        
        action = self.actions.get(request.method)
        return action is not None and staff_can(request.user, view.queryset.model, action)

    def has_object_permission(self, request, view, obj):
        """Check permissions for a specific schedule object."""
        
        action = self.actions.get(request.method)
        return action is not None and staff_can(request.user, type(obj), action)


def visible_timetable_rooms(user):
    """Return rooms visible to the user in the timetable."""

    rooms = Space.objects.all()

    if staff_can(user, OpeningHours, "view"):
        return rooms

    return rooms.filter(is_active=True)


class TimetablePermission(BasePermission):
    """Control access to timetable data based on user permissions."""

    message = _("You do not have permission to access this timetable.")

    def has_permission(self, request, view):
        """Allow access only to authenticated and active users."""
        return request.user.is_authenticated and request.user.is_active

    def has_object_permission(self, request, view, obj):
        """Allow access to active rooms or rooms visible to authorized staff."""
        return obj.is_active or staff_can(request.user, OpeningHours, "view")


class TimetableEmailPermission(TimetablePermission):
    """Restrict timetable email access to authorized staff members."""

    def has_permission(self, request, view):
        """Check whether the user can view opening hours."""
        return staff_can(request.user, OpeningHours, "view")