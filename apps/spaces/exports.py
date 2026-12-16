import csv
import io
from typing import Any
from uuid import uuid4

from django.core.cache import cache
from django.utils.translation import gettext as _
from django.utils.translation import pgettext

from apps.abstracts.translations import get_translated_value
from apps.spaces.filters import filter_rooms
from apps.spaces.models import Space

EXPORT_TTL = 60 * 15
EXPORT_MAX_ROWS = 1000
UNSAFE_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

STATUS_QUEUED = "queued"
STATUS_READY = "ready"
STATUS_FAILED = "failed"


def export_key(job_id: str) -> str:
    """Redis key of one export job."""
    return f"spaces:export:{job_id}"


def create_export(owner_id: int, filters: dict[str, Any], language: str) -> str:
    """Save a new queued job for 15 minutes and return its id."""
    job_id: str = uuid4().hex
    job: dict[str, Any] = {
        "owner": owner_id,
        "status": STATUS_QUEUED,
        "filters": filters,
        "language": language,
    }
    cache.set(export_key(job_id), job, timeout=EXPORT_TTL)
    return job_id


def get_export(job_id: str) -> dict[str, Any] | None:
    """Return the job, or None when it never existed or has expired."""
    return cache.get(export_key(job_id))


def update_export(job_id: str, job: dict[str, Any], **changes: Any) -> None:
    """Save a new status. The job is kept 15 more minutes for the download."""
    cache.set(export_key(job_id), {**job, **changes}, timeout=EXPORT_TTL)


def delete_export(job_id: str) -> None:
    """Remove a job that could not be queued."""
    cache.delete(export_key(job_id))


def safe_cell(value: str) -> str:
    """Stop Excel from running text as a formula (CSV injection)."""
    if value.startswith(UNSAFE_PREFIXES):
        return f"'{value}"
    return value


def build_inventory_csv(filters: dict[str, Any]) -> str:
    """
    Room inventory CSV in the active language.

    Only room data: no contacts and no bookings. At most EXPORT_MAX_ROWS rows.
    """
    rooms = filter_rooms(
        queryset=Space.objects.select_related("building", "space_type")
        .prefetch_related("equipment")
        .order_by("building__name", "number", "pk"),
        values=filters,
        with_inactive=True,
    )[:EXPORT_MAX_ROWS]

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        (
            _("Building"),
            _("Number"),
            _("Name"),
            _("Type"),
            _("Floor"),
            _("Capacity"),
            pgettext("room export", "Active"),
            _("Equipment"),
        )
    )
    for room in rooms:
        equipment = ", ".join(
            get_translated_value(instance=item, field_name="name")
            for item in room.equipment.all()
        )
        writer.writerow(
            (
                safe_cell(
                    get_translated_value(instance=room.building, field_name="name")
                ),
                safe_cell(room.number),
                safe_cell(get_translated_value(instance=room, field_name="name")),
                safe_cell(
                    get_translated_value(instance=room.space_type, field_name="name")
                ),
                room.floor,
                room.capacity,
                _("Yes") if room.is_active else _("No"),
                safe_cell(equipment),
            )
        )
    # The BOM lets Excel open Russian and Kazakh text correctly.
    return "﻿" + buffer.getvalue()
