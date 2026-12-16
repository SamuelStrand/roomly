from typing import Any

from django.contrib import admin
from django.contrib.admin.widgets import AutocompleteSelect, RelatedFieldWidgetWrapper
from django.db.models import ForeignKey, QuerySet
from django.forms import Field, ModelForm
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
    search_fields = (
        "name__name_contains",
        "name_ru__name_contains",
        "name_kk__name_contains",
    )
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


class EquipmentAutocomplete(AutocompleteSelect):
    selected_equipment: Equipment | None = None

    def optgroups(
        self, name: str, value: list[str], attr: dict[str, Any] | None = None
    ) -> list[tuple[str | None, list[dict[str, Any]], int]]:
        equipment = self.selected_equipment
        if equipment is not None and value == [str(equipment.pk)]:
            label = self.choices.field.label_from_instance(equipment)
            option = self.create_option(name, equipment.pk, label, True, 0)
            return [(None, [option], 0)]
        # Look up the new option if the submitted value changed.
        return super().optgroups(name, value, attr)


class SpaceEquipmentFormSet(BaseInlineFormSet):
    def add_fields(self, form: ModelForm, index: int | None) -> None:
        super().add_fields(form, index)
        if form.instance.pk and "equipment" in form.fields:
            widget = form.fields["equipment"].widget
            if isinstance(widget, RelatedFieldWidgetWrapper):
                widget = widget.widget
            if isinstance(widget, EquipmentAutocomplete):
                widget.selected_equipment = form.instance.equipment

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

    def get_queryset(self, request: HttpRequest) -> QuerySet[SpaceEquipment]:
        return super().get_queryset(request).select_related("space", "equipment")

    def formfield_for_foreignkey(
        self, db_field: ForeignKey, request: HttpRequest, **kwargs: Any
    ) -> Field | None:
        if db_field.name == "equipment" and "widget" not in kwargs:
            kwargs["widget"] = EquipmentAutocomplete(
                db_field, self.admin_site, using=kwargs.get("using")
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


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
    search_fields = (
        "name__name_contains",
        "name_ru__name_contains",
        "name_kk__name_contains",
        "number",
    )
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
