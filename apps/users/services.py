from django.db import transaction
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.api.exceptions import Conflict
from apps.users.models import CustomUser


def users_for_api() -> QuerySet[CustomUser]:
    """Keep accounts with only the Admin deletion marker visible."""
    return CustomUser.objects.exclude(is_active=False, deleted_at__isnull=False)


def lock_usable_admin_ids() -> list[int]:
    """Lock active staff superusers in primary key order until commit."""
    return list(
        CustomUser.objects.select_for_update()
        .filter(is_active=True, is_staff=True, is_superuser=True)
        .order_by("pk")
        .values_list("pk", flat=True)
    )


def would_remove_last_admin(
    user_id: int,
    *,
    is_active: bool,
    is_staff: bool,
    is_superuser: bool,
) -> bool:
    """Check the proposed flags inside the transaction performing the write."""
    if is_active and is_staff and is_superuser:
        return False
    return lock_usable_admin_ids() == [user_id]


@transaction.atomic
def archive_user(user_id: int) -> None:
    """Deactivate and archive an account while preserving its relationships."""
    if would_remove_last_admin(
        user_id,
        is_active=False,
        is_staff=False,
        is_superuser=False,
    ):
        raise Conflict(
            _("The last active superuser cannot be archived."),
            code="last_active_superuser",
        )

    account = get_object_or_404(users_for_api().select_for_update(), pk=user_id)
    account.is_active = False
    account.deleted_at = account.deleted_at or timezone.now()
    account.save(update_fields=("is_active", "deleted_at", "updated_at"))
