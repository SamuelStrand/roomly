from django.contrib import admin
from django.db.models import QuerySet
from django.forms import ModelForm
from django.forms.models import BaseInlineFormSet
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, TabularInline

from apps.abstracts.translations import TranslatedFieldsFormMixin, get_translated_value
from apps.schedules.admin import OpeningHoursInline
from apps.spaces.locking import SpaceLockForm
from apps.spaces.models import (
    Building,
    Equipment,
    Space,
    SpaceEquipment,
    SpaceType,
)

TIMESTAMP_FIELDS = ("created_at", "updated_at", "deleted_at")


class CatalogAdminForm(TranslatedFieldsFormMixin, ModelForm):
    """Catalog form: the name is entered in eng,ru,kz"""

    translated_fields = ("name",)


@admin.display(description=_("Name"), ordering="name")
def localized_name(obj: Building | SpaceType | Equipment | Space) -> str:
    return get_translated_value(obj, "name")


class CatalogAdmin(ModelAdmin):
    form = CatalogAdminForm
    list_display = (localized_name, "created_at")
    search_fields = ("name", "name_ru", "name_kk")
    readonly_fields = TIMESTAMP_FIELDS
    fieldsets = (
        (None, {"fields": ("name", "name_ru", "name_kk")}),
        (_("Dates"), {"fields": TIMESTAMP_FIELDS}),
    )

    def has_delete_permission(
        self, request: HttpRequest, obj: object | None = None
    ) -> bool:
        return False


class SpaceAdminForm(TranslatedFieldsFormMixin, SpaceLockForm):
    """Room form-the name in 3 languages,saved under the room lock"""

    translated_fields = ("name",)


@admin.register(Building)
class BuildingAdmin(CatalogAdmin):
    """Building list with name search"""


@admin.register(SpaceType)
class SpaceTypeAdmin(CatalogAdmin):
    """Room types list with name search"""


@admin.register(Equipment)
class EquipmentAdmin(CatalogAdmin):
    """Equipment list,search is needed for the inline autocomplete"""


class SpaceEquipmentFormSet(BaseInlineFormSet):
    def delete_existing(
        self,
        obj: SpaceEquipment,
        commit: bool = True,
    ) -> None:
        """Remove the link physically so equipment can be added again."""
        if commit:
            SpaceEquipment.objects.filter(pk=obj.pk).delete()


class SpaceEquipmentInline(TabularInline):
    """Edit room equipment on the room page"""

    model = SpaceEquipment
    formset = SpaceEquipmentFormSet
    extra = 0
    fields = ("equipment",)
    autocomplete_fields = ("equipment",)


@admin.register(Space)
class SpaceAdmin(ModelAdmin):
    """Search,filters,autocomplete and equipment inline in rooms"""

    form = SpaceAdminForm
    list_display = (
        "number",
        localized_name,
        "building",
        "space_type",
        "floor",
        "capacity",
        "is_active",
        "equipment_list",
    )
    list_display_links = ("number", localized_name)
    list_filter = ("building", "space_type", "is_active", "equipment")
    search_fields = ("name", "name_ru", "name_kk", "number")
    autocomplete_fields = ("building", "space_type")
    readonly_fields = TIMESTAMP_FIELDS
    list_select_related = ("building", "space_type")
    inlines = (
        SpaceEquipmentInline,
        OpeningHoursInline,
    )
    fieldsets = (
        (_("Location"), {"fields": ("building", "number", "floor")}),
        (
            _("Room"),
            {
                "fields": (
                    "name",
                    "name_ru",
                    "name_kk",
                    "space_type",
                    "capacity",
                    "is_active",
                )
            },
        ),
        (_("Dates"), {"fields": TIMESTAMP_FIELDS}),
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet[Space]:
        return super().get_queryset(request).prefetch_related("equipment")

    @admin.display(description=_("Equipment"))
    def equipment_list(self, obj: Space) -> str:
        return ", ".join(str(item) for item in obj.equipment.all()) or "-"

    def has_delete_permission(
        self, request: HttpRequest, obj: Space | None = None
    ) -> bool:
        return False
