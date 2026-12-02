from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.rate_limit import rate_limit
from apps.users.authentication import (
    AccountSessionAuthentication,
    LoginSessionAuthentication,
)
from apps.users.serializers import LoginSerializer


@method_decorator(never_cache, name="dispatch")
class CsrfView(APIView):
    """Issue a CSRF token for a session-based API client."""

    authentication_classes = (AccountSessionAuthentication,)
    permission_classes = (AllowAny,)

    @rate_limit(scope="user_or_ip", limit=5, per="second", bucket="auth-csrf")
    def get(self, request: Request) -> Response:
        return Response({"csrf_token": get_token(request._request)})


@method_decorator(never_cache, name="dispatch")
class LoginView(APIView):
    """Sign in an active account using its email."""

    authentication_classes = (LoginSessionAuthentication,)
    permission_classes = (AllowAny,)

    @rate_limit(scope="ip", limit=10, per="minute", bucket="auth-login")
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        http_request = request._request
        user = authenticate(http_request, **serializer.validated_data)
        if user is None or not user.is_active:
            raise PermissionDenied(
                _("Invalid email or password."),
                code="invalid_credentials",
            )

        login(http_request, user)
        return Response({"csrf_token": get_token(http_request)})


class LogoutView(APIView):
    """End the current authenticated session."""

    authentication_classes = (AccountSessionAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request: Request) -> Response:
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)
