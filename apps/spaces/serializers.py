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


class SpaceListSerializer(ModelSerializer):
    """
    GET of the room list.

    FK: building and space_type ids with their names. M2M: equipment.
    The view loads them with select_related and prefetch_related.
    """

    name = TranslatedTextField()
    building_name = SerializerMethodField()
    space_type_name = SerializerMethodField()
    equipment = SerializerMethodField()

    class Meta:
        """The keys that React reads."""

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

    def get_building_name(self, space: Space) -> str:
        """Building name in the request language."""
        return get_translated_value(instance=space.building, field_name="name")

    def get_space_type_name(self, space: Space) -> str:
        """Room type name in the request language."""
        return get_translated_value(instance=space.space_type, field_name="name")

    def get_equipment(self, space: Space) -> list[dict[str, Any]]:
        """Equipment of the room from the prefetched list: no query per room."""
        return [
            {
                "id": equipment.pk,
                "name": get_translated_value(instance=equipment, field_name="name"),
            }
            for equipment in space.equipment.all()
        ]


class SpaceDetailSerializer(SpaceListSerializer):
    """One room and the answer after POST/PATCH: adds the three names."""

    name_translations = SerializerMethodField()

    class Meta(SpaceListSerializer.Meta):
        """List fields plus the translations and dates."""

        fields = (
            *SpaceListSerializer.Meta.fields,
            "name_translations",
            "created_at",
            "updated_at",
        )

    def get_name_translations(self, space: Space) -> dict[str, str]:
        """The three saved names of the room."""
        return get_translations(instance=space, field_name="name")


class SpaceWriteSerializer(TranslatedFieldsSerializerMixin, ModelSerializer):
    """
    POST and PATCH body of a room.

    building and space_type are ids. The save runs under the room lock.
    """

    class Meta:
        """Writable fields of a room."""

        model = Space
        fields = (
            "building",
            "space_type",
            "name",
            "number",
            "floor",
            "capacity",
            "is_active",
        )
        translated_fields = ("name",)

    def create(self, validated_data: dict[str, Any]) -> Space:
        """Check the model rules and save the new room."""
        space = Space(**validated_data)
        save_with_locks(space)
        return space

    def update(self, instance: Space, validated_data: dict[str, Any]) -> Space:
        """Change the room under the room lock."""
        for field, value in validated_data.items():
            setattr(instance, field, value)
        save_with_locks(instance)
        return instance


class SpaceFilterSerializer(Serializer):
    """Query params of the room list and the CSV export."""

    building = IntegerField(min_value=1, required=False)
    space_type = IntegerField(min_value=1, required=False)
    min_capacity = IntegerField(min_value=1, required=False)
    equipment = IntegerField(min_value=1, required=False)
    is_active = BooleanField(required=False)


class SpaceEquipmentListSerializer(ModelSerializer):
    """GET of a link: ids plus the room number and the equipment name."""

    space_number = CharField(source="space.number", read_only=True)
    equipment_name = SerializerMethodField()

    class Meta:
        """Fields of a link."""

        model = SpaceEquipment
        fields = ("id", "space", "space_number", "equipment", "equipment_name")

    def get_equipment_name(self, link: SpaceEquipment) -> str:
        """Equipment name in the request language."""
        return get_translated_value(instance=link.equipment, field_name="name")


class SpaceEquipmentWriteSerializer(ModelSerializer):
    """
    POST and PATCH body of a link: {"space": 1, "equipment": 2}.

    DRF checks that both ids exist and that the pair is unique
    (UniqueConstraint space_equipment_unique_pair).
    """

    class Meta:
        """Writable fields of a link."""

        model = SpaceEquipment
        fields = ("space", "equipment")


class SpaceEquipmentFilterSerializer(Serializer):
    """Query params of the link list: ?space=1&equipment=2."""

    space = IntegerField(min_value=1, required=False)
    equipment = IntegerField(min_value=1, required=False)
