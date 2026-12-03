from django.db import transaction
from django.db.models import Model, QuerySet
from rest_framework.decorators import action
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.viewsets import ModelViewSet

from apps.spaces.catalog import get_catalog
from apps.spaces.locking import lock_for_write

from apps.spaces.models import Building, Equipment, Space, SpaceEquipment, SpaceType
from apps.spaces.permissions import CatalogPermission, can_see_inactive_rooms
from apps.spaces.serializers import (
    BuildingSerializer,
    EquipmentSerializer,
    SpaceEquipmentSerializer,
    SpaceFilterSerializer,
    SpaceSerializer,
    SpaceTypeSerializer,
)
from apps.users.authentication import AccountSessionAuthentication


class CatalogViewSet(ModelViewSet):
    """CRUD for a catalog lookup: buildings/space types/equipment"""

    authentication_classes=(AccountSessionAuthentication,)
    permission_classes=(CatalogPermission,)
    http_method_names=("get","post","patch","delete","head","options")
    lookup_value_regex=r"[0-9]+"

    def perform_destroy(self,instance:Model)->None:
        """Delete the row from the databse
        instance.delete() only sets deleted_at, so the queryset is used
        A row used by a room raises ProtectedError and the API answers 409"""
        type(instance).objects.filter(pk=instance.pk).delete()


class BuildingViewSet(CatalogViewSet):
    """Buildings: /api/v1/buildings/"""

    queryset=Building.objects.order_by("name","pk")
    serializer_class=BuildingSerializer

class SpaceTypeViewSet(CatalogViewSet):
    """Space types: api/v1/space-types/"""
    queryset=SpaceType.objects.order_by("name","pk")
    serializer_class=SpaceTypeSerializer

class EquipmentViewSet(CatalogViewSet):
    """Equipment: api/v1/equipment/"""
    queryset=Equipment.objects.order_by("name","pk")
    serializer_class=EquipmentSerializer

class SpaceViewSet(CatalogViewSet):
    """
    Rooms: /api/v1/spaces/.

    Regular accounts see active rooms only. Staff with spaces.view_space
    also see inactive rooms and can filter by is_active.
    """

    queryset = Space.objects.all()
    serializer_class = SpaceSerializer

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
        """Apply the list filters: ?building=&space_type=&min_capacity=&equipment=&is_active=."""
        if self.action != "list":
            return queryset
        filters = SpaceFilterSerializer(data=self.request.query_params.dict())
        filters.is_valid(raise_exception=True)
        values = filters.validated_data
        if "building" in values:
            queryset = queryset.filter(building_id=values["building"])
        if "space_type" in values:
            queryset = queryset.filter(space_type_id=values["space_type"])
        if "min_capacity" in values:
            queryset = queryset.filter(capacity__gte=values["min_capacity"])
        if "equipment" in values:
            queryset = queryset.filter(equipment_links__equipment_id=values["equipment"])
        if "is_active" in values and can_see_inactive_rooms(self.request.user):
            queryset = queryset.filter(is_active=values["is_active"])
        return queryset

    @action(detail=False, methods=("get",), url_path="catalog")
    def catalog(self, request: DRFRequest) -> DRFResponse:
        """
        Active rooms for discovery: GET /api/v1/spaces/catalog/.

        The snapshot is kept in Redis for 10 minutes per language and is
        replaced after any catalog change. Without Redis it is read from the
        database.
        """
        return DRFResponse(get_catalog())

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
    serializer_class = SpaceEquipmentSerializer

    def get_queryset(self) -> QuerySet[SpaceEquipment]:
        """Links of active rooms. Staff who see inactive rooms see all links."""
        queryset = SpaceEquipment.objects.select_related("space", "equipment").order_by(
            "space_id", "equipment_id", "pk"
        )
        if not can_see_inactive_rooms(self.request.user):
            queryset = queryset.filter(space__is_active=True)
        return queryset