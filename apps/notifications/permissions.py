from django.utils.translation import gettext_lazy as _
from rest_framework.request import Request as DRFRequest

from apps.notifications.models import Notification

class NotificationPermission():
    """Give recipients their inbox and staff with add permission the create action."""

    message = _("You do not have permission to manage this notification.")

    def has_permission(self, request: DRFRequest, view) -> bool:
        if not request.user.authenticated and request.user.is_active:
            return False
        if view.action == "create":
            return request.user.is_staff and request.user.has_perm(
                "notification.add_notifications"
            ) 

        return True

    def has_object_permission(self, request, view, obj: Notification) -> bool:
        return obj.recipient_id == request.user.pk and obj.deleted_at is None