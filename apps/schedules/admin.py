from typing import Any

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import ForeignKey, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, TabularInline

from apps.abstracts.translations import get_translated_value
from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.spaces.locking import SpaceLockForm, lock_for_write
from apps.spaces.models import Space


@admin.display(description=_("Room"), ordering="space")
def localized_room(obj: OpeningHours | BlockedPeriod) -> str:
    return str(obj.space)


class RoomFilter(admin.RelatedFieldListFilter):
    def field_choices(
        self, field: ForeignKey, request: HttpRequest, model_admin: ModelAdmin
    ) -> list[tuple[int, str]]:
        return [(room.pk, str(room)) for room in Space.objects.all()]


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

    def get_queryset(self, request: HttpRequest) -> QuerySet[OpeningHours]:
        return super().get_queryset(request).select_related("space")

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: Space | None = None,
    ) -> bool:
        """Prevent deleting opening hours through the inline."""
        return False


@admin.register(OpeningHours)
class OpeningHoursAdmin(ModelAdmin):
    """Configure the admin interface for opening hours."""

    form = SpaceLockForm
    list_display = (localized_room, "weekday", "opens_at", "closes_at")
    list_filter = (("space", RoomFilter), "weekday")
    search_fields = (
        "space__name__name_contains",
        "space__name_ru__name_contains",
        "space__name_kk__name_contains",
    )
    autocomplete_fields = ("space",)
    ordering = ("space", "weekday")

    fieldsets = (
        (
            _("Room and day"),
            {"fields": ("space", "weekday")},
        ),
        (
            _("Opening hours"),
            {"fields": ("opens_at", "closes_at")},
        ),
        (
            _("Record information"),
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
        raise PermissionDenied(_("Opening hours cannot be deleted."))

    def delete_queryset(
        self,
        request: HttpRequest,
        queryset: QuerySet[OpeningHours],
    ) -> None:
        """Reject bulk deletion of opening-hours records."""
        raise PermissionDenied(_("Opening hours cannot be deleted."))

    def get_queryset(
        self,
        request: HttpRequest,
    ) -> QuerySet[OpeningHours]:
        """Load related rooms efficiently when listing opening hours."""
        return super().get_queryset(request).select_related("space")


class BlockedPeriodForm(SpaceLockForm):
    def clean(self) -> dict[str, Any]:
        data = super().clean()
        if "reason" in self.changed_data and "reason" in data:
            self.instance.reason_ru = self.instance.reason_kk = data["reason"]
        return data


@admin.register(BlockedPeriod)
class BlockedPeriodAdmin(ModelAdmin):
    """Configure the admin interface for blocked periods."""

    form = BlockedPeriodForm
    list_display = (localized_room, "start_time", "end_time", "localized_reason")
    list_filter = (("space", RoomFilter),)
    search_fields = (
        "space__name__name_contains",
        "space__name_ru__name_contains",
        "space__name_kk__name_contains",
        "reason",
    )
    autocomplete_fields = ("space",)
    ordering = ("space", "start_time")

    fieldsets = (
        (
            _("Room"),
            {"fields": ("space",)},
        ),
        (
            _("Unavailable interval"),
            {"fields": ("start_time", "end_time", "reason")},
        ),
        (
            _("Record information"),
            {"fields": ("created_at", "updated_at")},
        ),
    )

    readonly_fields = ("created_at", "updated_at")

    @admin.display(description=_("Reason"))
    def localized_reason(self, obj: BlockedPeriod) -> str:
        return get_translated_value(obj, "reason")

    def delete_view(
        self,
        request: HttpRequest,
        object_id: str,
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        """Show the latest confirmation if the record changed during deletion."""
        try:
            return super().delete_view(request, object_id, extra_context)
        except ValidationError as error:
            if getattr(error, "code", None) != "stale":
                raise
            self.message_user(request, error.messages[0], level=messages.ERROR)
            return redirect(request.get_full_path())

    @transaction.atomic
    def delete_model(self, request: HttpRequest, obj: BlockedPeriod) -> None:
        lock_for_write(obj)
        BlockedPeriod.objects.filter(pk=obj.pk).delete()

    def response_action(
        self, request: HttpRequest, queryset: QuerySet[BlockedPeriod]
    ) -> HttpResponse | None:
        """Keep the deletion log and deletion in the same transaction."""
        try:
            with transaction.atomic():
                return super().response_action(request, queryset)
        except ValidationError as error:
            if getattr(error, "code", None) != "stale":
                raise
            self.message_user(request, error.messages[0], level=messages.ERROR)
            return redirect(request.get_full_path())

    @transaction.atomic
    def delete_queryset(
        self, request: HttpRequest, queryset: QuerySet[BlockedPeriod]
    ) -> None:
        periods = {
            period.pk: (period.space_id, period.updated_at) for period in queryset
        }
        list(
            Space.objects.filter(pk__in={space_id for space_id, _ in periods.values()})
            .order_by("pk")
            .select_for_update()
        )
        rows = BlockedPeriod.objects.filter(pk__in=periods).order_by("pk")
        current = {
            pk: (space_id, updated_at)
            for pk, space_id, updated_at in rows.select_for_update().values_list(
                "pk", "space_id", "updated_at"
            )
        }
        if current != periods:
            raise ValidationError(
                _("The selection changed. Reload and try again."), code="stale"
            )
        rows.delete()

    def get_queryset(
        self,
        request: HttpRequest,
    ) -> QuerySet[BlockedPeriod]:
        """Load related rooms efficiently when listing blocked periods."""
        return super().get_queryset(request).select_related("space")
