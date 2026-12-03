from django.db.models import Model
from rest_framework.viewsets import ModelViewSet

from apps.spaces.models import Building, Equipment, SpaceType
from apps.spaces.permissions import CatalogPermission
from apps.spaces.serializers import (
    BuildingSerializer,
    EquipmentSerializer,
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




