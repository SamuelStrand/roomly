import logging
from typing import Any

from django.db import transaction
from django.db.models import Model, QuerySet
from django.http import HttpResponse
from django.utils import translation
from django.utils.translation import gettext_lazy as _
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.viewsets import ModelViewSet, ViewSet

from apps.abstracts.mixins import ReadWriteSerializerMixin
from apps.api.exceptions import Conflict, ServiceUnavailable
from apps.api.rate_limit import rate_limit
from apps.spaces.catalog import get_catalog
from apps.spaces.exports import (
    STATUS_FAILED,
    STATUS_QUEUED,
    create_export,
    delete_export,
    get_export,
)
from apps.spaces.filters import filter_by_name, filter_rooms
from apps.spaces.locking import lock_for_write
from apps.spaces.models import Building, Equipment, Space, SpaceEquipment, SpaceType
from apps.spaces.permissions import (
    CatalogPermission,
    ExportPermission,
    can_see_inactive_rooms,
)
from apps.spaces.serializers import (
    BuildingDetailSerializer,
    BuildingListSerializer,
    BuildingWriteSerializer,
    CatalogFilterSerializer,
    EquipmentDetailSerializer,
    EquipmentListSerializer,
    EquipmentWriteSerializer,
    SpaceDetailSerializer,
    SpaceEquipmentFilterSerializer,
    SpaceEquipmentListSerializer,
    SpaceEquipmentWriteSerializer,
    SpaceFilterSerializer,
    SpaceListSerializer,
    SpaceTypeDetailSerializer,
    SpaceTypeListSerializer,
    SpaceTypeWriteSerializer,
    SpaceWriteSerializer,
)
from apps.spaces.tasks import export_room_inventory
from apps.spaces.usage import get_usage_summary
from apps.users.authentication import AccountSessionAuthentication

logger = logging.getLogger(__name__)


class CatalogViewSet(ReadWriteSerializerMixin, ModelViewSet):
    """
    CRUD for a lookup: buildings, space types, equipment.

    GET list -> *ListSerializer, GET one -> *DetailSerializer,
    POST/PATCH -> *WriteSerializer, the answer -> *DetailSerializer.
    """

    authentication_classes = (AccountSessionAuthentication,)
    permission_classes = (CatalogPermission,)
    http_method_names = ("get", "post", "patch", "delete", "head", "options")
    lookup_value_regex = r"[0-9]+"

    def filter_queryset(self, queryset: QuerySet[Model]) -> QuerySet[Model]:
        """?name=: case-insensitive search in the displayed language."""
        if self.action != "list":
            return queryset
        filters = CatalogFilterSerializer(data=self.request.query_params.dict())
        filters.is_valid(raise_exception=True)
        if "name" in filters.validated_data:
            queryset = filter_by_name(
                queryset=queryset,
                text=filters.validated_data["name"],
                language=translation.get_language(),
            )
        return queryset

    def perform_destroy(self, instance: Model) -> None:
        """
        Delete the row from the database.

        instance.delete() only sets deleted_at, so the queryset is used.
        A row used by a room raises ProtectedError and the API answers 409.
        """
        type(instance).objects.filter(pk=instance.pk).delete()


class BuildingViewSet(CatalogViewSet):
    """Buildings: /api/v1/buildings/."""

    queryset = Building.objects.order_by("name", "pk")
    list_serializer_class = BuildingListSerializer
    detail_serializer_class = BuildingDetailSerializer
    write_serializer_class = BuildingWriteSerializer


class SpaceTypeViewSet(CatalogViewSet):
    """Space types: /api/v1/space-types/."""

    queryset = SpaceType.objects.order_by("name", "pk")
    list_serializer_class = SpaceTypeListSerializer
    detail_serializer_class = SpaceTypeDetailSerializer
    write_serializer_class = SpaceTypeWriteSerializer


class EquipmentViewSet(CatalogViewSet):
    """Equipment: /api/v1/equipment/."""

    queryset = Equipment.objects.order_by("name", "pk")
    list_serializer_class = EquipmentListSerializer
    detail_serializer_class = EquipmentDetailSerializer
    write_serializer_class = EquipmentWriteSerializer


class SpaceViewSet(CatalogViewSet):
    """
    Rooms: /api/v1/spaces/.

    Regular accounts see active rooms only. Staff with spaces.view_space
    also see inactive rooms and can filter by is_active.
    """

    queryset = Space.objects.all()
    list_serializer_class = SpaceListSerializer
    detail_serializer_class = SpaceDetailSerializer
    write_serializer_class = SpaceWriteSerializer

    def get_queryset(self) -> QuerySet[Space]:
        """Rooms with building, type and equipment, hidden if inactive."""
        queryset = (
            Space.objects.select_related("building", "space_type")
            .prefetch_related("equipment")
            .order_by("building__name", "number", "pk")
        )
        if not can_see_inactive_rooms(self.request.user):
            queryset = queryset.filter(is_active=True)
        return queryset

    def filter_queryset(self, queryset: QuerySet[Space]) -> QuerySet[Space]:
        """Apply the list filters:
        ?building=&space_type=&min_capacity=&equipment=&is_active=."""
        if self.action != "list":
            return queryset
        filters = SpaceFilterSerializer(data=self.request.query_params.dict())
        filters.is_valid(raise_exception=True)
        return filter_rooms(
            queryset=queryset,
            values=filters.validated_data,
            with_inactive=can_see_inactive_rooms(self.request.user),
        )

    @action(detail=False, methods=("get",), url_path="catalog")
    def catalog(self, request: DRFRequest) -> DRFResponse:
        """
        Active rooms for discovery: GET /api/v1/spaces/catalog/.

        The snapshot is kept in Redis for 10 minutes per language and is
        replaced after any catalog change. Without Redis it is read from the
        database.
        """
        return DRFResponse(get_catalog())

    @action(
        detail=False,
        methods=("get",),
        url_path="usage-summary",
        permission_classes=(ExportPermission,),
    )
    def usage_summary(self, request: DRFRequest) -> DRFResponse:
        """
        Booking counts per room for the last 7 days: GET /api/v1/spaces/usage-summary/.

        Staff with spaces.view_space only. Read from the daily snapshot, or
        counted from the database when there is no snapshot.
        """
        return DRFResponse(get_usage_summary())

    @transaction.atomic
    def perform_destroy(self, instance: Space) -> None:
        """
        Delete an unused room under the room lock.

        A room with bookings, opening hours or blocked periods raises
        ProtectedError, and the API answers 409. Such a room is retired
        with PATCH {"is_active": false}.
        """
        lock_for_write(instance)
        Space.objects.filter(pk=instance.pk).delete()


