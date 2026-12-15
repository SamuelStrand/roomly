from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import AbstractBaseModel


class OpeningHours(AbstractBaseModel):
    """Opening hours for a room."""

    space = models.ForeignKey(
        to="spaces.Space",
        verbose_name=_("Room"),
        on_delete=models.PROTECT,
        related_name="opening_hours",
    )

    class Weekday(models.IntegerChoices):
        """Days of the week, following Python's weekday numbering."""

        MONDAY = 0, _("Monday")
        TUESDAY = 1, _("Tuesday")
        WEDNESDAY = 2, _("Wednesday")
        THURSDAY = 3, _("Thursday")
        FRIDAY = 4, _("Friday")
        SATURDAY = 5, _("Saturday")
        SUNDAY = 6, _("Sunday")

    weekday = models.IntegerField(_("Weekday"), choices=Weekday.choices)
    opens_at = models.TimeField(_("Opens at"))
    closes_at = models.TimeField(_("Closes at"))

    class Meta:
        """Database configuration for opening hours."""

        verbose_name = _("Opening hours")
        verbose_name_plural = _("Opening hours")

        constraints = (
            models.UniqueConstraint(
                fields=("space", "weekday"),
                name="unique_space_weekday",
                violation_error_code="unique_together",
                violation_error_message=_(
                    "Opening hours already exist for this room and weekday."
                ),
            ),
            models.CheckConstraint(
                condition=Q(weekday__gte=0, weekday__lte=6),
                name="weekday_range_0_6",
            ),
            models.CheckConstraint(
                condition=Q(opens_at__lt=F("closes_at")),
                name="opening_before_closing",
            ),
        )

    def clean(self) -> None:
        """Validate hours, protect the schedule key, and preserve bookings."""
        super().clean()
        errors: dict[str, str] = {}

        if (
            self.opens_at is not None
            and self.closes_at is not None
            and self.opens_at >= self.closes_at
        ):
            errors["closes_at"] = _("Closing time must be later than opening time.")

        original = None
        if self.pk:
            original = type(self).objects.filter(pk=self.pk).first()

        if original is not None:
            if original.space_id != self.space_id:
                errors["space"] = _(
                    "The room cannot be changed for an existing "
                    "opening-hours record."
                )

            if original.weekday != self.weekday:
                errors["weekday"] = _(
                    "The weekday cannot be changed for an existing "
                    "opening-hours record."
                )

        valid_hours = (
            self.space_id is not None
            and self.opens_at is not None
            and self.closes_at is not None
            and self.opens_at < self.closes_at
            and self.weekday is not None
            and 0 <= self.weekday <= 6
        )

        if valid_hours:
            from apps.bookings.models import Booking

            now = timezone.now()
            bookings = Booking.objects.filter(
                space_id=self.space_id,
                status__in=Booking.ACTIVE_STATUSES,
                end_time__gt=now,
            )

            for booking in bookings:
                local_start = timezone.localtime(booking.start_time)
                local_end = timezone.localtime(booking.end_time)

                if local_start.weekday() != self.weekday:
                    continue

                if (
                    local_start.time() < self.opens_at
                    or local_end.time() > self.closes_at
                ):
                    errors["opens_at"] = (
                        _("The proposed opening hours conflict with an active booking.")
                    )
                    break

        if errors:
            raise ValidationError(errors)

    def __str__(self) -> str:
        return f"{self.space} - {self.get_weekday_display()}"


class BlockedPeriod(AbstractBaseModel):
    """A period when a room is unavailable."""

    REASON_MAX_LEN = 255

    space = models.ForeignKey(
        to="spaces.Space",
        verbose_name=_("Room"),
        on_delete=models.PROTECT,
        related_name="blocked_periods",
    )
    start_time = models.DateTimeField(_("Start time"))
    end_time = models.DateTimeField(_("End time"))
    reason = models.CharField(_("Reason (English)"), max_length=REASON_MAX_LEN)
    reason_ru = models.CharField(
        _("Reason (Russian)"), max_length=REASON_MAX_LEN, blank=True, default=""
    )
    reason_kk = models.CharField(
        _("Reason (Kazakh)"), max_length=REASON_MAX_LEN, blank=True, default=""
    )

    class Meta:
        """Database configuration for blocked periods."""

        verbose_name = _("Blocked period")
        verbose_name_plural = _("Blocked periods")

        constraints = (
            models.CheckConstraint(
                condition=Q(start_time__lt=F("end_time")),
                name="blocked_period_start_before_end",
            ),
        )

        indexes = (
            models.Index(
                fields=("space", "start_time"),
                name="blocked_space_start_idx",
            ),
        )

    def clean(self) -> None:
        """Validate the period and prevent conflicts with active bookings."""
        super().clean()
        errors: dict[str, str] = {}

        if not self.reason or not self.reason.strip():
            errors["reason"] = _("Reason cannot be blank.")

        start = self.start_time
        end = self.end_time
        if start is not None and timezone.is_naive(start):
            errors["start_time"] = _("Include a time zone offset.")
        if end is not None and timezone.is_naive(end):
            errors["end_time"] = _("Include a time zone offset.")

        if (
            start is not None
            and end is not None
            and "start_time" not in errors
            and "end_time" not in errors
        ):
            if start >= end:
                errors["end_time"] = _("End time must be later than start time.")

            elif self.space_id is not None:
                from apps.bookings.models import Booking

                if Booking.objects.filter(
                    space_id=self.space_id,
                    status__in=Booking.ACTIVE_STATUSES,
                    start_time__lt=end,
                    end_time__gt=max(timezone.now(), start),
                ).exists():
                    errors["start_time"] = _(
                        "This blocked period overlaps an active booking."
                    )
        if errors:
            raise ValidationError(errors)

    def __str__(self) -> str:
        return f"{self.space} - {self.start_time}"