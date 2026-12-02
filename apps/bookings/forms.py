from typing import Any

from apps.abstracts.translations import TranslatedFieldsFormMixin
from apps.bookings.models import Booking
from apps.spaces.locking import SpaceLockForm


class BookingAdminForm(TranslatedFieldsFormMixin, SpaceLockForm):

    translated_fields = ("purpose", "rejection_reason")

    class Meta:
        model = Booking
        fields = "__all__"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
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
