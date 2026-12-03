from django.db.models import QuerySet
from rest_framework.viewsets import ModelViewSet

from apps.users.authentication import AccountSessionAuthentication
from apps.notifications.permissions import NotificationPermission
from apps.notifications.serializers import NotificationSerializer
from apps.notifications.models import Notification

class NotificationViewSet(ModelViewSet):
    """Serve authenticated recipients inbox."""

    authentication_classes = (AccountSessionAuthentication, )
    permission_classes = (NotificationPermission, )
    serializer_class = NotificationSerializer
    http_method_names = ("get", "post", "patch", "delete", "head", "options")
    lookup_value_regex = r"[0-9]+"

    def get_queryset(self) -> QuerySet[Notification]:
        return Notification.objects.filter(
            recipient_id=self.request.user.pk,
            deleted_at__isnull=True,
        ).order_by("-created_at", "-pk")