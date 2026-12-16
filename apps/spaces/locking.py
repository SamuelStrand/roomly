"""Write protocol: Space rows in ascending PK order, then the written row."""

from collections.abc import Callable
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Model
from django.forms import ModelForm
from django.utils.translation import gettext_lazy as _

from apps.spaces.models import Space


def lock_for_write(instance: Model, new_space_id: int | None = None) -> None:
    """
    Lock what a write of instance depends on and reject a stale instance.

    instance is a Space or has a space_id. Pass new_space_id when the new
    room is not assigned to the instance yet.
    """
    if not transaction.get_connection().in_atomic_block:
        raise transaction.TransactionManagementError(
            "lock_for_write() needs transaction.atomic().",
        )

    rows = type(instance).objects.filter(pk=instance.pk)
    if isinstance(instance, Space):
        space_ids = {instance.pk}
    else:
        stored_space_id = rows.values_list("space_id", flat=True).first()
        space_ids = {stored_space_id, instance.space_id, new_space_id}
    list(
        Space.objects.select_for_update()
        .filter(pk__in=space_ids - {None})
        .order_by("pk")
    )

    if instance.pk is None:
        return
    # ponytail: QuerySet.update() skips updated_at, so it goes undetected.
    updated_at = rows.select_for_update().values_list("updated_at", flat=True)
    if updated_at.first() != instance.updated_at:
        raise ValidationError(
            _("The record was changed by someone else. Reload it and retry."),
            code="stale",
        )


def save_with_locks(
    instance: Model,
    change: Callable[[], None] | None = None,
    new_space_id: int | None = None,
) -> None:
    """
    Validate and save one instance: the entry point outside Admin.

    change runs after the room locks and before validation and save.
    For an existing instance it uses the re-read row. If it moves the
    instance to another room, pass that room as new_space_id.

    Call it once per transaction. Several calls inside one outer atomic()
    would take room locks out of order.
    """
    with transaction.atomic():
        lock_for_write(instance, new_space_id)
        if change is not None:
            if not instance._state.adding:
                instance.refresh_from_db()
            change()
        instance.full_clean()
        instance.save()


class SpaceLockForm(ModelForm):
    """Lock before model validation; Admin's transaction covers the save."""

    def clean(self) -> dict[str, Any]:
        cleaned_data = super().clean()
        space = cleaned_data.get("space")
        lock_for_write(self.instance, space.pk if space else None)
        return cleaned_data