class SpaceEquipmentViewSet(CatalogViewSet):
    """
    Room equipment links: /api/v1/space-equipment/.

    DELETE removes only the link. The room and the equipment stay.
    """

    queryset = SpaceEquipment.objects.all()
    list_serializer_class = SpaceEquipmentListSerializer
    detail_serializer_class = SpaceEquipmentListSerializer
    write_serializer_class = SpaceEquipmentWriteSerializer

    def get_queryset(self) -> QuerySet[SpaceEquipment]:
        """Links of active rooms. Staff who see inactive rooms see all links."""
        queryset = SpaceEquipment.objects.select_related("space", "equipment").order_by(
            "space_id", "equipment_id", "pk"
        )
        if not can_see_inactive_rooms(self.request.user):
            queryset = queryset.filter(space__is_active=True)
        return queryset

    def filter_queryset(
        self,
        queryset: QuerySet[SpaceEquipment],
    ) -> QuerySet[SpaceEquipment]:
        """?space=&eauipment=: validated ids,applied after the visibility rule"""
        if self.action != "list":
            return queryset
        filters = SpaceEquipmentFilterSerializer(
            data=self.request.query_params.dict(),
        )
        filters.is_valid(raise_exception=True)
        if "space" in filters.validated_data:
            queryset = queryset.filter(space_id=filters.validated_data["space"])
        if "equipment" in filters.validated_data:
            queryset = queryset.filter(
                equipment_id=filters.validated_data["equipment"],
            )
        return queryset


class SpaceExportViewSet(ViewSet):
    """
    Room inventory CSV: /api/v1/spaces/exports/.

    POST queues a job (202), GET {job_id}/ shows its status and
    GET {job_id}/download/ returns the file. A job is kept 15 minutes and
    only its owner can see it.
    """

    authentication_classes = (AccountSessionAuthentication,)
    permission_classes = (ExportPermission,)
    lookup_value_regex = r"[0-9a-f]{32}"

    @rate_limit(scope="user", limit=5, per="minute", bucket="room-export")
    def create(self, request: DRFRequest) -> DRFResponse:
        """Validate the filters, save the job and queue the worker."""
        filters = SpaceFilterSerializer(data=request.data)
        filters.is_valid(raise_exception=True)
        try:
            job_id = create_export(
                owner_id=request.user.pk,
                filters=dict(filters.validated_data),
                language=translation.get_language(),
            )
        except RedisError:
            logger.exception("Room export could not be saved")
            raise ServiceUnavailable() from None

        try:
            export_room_inventory.delay(job_id)
        except (OperationalError, RedisError):
            logger.exception("Room export enqueue failed job_id=%s", job_id)
            try:
                delete_export(job_id)
            except RedisError:
                pass
            raise ServiceUnavailable() from None

        return DRFResponse(
            {"job_id": job_id, "status": STATUS_QUEUED},
            status=status.HTTP_202_ACCEPTED,
        )

    def retrieve(self, request: DRFRequest, pk: str) -> DRFResponse:
        """Status of the job: queued, ready or failed."""
        job = self.get_job(pk)
        data: dict[str, Any] = {"job_id": pk, "status": job["status"]}
        if job["status"] == STATUS_FAILED:
            data["error"] = job["error"]
        return DRFResponse(data)

    @action(detail=True, methods=("get",))
    def download(self, request: DRFRequest, pk: str) -> HttpResponse:
        """The CSV file, only when the job is ready."""
        job = self.get_job(pk)
        if job["status"] == STATUS_QUEUED:
            raise Conflict(_("The export is not ready yet."), code="export_not_ready")
        if job["status"] == STATUS_FAILED:
            raise Conflict(_("The export failed."), code="export_failed")

        response = HttpResponse(job["content"], content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="rooms-{pk}.csv"'
        return response

    def get_job(self, job_id: str) -> dict[str, Any]:
        """
        The job of the current user.

        Another user's job and an expired job both answer 404, so job ids of
        other people can't be checked.
        """
        try:
            job = get_export(job_id)
        except RedisError:
            logger.exception("Room export could not be read job_id=%s", job_id)
            raise ServiceUnavailable() from None
        if job is None or job["owner"] != self.request.user.pk:
            raise NotFound(_("Export not found or expired."), code="export_not_found")
        return job
