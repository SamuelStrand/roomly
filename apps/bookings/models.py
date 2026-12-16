from __future__ import annotations

from typing import ClassVar

from django.conf import settings
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db.models import (
    PROTECT,
    SET_NULL,
    CharField,
    CheckConstraint,
    DateTimeField,
    F,
    ForeignKey,
    Index,
    Q,
    TextChoices,
    TextField,
)
from django.utils import timezone as django_timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import AbstractBaseModel
from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.spaces.models import Space


class Booking(AbstractBaseModel):

    PURPOSE_MAX_LENGTH = 255
    STATUS_MAX_LENGTH = 20

    class Status(TextChoices):

        PENDING = "pending", _("Pending")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")
        CANCELLED = "cancelled", _("Cancelled")
        COMPLETED = "completed", _("Completed")

    TRANSITION_MESSAGE = _('Status cannot change from "%(old)s" to "%(new)s".')

    ACTIVE_STATUSES = (Status.PENDING, Status.APPROVED)

    ALLOWED_TRANSITIONS: ClassVar[dict[Status, tuple[Status, ...]]] = {
        Status.PENDING: (Status.APPROVED, Status.REJECTED, Status.CANCELLED),
        Status.APPROVED: (Status.CANCELLED, Status.COMPLETED),
    }

    user = ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("Applicant"),
        on_delete=PROTECT,
        related_name="bookings",
    )
    space = ForeignKey(
        "spaces.Space",
        verbose_name=_("Room"),
        on_delete=PROTECT,
        related_name="bookings",
    )
    purpose = CharField(
        verbose_name=_("Purpose"),
        max_length=PURPOSE_MAX_LENGTH,
    )
    purpose_ru = CharField(
        verbose_name=_("Purpose (Russian)"),
        max_length=PURPOSE_MAX_LENGTH,
        blank=True,
    )
    purpose_kk = CharField(
        verbose_name=_("Purpose (Kazakh)"),
        max_length=PURPOSE_MAX_LENGTH,
        blank=True,
    )
    start_time = DateTimeField(
        verbose_name=_("Start time"),
    )
    end_time = DateTimeField(
        verbose_name=_("End time"),
    )
    status = CharField(
        verbose_name=_("Status"),
        max_length=STATUS_MAX_LENGTH,
        choices=Status.choices,
        default=Status.PENDING,
    )
    rejection_reason = TextField(
        verbose_name=_("Rejection reason"),
        blank=True,
    )
    rejection_reason_ru = TextField(
        verbose_name=_("Rejection reason (Russian)"),
        blank=True,
    )
    rejection_reason_kk = TextField(
        verbose_name=_("Rejection reason (Kazakh)"),
        blank=True,
    )
    reviewed_by = ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("Reviewed by"),
        on_delete=SET_NULL,
        related_name="reviewed_bookings",
        null=True,
        blank=True,
    )
    reviewed_at = DateTimeField(
        verbose_name=_("Reviewed at"),
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = _("Booking")
        verbose_name_plural = _("Bookings")
        ordering = ("-start_time",)
        constraints = (
            CheckConstraint(
                condition=Q(start_time__lt=F("end_time")),
                name="booking_start_before_end",
                violation_error_message=_("End time must be after start time."),
            ),
        )
        indexes = (
            Index(
                fields=["space", "status", "start_time"],
                name="booking_space_status_start_idx",
            ),
        )

    def __str__(self) -> str:
        # Not lazy: __str__ has to return a real str.
        return gettext("Booking #%(pk)s (%(status)s)") % {
            "pk": self.pk,
            "status": self.get_status_display(),
        }

    def clean(self) -> None:
        super().clean()
        errors: dict[str, list[ValidationError]] = {}

        def fail(
            message: str,
            code: str,
            field: str = NON_FIELD_ERRORS,
            params: dict[str, object] | None = None,
        ) -> None:
            errors.setdefault(field, []).append(
                ValidationError(message, code=code, params=params),
            )

        now = django_timezone.now()
        saved = None
        if not self._state.adding:
            saved = type(self).objects.filter(pk=self.pk).first()
        is_new = saved is None

        if self.purpose and not self.purpose.strip():
            fail(_("Purpose is required."), "purpose_required")

        has_interval = self.start_time is not None and self.end_time is not None
        if has_interval and self.start_time >= self.end_time:
            fail(_("End time must be after start time."), "time_order", "end_time")
            has_interval = False

        if is_new:
            if self.status != self.Status.PENDING:
                fail(_("A new booking must start as pending."), "new_not_pending")
        else:
            if self.user_id != saved.user_id:
                fail(_("The applicant cannot be changed."), "applicant_changed")

            details_changed = (
                self.space_id,
                self.purpose,
                self.purpose_ru,
                self.purpose_kk,
                self.start_time,
                self.end_time,
            ) != (
                saved.space_id,
                saved.purpose,
                saved.purpose_ru,
                saved.purpose_kk,
                saved.start_time,
                saved.end_time,
            )
            if details_changed and saved.status != self.Status.PENDING:
                fail(
                    _(
                        "Room, purpose and time can only be changed while the "
                        "booking is pending."
                    ),
                    "details_locked",
                )

            if self.status != saved.status:
                allowed = self.ALLOWED_TRANSITIONS.get(saved.status, ())
                if self.status not in allowed:
                    fail(
                        self.TRANSITION_MESSAGE,
                        "forbidden_transition",
                        params={
                            "old": self.Status(saved.status).label,
                            "new": self.Status(self.status).label,
                        },
                    )
                elif (
                    self.status == self.Status.COMPLETED
                    and saved.end_time > now
                ):
                    fail(
                        _("A booking can be completed only after it has ended."),
                        "not_ended",
                    )

        if (
            self.status == self.Status.REJECTED
            and not (self.rejection_reason or "").strip()
        ):
            fail(
                _("A rejection reason is required to reject a booking."),
                "rejection_reason_required",
            )

        rescheduled = not is_new and (self.start_time, self.end_time) != (
            saved.start_time,
            saved.end_time,
        )
        room_changed = not is_new and self.space_id != saved.space_id
        moved = rescheduled or room_changed
        approving = (
            not is_new
            and self.status == self.Status.APPROVED
            and saved.status != self.Status.APPROVED
        )
        if (
            (is_new or moved or approving)
            and self.start_time is not None
            and self.start_time <= now
        ):
            fail(_("Start time must be in the future."), "start_in_past")

        if (
            (is_new or moved or approving)
            and self.user_id
            and not self.user.is_active
        ):
            fail(_("The applicant's account is not active."), "inactive_user")

        if (
            (is_new or moved or approving)
            and self.space_id
            and not Space.objects.filter(pk=self.space_id, is_active=True).exists()
        ):
            fail(_("The room is not active."), "inactive_space")

        if self.status in self.ACTIVE_STATUSES and has_interval and self.space_id:
            overlaps = (
                type(self)
                .objects.filter(
                    space_id=self.space_id,
                    status__in=self.ACTIVE_STATUSES,
                    start_time__lt=self.end_time,
                    end_time__gt=self.start_time,
                )
                .exclude(pk=self.pk)
            )
            if overlaps.exists():
                fail(
                    _(
                        "The room already has a pending or approved booking "
                        "in this interval."
                    ),
                    "overlap",
                )

            local_start = django_timezone.localtime(self.start_time)
            local_end = django_timezone.localtime(self.end_time)
            if local_start.date() != local_end.date():
                fail(
                    _("A booking must start and end on the same day."),
                    "multi_day",
                )
            elif not OpeningHours.objects.filter(
                space_id=self.space_id,
                weekday=local_start.weekday(),
                opens_at__lte=local_start.time(),
                closes_at__gte=local_end.time(),
            ).exists():
                fail(
                    _("The room is closed during this interval."),
                    "closed_hours",
                )

            if BlockedPeriod.objects.filter(
                space_id=self.space_id,
                start_time__lt=self.end_time,
                end_time__gt=self.start_time,
            ).exists():
                fail(_("The room is blocked during this interval."), "blocked")

        if errors:
            raise ValidationError(errors)
