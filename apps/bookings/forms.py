from typing import Any

from django.core.exceptions import ValidationError
from rest_framework.exceptions import PermissionDenied

from apps.abstracts.translations import TranslatedFieldsFormMixin
from apps.bookings.models import Booking
from apps.bookings.services import check_can_cancel
from apps.spaces.locking import SpaceLockForm


class BookingAdminForm(TranslatedFieldsFormMixin, SpaceLockForm):

    translated_fields = ("purpose", "rejection_reason")

    class Meta:
        model = Booking
        fields = "__all__"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.instance._state.adding:
            # A new request has no rejection reason, so it has none to translate.
            self.translated_fields = ("purpose",)
        status_field = self.fields.get("status")
        if status_field is not None:
            current = self.instance.status
            reachable = (
                current,
                *Booking.ALLOWED_TRANSITIONS.get(current, ()),
            )
            status_field.choices = [
                choice
                for choice in Booking.Status.choices
                if choice[0] in reachable
            ]

    def clean(self) -> dict[str, Any]:
        cleaned_data = super().clean()
        # The instance still holds the stored values: _post_clean runs later.
        if (
            not self.instance._state.adding
            and cleaned_data.get("status") == Booking.Status.CANCELLED
        ):
            try:
                check_can_cancel(self.instance, self.user)
            except PermissionDenied as error:
                self.add_error(
                    "status",
                    ValidationError(str(error.detail), code="cancel_after_start"),
                )
        return cleaned_data
