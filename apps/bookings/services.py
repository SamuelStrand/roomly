"""Actor rules and writes shared by the booking entry points."""

from datetime import datetime
from re import escape, search
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import PermissionDenied

from apps.abstracts.dispatch import enqueue_on_commit
from apps.abstracts.translations import (
    get_language_codes,
    get_translated_value,
    get_translation_field_name,
)
from apps.bookings.models import Booking
from apps.bookings.tasks import (
    create_booking_decision_notice,
    create_booking_receipt,
)
from apps.spaces.locking import lock_for_write, save_with_locks
from apps.spaces.models import Space
from apps.users.models import CustomUser


def is_manager(user: CustomUser) -> bool:
    return user.is_staff and user.has_perm("bookings.change_booking")


def can_view_all(user: CustomUser) -> bool:
    return is_manager(user) or (
        user.is_staff and user.has_perm("bookings.view_booking")
    )


def room_label(space: Space, language: str) -> str:
    name = get_translated_value(space, "name", language)
    if search(rf"(?<!\w){escape(space.number)}(?!\w)", name):
        return name
    return f"{space.number} {name}"


def queue_notice(booking: Booking, event: str) -> None:
    """
    Send a notice after commit.

    event: submitted, approved, rejected or cancelled. The snapshot freezes
    what happened, so a late job does not describe a newer state.

    Call it in the transaction that holds the room lock. booking.space may
    have been loaded before the lock, so the room is read again here.
    """
    space = Space.objects.get(pk=booking.space_id)
    event_key = f"booking-{event}:{booking.pk}"
    snapshot = {
        "status": "pending" if event == "submitted" else event,
        # "room" stays a string for workers that still run the old code.
        "room": str(space),
        "room_number": space.number,
        "room_names": {
            language: room_label(space, language)
            for language in get_language_codes()
        },
        "start": booking.start_time.isoformat(),
        "end": booking.end_time.isoformat(),
        **{
            name: {
                language: get_translated_value(booking, name, language)
                for language in get_language_codes()
            }
            for name in ("purpose", "rejection_reason")
        },
    }
    task = (
        create_booking_receipt
        if event == "submitted"
        else create_booking_decision_notice
    )
    enqueue_on_commit(
        task, event_id=event_key, args=(booking.pk, event_key, snapshot)
    )


def lock_applicant(user_id: int) -> CustomUser:
    """Read the current account and prevent updates until commit."""
    applicant = (
        CustomUser.objects.select_for_update(no_key=True).filter(pk=user_id).first()
    )
    if applicant is None:
        raise ValidationError(
            _("The applicant's account is not active."), code="inactive_user"
        )
    return applicant


def create_booking(user: CustomUser, data: dict[str, Any]) -> Booking:
    booking = Booking(**data, user=user)
    with transaction.atomic():
        lock_for_write(booking)
        booking.user = lock_applicant(booking.user_id)
        booking.full_clean()
        booking.save()
        queue_notice(booking, "submitted")
    return booking


def check_can_move(
    booking: Booking, data: dict[str, Any], user: CustomUser
) -> None:
    """
    After the original start only a manager may move someone's request.

    booking holds the stored values, read under the lock; data holds the new
    ones. A missing or empty value is not a change.
    """
    space = data.get("space")
    moved = (space is not None and space.pk != booking.space_id) or any(
        data.get(name) not in (None, getattr(booking, name))
        for name in ("start_time", "end_time")
    )
    if (
        moved
        and booking.status == Booking.Status.PENDING
        and booking.start_time <= timezone.now()
        and not (is_manager(user) and booking.user_id != user.pk)
    ):
        raise PermissionDenied(
            _("Only staff can move a booking request that has already started."),
            code="move_after_start",
        )


def update_booking(
    booking: Booking, data: dict[str, Any], user: CustomUser
) -> Booking:
    def change() -> None:
        check_can_move(booking, data, user)
        booking.user = lock_applicant(booking.user_id)
        for name, value in data.items():
            setattr(booking, name, value)

    space = data.get("space")
    save_with_locks(booking, change, space.pk if space else None)
    return booking


def check_can_cancel(booking: Booking, user: CustomUser) -> None:
    """After the start only a manager may cancel, and not their own booking."""
    if (
        booking.status in Booking.ACTIVE_STATUSES
        and booking.start_time <= timezone.now()
        and not (is_manager(user) and booking.user_id != user.pk)
    ):
        raise PermissionDenied(
            _("Only staff can cancel a booking that has already started."),
            code="cancel_after_start",
        )


def check_can_archive(booking: Booking, user: CustomUser) -> None:
    """Another person's booking needs delete_booking, and change if it cancels."""
    if booking.user_id != user.pk:
        allowed = (
            user.is_staff
            and can_view_all(user)
            and user.has_perm("bookings.delete_booking")
            and (booking.status not in Booking.ACTIVE_STATUSES or is_manager(user))
        )
        if not allowed:
            raise PermissionDenied()
    check_can_cancel(booking, user)


def archive_booking(booking: Booking, user: CustomUser) -> None:
    """Cancel an active booking and hide it, in one write."""
    cancels = False

    def change() -> None:
        nonlocal cancels
        check_can_archive(booking, user)
        cancels = booking.status in Booking.ACTIVE_STATUSES
        if cancels:
            booking.status = Booking.Status.CANCELLED
        booking.deleted_at = timezone.now()

    with transaction.atomic():
        save_with_locks(booking, change)
        if cancels:
            queue_notice(booking, "cancelled")


def change_status(
    booking: Booking,
    new_status: str,
    user: CustomUser,
    reason: dict[str, str] | None = None,
) -> Booking:
    """Approve, reject, cancel or complete through the shared write path."""

    def change() -> None:
        if new_status not in Booking.ALLOWED_TRANSITIONS.get(booking.status, ()):
            raise ValidationError(
                Booking.TRANSITION_MESSAGE,
                code="forbidden_transition",
                params={
                    "old": Booking.Status(booking.status).label,
                    "new": Booking.Status(new_status).label,
                },
            )
        if new_status == Booking.Status.CANCELLED:
            check_can_cancel(booking, user)
        if new_status == Booking.Status.APPROVED:
            booking.user = lock_applicant(booking.user_id)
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

    with transaction.atomic():
        save_with_locks(booking, change)
        if new_status != Booking.Status.COMPLETED:
            queue_notice(booking, str(new_status))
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
