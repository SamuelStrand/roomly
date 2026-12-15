from typing import Any

from rest_framework.serializers import (
    BooleanField,
    IntegerField,
    ModelSerializer,
    Serializer,
    SerializerMethodField,
)

from apps.abstracts.translations import (
    TranslatedFieldsSerializerMixin,
    get_translated_value,
)
from apps.spaces.locking import save_with_locks
from apps.spaces.models import Building, Equipment, Space, SpaceEquipment, SpaceType


class CatalogSerializer(TranslatedFieldsSerializerMixin, ModelSerializer):
    """Base serializer for a catalog record with translated name"""

    class Meta:
        """Meta data of the serializer"""

        fields = ("id", "name")
        translated_fields = ("name",)


class BuildingSerializer(CatalogSerializer):
    """Building in the API"""

    class Meta(CatalogSerializer.Meta):
        """Meta data of the serializer"""

        model = Building


class SpaceTypeSerializer(CatalogSerializer):
    """Space type in the API"""

    class Meta(CatalogSerializer.Meta):
        """Meta data of the Serializer"""

        model = SpaceType


class EquipmentSerializer(CatalogSerializer):
    """Equipment item in the API"""

    class Meta(CatalogSerializer.Meta):
        """Meta data of the serializer"""

        model = Equipment


class SpaceSerializer(TranslatedFieldsSerializerMixin, ModelSerializer):
    """Room in the API
    building and space_type are written as ids.
    The name of the building,
    the type and the equipment are returned in the request language"""
    building_name = SerializerMethodField()
    space_type_name = SerializerMethodField()
    equipment = SerializerMethodField()

    class Meta:
        """Meta data of the serializer"""

        model = Space
        fields = (
            "id",
            "building",
            "building_name",
            "space_type",
            "space_type_name",
            "name",
            "number",
            "floor",
            "capacity",
            "is_active",
            "equipment",
        )
        translated_fields = ("name",)

    def get_building_name(self, space: Space) -> str:
        """Building name in the request language"""
        return get_translated_value(instance=space.building, field_name="name")

    def get_space_type_name(self, space: Space) -> str:
        """Space type name in the request language"""
        return get_translated_value(instance=space.space_type, field_name="name")

    def get_equipment(self, space: Space) -> list[dict[str, Any]]:
        """Equipment of the room:id and name in the request language"""
        return [
            {
                "id": equipment.pk,
                "name": get_translated_value(instance=equipment, field_name="name"),
            }
            for equipment in space.equipment.all()
        ]

    def create(self, validated_data: dict[str, Any]) -> Space:
        """Check the model rules and save the new room"""
        space = Space(**validated_data)
        save_with_locks(space)
        return space

    def update(self, instance: Space, validated_data: dict[str, Any]) -> Space:
        """Change the room under the room lock"""
        for field, value in validated_data.items():
            setattr(instance, field, value)
        save_with_locks(instance)
        return instance


class SpaceFilterSerializer(Serializer):
    """Query params of the room list"""

    building = IntegerField(min_value=1, required=False)
    space_type = IntegerField(min_value=1, required=False)
    min_capacity = IntegerField(min_value=1, required=False)
    equipment = IntegerField(min_value=1, required=False)
    is_active = BooleanField(required=False)


class SpaceEquipmentSerializer(ModelSerializer):
    """Link between a room and an equipment item
    DRF checks that both ids exist and that the pair is unique"""

    class Meta:
        """Meta data of the serializer"""

        model = SpaceEquipment
        fields = ("id", "space", "equipment")
