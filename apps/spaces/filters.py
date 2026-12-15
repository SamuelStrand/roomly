from typing import Any

from django.db.models import QuerySet

from apps.spaces.models import Space


def filter_rooms(
    queryset: QuerySet[Space],
    values: dict[str, Any],
    with_inactive: bool,
) -> QuerySet[Space]:
    """
    Apply the validated room filters from SpaceFilterSerializer.

    is_active is applied only when the account may see inactive rooms.
    The room list and the inventory export use the same rules.
    """
    if "building" in values:
        queryset = queryset.filter(building_id=values["building"])
    if "space_type" in values:
        queryset = queryset.filter(space_type_id=values["space_type"])
    if "min_capacity" in values:
        queryset = queryset.filter(capacity__gte=values["min_capacity"])
    if "equipment" in values:
        queryset = queryset.filter(equipment_links__equipment_id=values["equipment"])
    if "is_active" in values and with_inactive:
        queryset = queryset.filter(is_active=values["is_active"])
    return queryset
