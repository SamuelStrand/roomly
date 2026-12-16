from typing import Any

from django.core.exceptions import ValidationError
from rest_framework.exceptions import PermissionDenied

from apps.bookings.models import Booking
from apps.bookings.services import check_can_cancel, check_can_move, lock_applicant
from apps.spaces.locking import SpaceLockForm


class BookingAdminForm(SpaceLockForm):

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

    def clean(self) -> dict[str, Any]:
        cleaned_data = super().clean()
        for field in ("purpose", "rejection_reason"):
            if field in self.changed_data and field in cleaned_data:
                for suffix in ("_ru", "_kk"):
                    setattr(self.instance, field + suffix, cleaned_data[field])
        if self.instance._state.adding:
            applicant = cleaned_data.get("user")
            if applicant is not None:
                cleaned_data["user"] = lock_applicant(applicant.pk)
            return cleaned_data
        self.instance.user = lock_applicant(self.instance.user_id)
        # super() took the locks, so this is the row the write replaces.
        stored = Booking.objects.get(pk=self.instance.pk)
        if cleaned_data.get("status") == Booking.Status.CANCELLED:
            try:
                check_can_cancel(stored, self.user)
            except PermissionDenied as error:
                self.add_error(
                    "status",
                    ValidationError(str(error.detail), code="cancel_after_start"),
                )
        try:
            check_can_move(stored, cleaned_data, self.user)
        except PermissionDenied as error:
            raise ValidationError(
                str(error.detail), code="move_after_start"
            ) from error
        return cleaned_data
