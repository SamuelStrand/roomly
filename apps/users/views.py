from uuid import uuid4

from django.conf import settings
from django.contrib.auth import login, logout
from django.db import transaction
from django.db.models import QuerySet
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenViewBase

from apps.abstracts.dispatch import enqueue_on_commit
from apps.api.rate_limit import rate_limit
from apps.users.authentication import (
    AccountSessionAuthentication,
    LoginSessionAuthentication,
)
from apps.users.language import set_preferred_language
from apps.users.models import CustomUser
from apps.users.permissions import UserPermission, can_lookup_users
from apps.users.serializers import (
    AccessRefreshSerializer,
    AdminUserEditSerializer,
    ChangePasswordSerializer,
    LoginSerializer,
    PreferredLanguageSerializer,
    RegistrationSerializer,
    UserCreateSerializer,
    UserEditSerializer,
    UserFilterSerializer,
    UserLookupSerializer,
    UserProfileSerializer,
    save_user,
)
from apps.users.services import archive_user, users_for_api
from apps.users.tasks import send_password_change_alert, send_welcome_email

ACCESS_HEADER = "X-Access-Token"
REFRESH_HEADER = "X-Refresh-Token"


@method_decorator(never_cache, name="dispatch")
class TokenPairView(TokenViewBase):
    """Issue a token pair without starting a browser session."""

    serializer_class = LoginSerializer

    @rate_limit(scope="ip", limit=10, per="minute", bucket="auth-token")
    def post(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        user = serializer.authenticate_user(request._request)
        refresh = RefreshToken.for_user(user)
        return Response(
            UserProfileSerializer(user).data,
            headers={
                ACCESS_HEADER: str(refresh.access_token),
                REFRESH_HEADER: str(refresh),
            },
        )


@method_decorator(never_cache, name="dispatch")
class RefreshAccessView(TokenViewBase):
    """Return a fresh access token and keep the existing refresh token."""

    serializer_class = AccessRefreshSerializer

    @rate_limit(scope="ip", limit=10, per="minute", bucket="auth-refresh")
    def post(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        refresh = serializer.validated_data["refresh"]
        return Response({}, headers={ACCESS_HEADER: str(refresh.access_token)})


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
        http_request = request._request
        user = LoginSerializer(data=request.data).authenticate_user(http_request)
        login(http_request, user)
        return Response({"csrf_token": get_token(http_request)})


@method_decorator(never_cache, name="dispatch")
class RegisterView(APIView):
    """Register a guest as a student and start a signed-in session."""

    authentication_classes = (LoginSessionAuthentication,)
    permission_classes = (AllowAny,)

    @rate_limit(scope="ip", limit=5, per="minute", bucket="auth-register")
    @transaction.atomic
    def post(self, request: Request) -> Response:
        if request.user.is_authenticated:
            raise PermissionDenied(
                _("Sign out before creating another account."),
                code="already_authenticated",
            )

        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        account = save_user(serializer)
        http_request = request._request
        login(http_request, account)
        return Response(
            {
                "csrf_token": get_token(http_request),
                "user": UserProfileSerializer(account).data,
            },
            status=status.HTTP_201_CREATED,
        )


class LogoutView(APIView):
    """End the current authenticated session."""

    authentication_classes = (AccountSessionAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request: Request) -> Response:
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CustomUserViewSet(ListModelMixin, GenericViewSet):
    """Serve account CRUD and the signed-in user's profile."""

    permission_classes = (UserPermission,)
    serializer_class = UserProfileSerializer
    http_method_names = ("get", "post", "patch", "delete", "head", "options")
    lookup_value_regex = r"[0-9]+"

    def get_queryset(self) -> QuerySet[CustomUser]:
        """Limit records to the caller's allowed scope and order by ID."""
        queryset = users_for_api().order_by("pk")
        if self.action == "partial_update":
            queryset = queryset.select_for_update()

        user = self.request.user
        if user.is_superuser:
            return queryset
        if can_lookup_users(user):
            return queryset.filter(is_active=True)
        return queryset.filter(pk=user.pk)

    def filter_queryset(
        self,
        queryset: QuerySet[CustomUser],
    ) -> QuerySet[CustomUser]:
        """Apply directory filters to visible users before pagination."""
        queryset = super().filter_queryset(queryset)
        if self.action != "list":
            return queryset

        params = self.request.query_params
        if not self.request.user.is_superuser and (
            "role" in params or "is_active" in params
        ):
            raise PermissionDenied(
                _("You do not have access to this account."),
                code="restricted_filter",
            )

        filters = UserFilterSerializer(data=params.dict())
        filters.is_valid(raise_exception=True)
        values = filters.validated_data
        if "name" in values:
            queryset = queryset.filter(full_name__name_contains=values["name"])
        if "role" in values:
            queryset = queryset.filter(role=values["role"])
        if "is_active" in values:
            queryset = queryset.filter(is_active=values["is_active"])
        return queryset

    def get_serializer_class(self) -> type[BaseSerializer]:
        """Use the limited directory representation for staff lists."""
        user = self.request.user
        if self.action == "list" and not user.is_superuser and can_lookup_users(user):
            return UserLookupSerializer
        return super().get_serializer_class()

    def create(self, request: Request) -> Response:
        """Provision an account and return its public profile fields."""
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            account = save_user(serializer)
            if settings.ROOMLY_EMAIL_ENABLED:
                event_id = f"welcome-{account.pk}"
                enqueue_on_commit(
                    send_welcome_email,
                    event_id=event_id,
                    args=(account.pk, event_id),
                    using=account._state.db,
                )
        return Response(
            UserProfileSerializer(account).data,
            status=status.HTTP_201_CREATED,
        )

    def retrieve(self, request: Request, pk: str) -> Response:
        """Return a full profile for the owner or a minimal staff lookup."""
        account = self.get_object()
        if request.user.is_superuser or request.user.pk == account.pk:
            return Response(UserProfileSerializer(account).data)
        return Response(UserLookupSerializer(account).data)

    @transaction.atomic
    def partial_update(self, request: Request, pk: str) -> Response:
        """Update an allowed profile using the actor's writable fields."""
        account = self.get_object()
        serializer_class = (
            AdminUserEditSerializer if request.user.is_superuser else UserEditSerializer
        )
        serializer = serializer_class(account, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        account = save_user(serializer)
        return Response(UserProfileSerializer(account).data)

    def destroy(self, request: Request, pk: str) -> Response:
        """Archive the account without deleting any dependent rows."""
        archive_user(self.get_object().pk)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get", "patch"])
    def me(self, request: Request) -> Response:
        """Read or update the caller's own profile fields."""
        if request.method == "PATCH":
            with transaction.atomic():
                accounts = users_for_api().select_for_update().filter(is_active=True)
                account = get_object_or_404(accounts, pk=request.user.pk)
                self.check_object_permissions(request, account)
                serializer = UserEditSerializer(
                    account,
                    data=request.data,
                    partial=True,
                )
                serializer.is_valid(raise_exception=True)
                account = save_user(serializer)
        else:
            account = request.user
            self.check_object_permissions(request, account)

        return Response(UserProfileSerializer(account).data)

    @action(detail=False, methods=["get"], url_path="me/capabilities")
    def capabilities(self, request: Request) -> Response:
        """Return the caller's permissions for campus navigation."""
        user: CustomUser = request.user
        self.check_object_permissions(request, user)
        campus_apps = ("bookings.", "notifications.", "schedules.", "spaces.")
        permissions = user.get_all_permissions() if user.is_staff else set()
        return Response(
            {
                "administrator": user.is_superuser,
                "permissions": sorted(
                    permission
                    for permission in permissions
                    if permission.startswith(campus_apps)
                ),
                "email_enabled": settings.ROOMLY_EMAIL_ENABLED,
            },
            headers={"Cache-Control": "private, no-store"},
        )

    @action(detail=False, methods=["patch"], url_path="me/language")
    @transaction.atomic
    def change_language(self, request: Request) -> Response:
        """Persist the caller's language and invalidate its cached value."""
        accounts = users_for_api().select_for_update().filter(is_active=True)
        account = get_object_or_404(accounts, pk=request.user.pk)
        self.check_object_permissions(request, account)

        serializer = PreferredLanguageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        set_preferred_language(account, serializer.validated_data["preferred_language"])
        return Response(UserProfileSerializer(account).data)

    @action(detail=False, methods=["post"], url_path="me/change-password")
    @rate_limit(scope="user", limit=5, per="minute", bucket="account-password")
    @transaction.atomic
    def change_password(self, request: Request) -> Response:
        """Change the caller's password and notify them after the commit."""
        accounts = users_for_api().select_for_update().filter(is_active=True)
        account = get_object_or_404(accounts, pk=request.user.pk)
        self.check_object_permissions(request, account)

        serializer = ChangePasswordSerializer(account, data=request.data)
        serializer.is_valid(raise_exception=True)
        account.set_password(serializer.validated_data["new_password"])
        account.save(update_fields=("password", "updated_at"))

        if settings.ROOMLY_EMAIL_ENABLED:
            event_id = f"password-change-{uuid4().hex}"
            changed_at = account.updated_at.isoformat()
            enqueue_on_commit(
                send_password_change_alert,
                event_id=event_id,
                args=(account.pk, event_id, changed_at),
                using=account._state.db,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
