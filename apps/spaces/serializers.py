from rest_framework.serializers import ModelSerializer

from apps.abstracts.translations import TranslatedFieldsSerializerMixin
from apps.spaces.models import Building, Equipment, SpaceType


class CatalogSerializer(TranslatedFieldsSerializerMixin,ModelSerializer):
    """Base serializer for a catalog record with translated name """
    class Meta:
        """Meta data of the serializer"""
        fields=("id","name")
        translated_fields=("name",)


class BuildingSerializer(CatalogSerializer):
    """Building in the API"""
    class Meta(CatalogSerializer.Meta):
        """Meta data of the serializer"""
        model=Building


class SpaceTypeSerializer(CatalogSerializer):
    """Space type in the API"""
    class Meta(CatalogSerializer.Meta):
        """Meta data of the Serializer"""
        model=SpaceType

class EquipmentSerializer(CatalogSerializer):
    """Equipment item in the API"""
    class Meta(CatalogSerializer.Meta):
        """Meta data of the serializer"""
        model =Equipment