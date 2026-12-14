from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.viewsets import GenericViewSet

from apps.users.models import CustomUser


def can_lookup_users(user: CustomUser) -> bool:
    """Check whether staff can use the limited user directory."""
    return user.is_staff and user.has_perm("users.view_customuser")


class UserPermission(BasePermission):
    """Restrict account operations and access to individual profiles."""

    message = _("You do not have access to this account.")

    def has_permission(self, request: Request, view: GenericViewSet) -> bool:
        """Require an active session and reserve create and delete for admins."""
        user = request.user
        if not user.is_authenticated or not user.is_active:
            return False
        if view.action in {"create", "destroy"}:
            return user.is_superuser
        return True

    def has_object_permission(
        self,
        request: Request,
        view: GenericViewSet,
        obj: CustomUser,
    ) -> bool:
        """Allow profile ownership, admin access and limited staff lookup."""
        user = request.user
        if view.action in {"me", "capabilities", "change_language", "change_password"}:
            return user.pk == obj.pk
        if view.action == "destroy":
            return user.is_superuser
        if user.is_superuser or user.pk == obj.pk:
            return True
        return view.action == "retrieve" and can_lookup_users(user)
