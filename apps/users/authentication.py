from django.utils.translation import gettext_lazy as _
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied
from rest_framework.request import Request

from apps.users.models import CustomUser


class AccountSessionAuthentication(SessionAuthentication):
    """Return a stable API error when Django rejects a CSRF token."""

    def enforce_csrf(self, request: Request) -> None:
        try:
            super().enforce_csrf(request)
        except PermissionDenied:
            raise PermissionDenied(
                _("CSRF validation failed."),
                code="csrf_failed",
            ) from None


class LoginSessionAuthentication(AccountSessionAuthentication):
    """Apply the same CSRF check to anonymous login requests."""

    def authenticate(self, request: Request) -> tuple[CustomUser, None] | None:
        authenticated = super().authenticate(request)
        if authenticated is None:
            self.enforce_csrf(request)
        return authenticated
