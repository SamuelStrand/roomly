from typing import Any

from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, TabularInline

from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.spaces.locking import SpaceLockForm
from apps.abstracts.translations import (
    TranslatedFieldsFormMixin,
    get_translated_value,
)
from apps.spaces.locking import SpaceLockForm, lock_for_write
from apps.spaces.models import Space


class OpeningHoursInlineForm(forms.ModelForm):
    """Form for opening hours displayed inside a room."""

    class Meta:
        model = OpeningHours
        fields = ("weekday", "opens_at", "closes_at")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)

        if self.instance.pk:
            self.fields["weekday"].disabled = True


class OpeningHoursInline(TabularInline):
    """Display opening hours inline on the room admin page."""

    model = OpeningHours
    form = OpeningHoursInlineForm
    extra = 0
    can_delete = False
    ordering = ("weekday",)
    fields = ("weekday", "opens_at", "closes_at")

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: Any = None,
    ) -> bool:
        """Prevent deleting opening hours through the inline."""
        return False


@admin.register(OpeningHours)
class OpeningHoursAdmin(ModelAdmin):
    """Configure the admin interface for opening hours."""

    form = SpaceLockForm
    list_display = ("space", "weekday", "opens_at", "closes_at")
    list_filter = ("space", "weekday")
    search_fields = ("space__name",)
    autocomplete_fields = ("space",)
    ordering = ("space", "weekday")

    fieldsets = (
        (
            "Room and day",
            {"fields": ("space", "weekday")},
        ),
        (
            "Opening hours",
            {"fields": ("opens_at", "closes_at")},
        ),
        (
            "Record information",
            {"fields": ("created_at", "updated_at")},
        ),
    )

    readonly_fields = ("created_at", "updated_at")

    def get_readonly_fields(
        self,
        request: HttpRequest,
        obj: OpeningHours | None = None,
    ) -> tuple[str, ...]:
        """Prevent changing room and weekday after creation."""
        fields = list(super().get_readonly_fields(request, obj))

        if obj is not None:
            fields.extend(("space", "weekday"))

        return tuple(fields)

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: OpeningHours | None = None,
    ) -> bool:
        """Disable deleting opening hours in the admin."""
        return False

    def get_actions(self, request: HttpRequest) -> dict[str, Any]:
        """Remove the bulk-delete action from the admin list."""
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    def delete_model(
        self,
        request: HttpRequest,
        obj: OpeningHours,
    ) -> None:
        """Reject direct admin deletion of an opening-hours record."""
        raise PermissionDenied("Opening hours cannot be deleted.")

    def delete_queryset(
        self,
        request: HttpRequest,
        queryset: QuerySet[OpeningHours],
    ) -> None:
        """Reject bulk deletion of opening-hours records."""
        raise PermissionDenied("Opening hours cannot be deleted.")

    def get_queryset(
        self,
        request: HttpRequest,
    ) -> QuerySet[OpeningHours]:
        """Load related rooms efficiently when listing opening hours."""
        return super().get_queryset(request).select_related("space")



class BlockedPeriodForm(
    TranslatedFieldsFormMixin,
    SpaceLockForm,
):
    """Validate translated reasons and lock the selected room."""

    translated_fields = ("reason",)
    
    
@admin.register(BlockedPeriod)
class BlockedPeriodAdmin(ModelAdmin):
    """Configure the admin interface for blocked periods."""

    form = BlockedPeriodForm
    list_display = (
    "space",
    "start_time",
    "end_time",
    "localized_reason",
    )
    list_filter = ("space",)
    search_fields = ("space__name", "reason")
    autocomplete_fields = ("space",)
    ordering = ("space", "start_time")

    fieldsets = (
        (
            "Room",
            {"fields": ("space",)},
        ),
        (
            "Unavailable interval",
            {
                "fields": (
                    "start_time",
                    "end_time",
                    "reason",
                    "reason_ru",
                    "reason_kk",
                )
            },
        ),
        (
            "Record information",
            {
                "fields": ("created_at", "updated_at")},
        ),
    )

    readonly_fields = ("created_at", "updated_at")

    @admin.display(description=_("Reason"))
    def localized_reason(self, obj: BlockedPeriod) -> str:
        """Display the blocked-period reason in the active language."""
        return get_translated_value(obj, "reason")

    @transaction.atomic
    def delete_model(
        self,
        request: HttpRequest,
        obj: BlockedPeriod,
    ) -> None:
        """Lock the room and physically delete one blocked period."""
        
        lock_for_write(obj)
        BlockedPeriod.objects.filter(pk=obj.pk).delete()

    @transaction.atomic
    def delete_queryset(
        self,
        request: HttpRequest,
        queryset: QuerySet[BlockedPeriod],
    ) -> None:
        """Lock all affected rooms before bulk-deleting blocked periods."""
        
        pairs = dict(queryset.values_list("pk", "space_id"))

        list(
            Space.objects.filter(pk__in=pairs.values())
            .order_by("pk")
            .select_for_update()
        )

        rows = BlockedPeriod.objects.filter(
            pk__in=pairs
        ).order_by("pk")

        current_pairs = dict(
            rows.select_for_update().values_list("pk", "space_id")
        )

        if current_pairs != pairs:
            raise PermissionDenied(
                _("The selection changed. Reload and try again.")
            )

        rows.delete()

    def delete_model(
        self,
        request: HttpRequest,
        obj: BlockedPeriod,
    ) -> None:
        """Use physical deletion for single and bulk block removal."""
        self.delete_queryset(
            request,
            self.get_queryset(request).filter(pk=obj.pk),
        )

    def get_queryset(
        self,
        request: HttpRequest,
    ) -> QuerySet[BlockedPeriod]:
        """Load related rooms efficiently when listing blocked periods."""
        return super().get_queryset(request).select_related("space")
