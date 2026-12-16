from re import escape, search
from typing import ClassVar

from django.core.validators import MinValueValidator
from django.db.models import (
    CASCADE,
    PROTECT,
    BooleanField,
    CharField,
    CheckConstraint,
    ForeignKey,
    IntegerField,
    ManyToManyField,
    PositiveIntegerField,
    Q,
    UniqueConstraint,
)
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import AbstractBaseModel
from apps.abstracts.translations import get_translated_value

NAME_MAX_LENGTH = 100
NUMBER_MAX_LENGTH = 20


class Building(AbstractBaseModel):
    """University building that contains rooms"""

    name = CharField(
        verbose_name=_("Name"),
        max_length=NAME_MAX_LENGTH,
        unique=True,
    )
    name_ru = CharField(
        verbose_name=_("Name (Russian)"),
        max_length=NAME_MAX_LENGTH,
        blank=True,
        default="",
    )
    name_kk = CharField(
        verbose_name=_("Name (Kazakh)"),
        max_length=NAME_MAX_LENGTH,
        blank=True,
        default="",
    )

    class Meta:
        verbose_name = _("Building")
        verbose_name_plural = _("Buildings")
        ordering = ("name",)

    def __str__(self) -> str:
        return get_translated_value(self, "name")


class SpaceType(AbstractBaseModel):
    """Kind of room"""

    name = CharField(
        verbose_name=_("Name"),
        max_length=NAME_MAX_LENGTH,
        unique=True,
    )
    name_ru = CharField(
        verbose_name=_("Name (Russian)"),
        max_length=NAME_MAX_LENGTH,
        blank=True,
        default="",
    )
    name_kk = CharField(
        verbose_name=_("Name (Kazakh)"),
        max_length=NAME_MAX_LENGTH,
        blank=True,
        default="",
    )

    class Meta:
        verbose_name = _("Space type")
        verbose_name_plural = _("Space types")
        ordering = ("name",)

    def __str__(self) -> str:
        return get_translated_value(self, "name")


class Equipment(AbstractBaseModel):
    """Equipment item that can be installed in rooms"""

    name = CharField(
        verbose_name=_("Name"),
        max_length=NAME_MAX_LENGTH,
        unique=True,
    )
    name_ru = CharField(
        verbose_name=_("Name (Russian)"),
        max_length=NAME_MAX_LENGTH,
        blank=True,
        default="",
    )
    name_kk = CharField(
        verbose_name=_("Name (Kazakh)"),
        max_length=NAME_MAX_LENGTH,
        blank=True,
        default="",
    )

    class Meta:
        verbose_name = _("Equipment")
        verbose_name_plural = _("Equipment")
        ordering = ("name",)

    def __str__(self) -> str:
        return get_translated_value(self, "name")


class Space(AbstractBaseModel):
    """Bookable room inside  building"""

    building = ForeignKey(
        to=Building,
        verbose_name=_("Building"),
        on_delete=PROTECT,
        related_name="spaces",
    )
    space_type = ForeignKey(
        to=SpaceType,
        verbose_name=_("Space type"),
        on_delete=PROTECT,
        related_name="spaces",
    )
    name = CharField(
        verbose_name=_("Name"),
        max_length=NAME_MAX_LENGTH,
    )
    name_ru = CharField(
        verbose_name=_("Name (Russian)"),
        max_length=NAME_MAX_LENGTH,
        blank=True,
        default="",
    )
    name_kk = CharField(
        verbose_name=_("Name (Kazakh)"),
        max_length=NAME_MAX_LENGTH,
        blank=True,
        default="",
    )
    number = CharField(
        verbose_name=_("Number"),
        max_length=NUMBER_MAX_LENGTH,
    )
    floor = IntegerField(
        verbose_name=_("Floor"),
    )
    capacity = PositiveIntegerField(
        verbose_name=_("Capacity"),
        validators=[MinValueValidator(1)],
    )
    is_active = BooleanField(
        verbose_name=_("Is active"),
        default=True,
    )
    equipment = ManyToManyField(
        to=Equipment,
        verbose_name=_("Equipment"),
        through="SpaceEquipment",
        related_name="spaces",
        blank=True,
    )

    class Meta:
        verbose_name = _("Space")
        verbose_name_plural = _("Spaces")
        ordering = ("number",)
        constraints: ClassVar[list[CheckConstraint | UniqueConstraint]] = [
            CheckConstraint(
                condition=Q(capacity__gt=0),
                name="space_capacity_positive",
                violation_error_message=_("Capacity must be greater than 0"),
            ),
            UniqueConstraint(
                fields=("building", "number"),
                name="space_unique_building_number",
                violation_error_message=_(
                    "This building already has a room with this number"
                ),
            ),
        ]

    def display_label(self, language: str | None = None) -> str:
        name = get_translated_value(self, "name", language)
        if search(rf"(?<!\w){escape(self.number)}(?!\w)", name):
            return name
        return f"{self.number} {name}"

    def __str__(self) -> str:
        return self.display_label()


class SpaceEquipment(AbstractBaseModel):
    """Link table"""

    space = ForeignKey(
        to=Space,
        verbose_name=_("Space"),
        on_delete=CASCADE,
        related_name="equipment_links",
    )
    equipment = ForeignKey(
        to=Equipment,
        verbose_name=_("Equipment"),
        on_delete=PROTECT,
        related_name="space_links",
    )

    class Meta:
        verbose_name = _("Space equipment")
        verbose_name_plural = _("Space equipment")
        constraints: ClassVar[list[CheckConstraint | UniqueConstraint]] = [
            UniqueConstraint(
                fields=("space", "equipment"),
                name="space_equipment_unique_pair",
                violation_error_message=_(
                    "This equipment is already linked to the room"
                ),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.space} - {self.equipment}"
