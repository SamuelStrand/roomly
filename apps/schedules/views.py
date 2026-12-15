import logging
from datetime import date, datetime, time, timedelta
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.viewsets import ModelViewSet, ViewSet

from apps.api.exceptions import Conflict, ServiceUnavailable
from apps.api.rate_limit import rate_limit
from apps.bookings.models import Booking
from apps.schedules.models import BlockedPeriod, OpeningHours
from apps.schedules.permissions import (
    SchedulePermission,
    TimetablePermission,
    visible_timetable_rooms,
)
from apps.schedules.serializers import (
    BlockedPeriodReadSerializer,
    BlockedPeriodWriteSerializer,
    BlockFilter,
    HoursFilter,
    OpeningHoursReadSerializer,
    OpeningHoursWriteSerializer,
    TimetableEmailInput,
    TimetableQuery,
)
from apps.schedules.tasks import send_timetable_copy
from apps.schedules.timetable import get_timetable
from apps.spaces.locking import lock_for_write
from apps.spaces.models import Space

TIMETABLE_EMAIL_LIMIT = 5

logger = logging.getLogger(__name__)


class ScheduleViewSet(ModelViewSet):
    """Check the input and show the saved row."""

    permission_classes = (SchedulePermission,)
    write_serializer_class: type[BaseSerializer]

    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.action in ("create", "update", "partial_update"):
            return self.write_serializer_class
        return self.serializer_class

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        writer = self.get_serializer(data=request.data)
        writer.is_valid(raise_exception=True)
        self.perform_create(writer)
        reader = self.serializer_class(writer.instance, context=writer.context)
        return Response(
            reader.data,
            status=status.HTTP_201_CREATED,
            headers=self.get_success_headers(reader.data),
        )

    def update(self, request: Request, *args: object, **kwargs: object) -> Response:
        writer = self.get_serializer(
            self.get_object(),
            data=request.data,
            partial=kwargs.get("partial", False),
        )
        writer.is_valid(raise_exception=True)
        self.perform_update(writer)
        reader = self.serializer_class(writer.instance, context=writer.context)
        return Response(reader.data)


class OpeningHoursViewSet(ScheduleViewSet):
    """Provide CRUD operations and filtering for space opening hours."""

    queryset = OpeningHours.objects.order_by("space_id", "weekday", "pk")
    serializer_class = OpeningHoursReadSerializer
    write_serializer_class = OpeningHoursWriteSerializer
    permission_classes = (SchedulePermission,)

    def filter_queryset(
        self, queryset: QuerySet[OpeningHours]
    ) -> QuerySet[OpeningHours]:
        """Apply validated space and weekday filters to the list action."""
        if self.action != "list":
            return queryset

        filters = HoursFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        return queryset.filter(**filters.validated_data)

    @transaction.atomic
    def perform_destroy(self, instance: OpeningHours) -> None:
        """Prevent deletion of opening hours used by active bookings."""
        lock_for_write(instance)

        starts = Booking.objects.filter(
            space_id=instance.space_id,
            status__in=Booking.ACTIVE_STATUSES,
            end_time__gt=timezone.now(),
        ).values_list("start_time", flat=True)

        for start in starts:
            if timezone.localtime(start).weekday() == instance.weekday:
                raise Conflict(
                    _("These opening hours are used by an active booking."),
                    code="opening_hours_in_use",
                )

        self.queryset.filter(pk=instance.pk).delete()


class BlockedPeriodViewSet(ScheduleViewSet):
    """Provide CRUD operations and filtering for blocked periods."""

    queryset = BlockedPeriod.objects.order_by(
        "space_id",
        "start_time",
        "pk",
    )
    serializer_class = BlockedPeriodReadSerializer
    write_serializer_class = BlockedPeriodWriteSerializer
    permission_classes = (SchedulePermission,)

    def filter_queryset(
        self, queryset: QuerySet[BlockedPeriod]
    ) -> QuerySet[BlockedPeriod]:
        """Filter blocked periods by room and local calendar date."""
        if self.action != "list":
            return queryset

        filters = BlockFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)

        data = filters.validated_data.copy()
        day = data.pop("date", None)

        queryset = queryset.filter(**data)

        if day is not None:
            if day in (date.min, date.max):
                raise ValidationError(
                    {"date": _("The date is outside the supported range.")}
                )

            start = timezone.make_aware(datetime.combine(day, time.min))
            end = start + timedelta(days=1)

            queryset = queryset.filter(
                start_time__lt=end,
                end_time__gt=start,
            )

        return queryset

    @transaction.atomic
    def perform_destroy(self, instance: BlockedPeriod) -> None:
        """Lock the affected room and physically delete the block."""
        lock_for_write(instance)
        self.queryset.filter(pk=instance.pk).delete()


class TimetableViewSet(ViewSet):
    """Provide read-only access to room timetables."""

    permission_classes = (TimetablePermission,)

    def get_room(self, request: Request, space_id: int) -> Space:
        """Retrieve a room visible to the user and check object permissions."""
        room = get_object_or_404(
            visible_timetable_rooms(request.user),
            pk=space_id,
        )
        self.check_object_permissions(request, room)
        return room

    def retrieve(self, request: Request, space_id: int) -> Response:
        """Return the timetable for a room and the requested date range."""
        room = self.get_room(request, space_id)
        window = TimetableQuery(data=request.query_params)
        window.is_valid(raise_exception=True)
        return Response(get_timetable(room.pk, **window.validated_data))

    @rate_limit(
        scope="user",
        limit=TIMETABLE_EMAIL_LIMIT,
        per="minute",
        bucket="timetable-email",
    )
    def email(self, request: Request, space_id: int) -> Response:
        """Queue an email with the requested room timetable."""
        if not settings.ROOMLY_EMAIL_ENABLED:
            raise ServiceUnavailable(code="email_disabled")

        room = self.get_room(request, space_id)
        window = TimetableEmailInput(data=request.data)
        window.is_valid(raise_exception=True)
        start = window.validated_data["start"]
        days = window.validated_data["days"]
        request_id = uuid4().hex
        try:
            result = send_timetable_copy.delay(
                request.user.pk,
                room.pk,
                start.isoformat(),
                days,
                request_id,
            )
        except (OperationalError, RedisError):
            logger.exception("Timetable email enqueue failed request_id=%s", request_id)
            raise ServiceUnavailable() from None
        logger.info(
            "Timetable email queued request_id=%s task_id=%s", request_id, result.id
        )
        return Response({"request_id": request_id}, status=status.HTTP_202_ACCEPTED)
