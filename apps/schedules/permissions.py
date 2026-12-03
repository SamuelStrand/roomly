from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission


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
