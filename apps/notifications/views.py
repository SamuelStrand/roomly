from django.conf import settings
from django.db.models import QuerySet
from django.utils import timezone
from kombu.exceptions import OperationalError
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.serializers import BooleanField, ModelSerializer
from rest_framework.status import HTTP_201_CREATED, HTTP_202_ACCEPTED
from rest_framework.viewsets import ModelViewSet

from apps.api.exceptions import ServiceUnavailable
from apps.api.rate_limit import rate_limit
from apps.notifications.models import Notification
from apps.notifications.permissions import NotificationPermission
from apps.notifications.serializers import (
    NotificationCreateSerializer,
    NotificationReadSerializer,
    NotificationReadStateSerializer,
)
from apps.notifications.tasks import send_unread_digest


class NotificationViewSet(ModelViewSet):
    """Serve authenticated recipients inbox."""

    permission_classes = (NotificationPermission,)
    serializer_class = NotificationReadSerializer
    http_method_names = ("get", "post", "patch", "delete", "head", "options")
    lookup_value_regex = r"[0-9]+"

    def get_queryset(self) -> QuerySet[Notification]:
        return Notification.objects.filter(
            recipient_id=self.request.user.pk,
            deleted_at__isnull=True,
        ).order_by("-created_at", "-pk")

    def get_serializer_class(self) -> type[ModelSerializer]:
        if self.action == "create":
            return NotificationCreateSerializer

        if self.action == "partial_update":
            return NotificationReadStateSerializer

        return NotificationReadSerializer

    def filter_queryset(
        self, 
        queryset: QuerySet[Notification],
    ) -> QuerySet[Notification]:
        """Filter the scoped list before pagination."""

        queryset = super().filter_queryset(queryset)
        value = self.request.query_params.get("is_read")

        if self.action != "list" or value is None:
            return queryset

        if value not in ("true", "false"):
            raise ValidationError(
                {"is_read": BooleanField().error_messages["invalid"]},
                code="invalid"
            )

        return queryset.filter(is_read=value == "true")

    def create(
        self,
        request: DRFRequest,
        *args: object,
        **kwargs: object
    ) -> DRFResponse:
        """Create a notification and return its full read representation."""

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)

        data = NotificationReadSerializer(
            serializer.instance,
            context=self.get_serializer_context(),
        ).data

        return DRFResponse(data, status=HTTP_201_CREATED)

    def partial_update(
        self,
        request: DRFRequest,
        *args: object,
        **kwargs: object
    ) -> DRFResponse:
        """Update thу read state and return the full notification."""

        serializer = self.get_serializer(
            self.get_object(),
            data=request.data,
            partial=True
        )

        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)

        data = NotificationReadSerializer(
            serializer.instance,
            context=self.get_serializer_context(),
        ).data

        return DRFResponse(data)

    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request: DRFRequest) -> DRFResponse:
        """Count users unread notifications."""
        count = self.get_queryset().filter(is_read=False).count()

        return DRFResponse({"count": count})

    @action(detail=False, methods=["post"], url_path="mark-all-read")
    def mark_all_read(self, request: DRFRequest) -> DRFResponse:
        """Mark all users unread notifications as read."""

        count = (
            self.get_queryset()
            .filter(is_read=False)
            .update(is_read=True, updated_at=timezone.now())
        )

        return DRFResponse({"updated": count})

    @action(detail=False, methods=["post"], url_path="digest")
    @rate_limit(
        scope="user",
        limit=2,
        per="minute",
        bucket="notification-digest",
    )
    def digest(self, request: DRFRequest) -> DRFResponse:
        """Accept digest requests after the queue accepts them."""
        if not settings.ROOMLY_EMAIL_ENABLED:
            raise ServiceUnavailable(code="email_disabled")

        try:
            result = send_unread_digest.delay(request.user.pk)
        except OperationalError:
            raise ServiceUnavailable() from None

        return DRFResponse(
            {"request_id": result.id},
            status=HTTP_202_ACCEPTED,
        )
