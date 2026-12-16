from typing import Any

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import ForeignKey, QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext, ngettext
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin

from apps.abstracts.translations import (
    TranslatedFieldsFormMixin,
    get_translated_value,
)
from apps.bookings.models import Booking
from apps.notifications.models import Notification
from apps.notifications.services import record_notification

MESSAGE_PREVIEW_LENGTH = 80

Fieldsets = tuple[tuple[str, dict[str, Any]], ...]


class NotificationAdminForm(TranslatedFieldsFormMixin, forms.ModelForm):
    """Ask for all three texts when operators add a notice."""

    translated_fields = ("message",)

    def clean(self) -> dict[str, Any]:
        """Set the applicant before Django checks the model."""
        data = super().clean()
        booking = data.get("booking")
        if booking is not None:
            self.instance.recipient_id = booking.user_id
        return data


@admin.register(Notification)
class NotificationAdmin(ModelAdmin):
    """Notification model admin configuration class."""

    form = NotificationAdminForm
    list_display = (
        "id",
        "recipient_email",
        "booking",
        "short_message",
        "read_display",
        "delivery_state",
        "created_at",
    )
    list_display_links = ("id",)
    list_filter = ("is_read", "recipient")
    search_fields = ("message", "message_ru", "message_kk", "recipient__email")
    autocomplete_fields = ("booking",)
    list_select_related = ("recipient", "booking")
    ordering = ("-created_at",)
    list_per_page = 50
    list_filter_sheet = True
    readonly_fields = (
        "created_at",
        "updated_at",
        "deleted_at",
        "event_key",
        "delivery_state",
        "attempt_count",
        "next_attempt_at",
        "claimed_until",
        "sent_at",
    )
    actions = ("mark_as_read",)

    fieldsets: Fieldsets = (
        (
            _("Notification"),
            {
                "classes": ("tab",),
                "fields": (
                    "recipient",
                    "booking",
                    "message",
                    "message_ru",
                    "message_kk",
                ),
            },
        ),
        (
            _("Read status"),
            {
                "classes": ("tab",),
                "fields": ("is_read",),
            },
        ),
        (
            _("Delivery"),
            {
                "classes": ("tab",),
                "fields": (
                    "event_key",
                    "delivery_state",
                    "attempt_count",
                    "next_attempt_at",
                    "claimed_until",
                    "sent_at",
                ),
            },
        ),
        (
            _("Dates"),
            {
                "classes": ("tab",),
                "fields": (
                    "created_at",
                    "updated_at",
                    "deleted_at",
                ),
            },
        ),
    )

    add_fieldsets: Fieldsets = (
        (
            _("Notification"),
            {
                "classes": ("tab",),
                "fields": (
                    "booking",
                    "message",
                    "message_ru",
                    "message_kk",
                ),
            },
        ),
    )

    def get_fieldsets(
        self,
        request: HttpRequest,
        obj: Notification | None = None,
    ) -> Fieldsets:
        """Select fieldset for managing notifications."""
        if obj is None:
            return self.add_fieldsets
        return self.fieldsets

    def get_readonly_fields(
        self,
        request: HttpRequest,
        obj: Notification | None = None,
    ) -> tuple[str, ...]:
        """Protect notification details after creation."""

        fields = tuple(super().get_readonly_fields(request, obj))

        if obj is not None:
            return fields + (
                "recipient",
                "booking",
                "message",
                "message_ru",
                "message_kk",
            )
        return fields

    def formfield_for_foreignkey(
        self, db_field: ForeignKey, request: HttpRequest, **kwargs: object
    ) -> forms.Field | None:
        """Use the same booking access for submitted IDs."""

        if db_field.name == "booking":
            booking_admin = self.admin_site.get_model_admin(Booking)
            if booking_admin.has_view_permission(request):
                kwargs["queryset"] = booking_admin.get_queryset(request).filter(
                    deleted_at__isnull=True
                )
            else:
                kwargs["queryset"] = Booking.objects.none()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(
        self,
        request: HttpRequest,
        obj: Notification,
        form: forms.ModelForm,
        change: bool,
    ) -> None:
        """Use shared add path and update only editable fields."""
        if change:
            obj.save(update_fields=("is_read", "updated_at"))
        else:
            record_notification(obj)

    @admin.display(description=_("Recipient email"), ordering="recipient__email")
    def recipient_email(self, obj: Notification) -> str:
        "Show the notification recipient email."
        return obj.recipient.email

    @admin.display(description=_("Read status"), ordering="is_read")
    def read_display(self, obj: Notification) -> str:
        if obj.is_read:
            return gettext("Read")
        return gettext("Unread")

    @admin.display(description=_("Message"))
    def short_message(self, obj: Notification) -> str:
        """Show shortened notification message."""

        message = get_translated_value(obj, "message").strip()

        if len(message) > MESSAGE_PREVIEW_LENGTH:
            return message[: MESSAGE_PREVIEW_LENGTH - len("...")] + "..."

        return message

    @admin.action(
        description=_("Mark selected unread notification as read."),
        permissions=["change"],
    )
    def mark_as_read(
        self,
        request: HttpRequest,
        queryset: QuerySet[Notification],
    ) -> None:
        """Mark selected unread notices as read."""

        if not self.has_change_permission(request):
            raise PermissionDenied

        count = queryset.filter(is_read=False).update(is_read=True)

        self.message_user(
            request,
            ngettext(
                "Marked %(count)d notification as read.",
                "Marked %(count)d notifications as read.",
                count,
            )
            % {"count": count},
            level=messages.SUCCESS,
        )

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: Notification | None = None,
    ) -> bool:
        """Disable deletion through admin."""

        return False
