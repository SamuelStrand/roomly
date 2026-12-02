"""Actor rules and writes shared by the booking entry points."""

from typing import Any

from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import PermissionDenied

from apps.bookings.models import Booking
from apps.spaces.locking import save_with_locks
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
