"""Actor rules and writes shared by the booking entry points."""

from datetime import datetime
from typing import Any

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import PermissionDenied

from apps.abstracts.translations import get_translation_field_name
from apps.bookings.models import Booking
from apps.spaces.locking import save_with_locks
from apps.spaces.models import Space
from apps.users.models import CustomUser


def is_manager(user: CustomUser) -> bool:
    return user.is_staff and user.has_perm("bookings.change_booking")


def can_view_all(user: CustomUser) -> bool:
    return is_manager(user) or (
        user.is_staff and user.has_perm("bookings.view_booking")
    )


def create_booking(user: CustomUser, data: dict[str, Any]) -> Booking:
    booking = Booking(**data, user=user)
    save_with_locks(booking)
    return booking


def update_booking(booking: Booking, data: dict[str, Any]) -> Booking:
    for name, value in data.items():
        setattr(booking, name, value)
    save_with_locks(booking)
    return booking


def check_can_cancel(booking: Booking, user: CustomUser) -> None:
    """After the start only a manager may cancel an active booking."""
    if (
        booking.status in Booking.ACTIVE_STATUSES
        and booking.start_time <= timezone.now()
        and not is_manager(user)
    ):
        raise PermissionDenied(
            _("Only staff can cancel a booking that has already started."),
            code="cancel_after_start",
        )


def archive_booking(booking: Booking, user: CustomUser) -> None:
    """Cancel an active booking and hide it, in one write."""
    check_can_cancel(booking, user)
    if booking.status in Booking.ACTIVE_STATUSES:
        booking.status = Booking.Status.CANCELLED
    booking.deleted_at = timezone.now()
    save_with_locks(booking)


def change_status(
    booking: Booking,
    new_status: str,
    user: CustomUser,
    reason: dict[str, str] | None = None,
) -> Booking:
    """Approve, reject, cancel or complete through the shared write path."""
    if new_status not in Booking.ALLOWED_TRANSITIONS.get(booking.status, ()):
        raise ValidationError(
            _("A %(old)s booking cannot become %(new)s."),
            code="forbidden_transition",
            params={
                "old": booking.get_status_display().lower(),
                "new": Booking.Status(new_status).label.lower(),
            },
        )
    if new_status == Booking.Status.CANCELLED:
        check_can_cancel(booking, user)
    booking.status = new_status
    if new_status in (Booking.Status.APPROVED, Booking.Status.REJECTED):
        booking.reviewed_by = user
        booking.reviewed_at = timezone.now()
    for language, text in (reason or {}).items():
        setattr(
            booking,
            get_translation_field_name("rejection_reason", language),
            text,
        )
    save_with_locks(booking)
    return booking


def blocking_codes(
    user: CustomUser, space: Space, start: datetime, end: datetime
) -> list[str]:
    """Preview what would block a new booking; nothing is locked or saved."""
    draft = Booking(
        user=user, space=space, purpose="-", start_time=start, end_time=end
    )
    try:
        draft.clean()
    except ValidationError as error:
        return sorted(
            {item.code for items in error.error_dict.values() for item in items}
        )
    return []
