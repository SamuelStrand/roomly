from typing import Any

from rest_framework.serializers import (
    BooleanField,
    CharField,
    IntegerField,
    ModelSerializer,
    Serializer,
    SerializerMethodField,
)

from apps.abstracts.translations import (
    TranslatedFieldsSerializerMixin,
    TranslatedTextField,
    get_translated_value,
    get_translations,
)
from apps.spaces.locking import save_with_locks
from apps.spaces.models import (
    NAME_MAX_LENGTH,
    Building,
    Equipment,
    Space,
    SpaceEquipment,
    SpaceType,
)


class CatalogListSerializer(ModelSerializer):
    """GET of the list: id and the name in the request language."""

    name = TranslatedTextField()

    class Meta:
        """Fields of the list."""

        fields = ("id", "name")


class CatalogDetailSerializer(CatalogListSerializer):
    """GET of one record and the answer after POST/PATCH."""

    name_translations = SerializerMethodField()

    class Meta(CatalogListSerializer.Meta):
        """The detail also shows all three names for the edit form."""

        fields = ("id", "name", "name_translations", "created_at", "updated_at")

    def get_name_translations(self, instance: Any) -> dict[str, str]:
        """The three saved names."""
        return get_translations(instance=instance, field_name="name")


class CatalogWriteSerializer(TranslatedFieldsSerializerMixin, ModelSerializer):
    """
    POST and PATCH body: {"name_translations": {"en": .., "ru": .., "kk": ..}}.

    The mixin checks all three languages and the unique English name.
    """

    class Meta:
        """Only the translated name can be written."""

        fields = ("name",)
        translated_fields = ("name",)


class BuildingListSerializer(CatalogListSerializer):
    """Building in the list."""

    class Meta(CatalogListSerializer.Meta):
        """Model of the serializer."""

        model = Building


class BuildingDetailSerializer(CatalogDetailSerializer):
    """One building."""

    class Meta(CatalogDetailSerializer.Meta):
        """Model of the serializer."""

        model = Building


class BuildingWriteSerializer(CatalogWriteSerializer):
    """Create or change a building."""

    class Meta(CatalogWriteSerializer.Meta):
        """Model of the serializer."""

        model = Building


class SpaceTypeListSerializer(CatalogListSerializer):
    """Room type in the list."""

    class Meta(CatalogListSerializer.Meta):
        """Model of the serializer."""

        model = SpaceType


class SpaceTypeDetailSerializer(CatalogDetailSerializer):
    """One room type."""

    class Meta(CatalogDetailSerializer.Meta):
        """Model of the serializer."""

        model = SpaceType


class SpaceTypeWriteSerializer(CatalogWriteSerializer):
    """Create or change a room type."""

    class Meta(CatalogWriteSerializer.Meta):
        """Model of the serializer."""

        model = SpaceType


class EquipmentListSerializer(CatalogListSerializer):
    """Equipment item in the list."""

    class Meta(CatalogListSerializer.Meta):
        """Model of the serializer."""

        model = Equipment


class EquipmentDetailSerializer(CatalogDetailSerializer):
    """One equipment item."""

    class Meta(CatalogDetailSerializer.Meta):
        """Model of the serializer."""

        model = Equipment


class EquipmentWriteSerializer(CatalogWriteSerializer):
    """Create or change an equipment item."""

    class Meta(CatalogWriteSerializer.Meta):
        """Model of the serializer."""

        model = Equipment


class CatalogFilterSerializer(Serializer):
    """Query params of a lookup list: ?name=lib."""

    name = CharField(max_length=NAME_MAX_LENGTH, required=False, allow_blank=False)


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
