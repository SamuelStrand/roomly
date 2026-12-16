from django.db.models import Model
from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request as DRFRequest
from rest_framework.views import APIView

from apps.spaces.models import Space
from apps.users.models import CustomUser

MODEL_ACTIONS = {
    "POST": "add",
    "PATCH": "change",
    "DELETE": "delete",
}


def has_model_permission(user: CustomUser, model: type[Model], action: str) -> bool:
    """Staff with the Django permission,or a superuser,may change the model"""
    if user.is_superuser:
        return True
    permission: str = f"{model._meta.app_label}.{action}_{model._meta.model_name}"
    return user.is_staff and user.has_perm(permission)


class CatalogPermission(BasePermission):
    """Catalog access.
    Any active account may read.Changes need is_staff and the matching
    add,change or delete permission of the model"""

    message = _("You do not have permission to change the catalog")

    def has_permission(self, request: DRFRequest, view: APIView) -> bool:
        """Check the account and for changes,the model permission"""
        user: CustomUser = request.user
        if not (user.is_authenticated and user.is_active):
            return False
        if request.method in SAFE_METHODS or request.method not in MODEL_ACTIONS:
            return True  # the view itself answers 405 to a method it does not support
        return has_model_permission(
            user=user, model=view.queryset.model, action=MODEL_ACTIONS[request.method]
        )

    def has_object_permission(
        self,
        request: DRFRequest,
        view: APIView,
        obj: Model,
    ) -> bool:
        """Check the same permission for the object that is changed"""
        if request.method in SAFE_METHODS:
            return True
        return has_model_permission(
            user=request.user,
            model=type(obj),
            action=MODEL_ACTIONS[request.method],
        )


def can_see_inactive_rooms(user: CustomUser) -> bool:
    """Staff with the view permission for rooms also see inactive rooms"""
    return user.is_authenticated and has_model_permission(
        user=user,
        model=Space,
        action="view",
    )


class ExportPermission(BasePermission):
    """Room exports: active staff with spaces.view_space, or a superuser."""

    message = _("You do not have permission to export rooms.")

    def has_permission(self, request: DRFRequest, view: APIView) -> bool:
        """The same rule as for seeing inactive rooms."""
        user: CustomUser = request.user
        return user.is_authenticated and user.is_active and can_see_inactive_rooms(user)
