from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission
from rest_framework.request import Request as DRFRequest
from rest_framework.viewsets import ModelViewSet

from apps.notifications.models import Notification


class NotificationPermission(BasePermission):
    """Give recipients their inbox and staff with add permission the create action."""

    message = _("You do not have permission to manage this notification.")

    def has_permission(self, request: DRFRequest, view: ModelViewSet) -> bool:
        if not request.user.is_authenticated or not request.user.is_active:
            return False

        if view.action == "create":
            return request.user.is_staff and request.user.has_perm(
                "notifications.add_notification"
            )

        return True

    def has_object_permission(
        self, request: DRFRequest, view: ModelViewSet, obj: Notification
    ) -> bool:
        return (
            request.user.is_authenticated
            and request.user.is_active
            and obj.recipient_id == request.user.pk
            and obj.deleted_at is None
        )
