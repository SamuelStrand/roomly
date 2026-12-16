import logging

from celery import shared_task
from django.utils import translation

from apps.abstracts.translations import get_language_codes
from apps.spaces.catalog import get_catalog
from apps.spaces.exports import (
    STATUS_FAILED,
    STATUS_QUEUED,
    STATUS_READY,
    build_inventory_csv,
    get_export,
    update_export,
)
from apps.spaces.permissions import can_see_inactive_rooms
from apps.spaces.usage import build_usage_summary, save_usage_summary
from apps.users.models import CustomUser

logger = logging.getLogger(__name__)


@shared_task
def refresh_catalog_cache(generation: str) -> None:
    """
    Fill the catalog cache in every language for this generation.

    A newer change creates a newer generation, so an old task does nothing.
    """
    for language in get_language_codes():
        with translation.override(language):
            if get_catalog(expected_generation=generation) is None:
                return


@shared_task
def export_room_inventory(job_id: str) -> None:
    """
    Build the room inventory CSV of one export job.

    The requester is checked again: the account may be blocked or lose the
    permission after the request. An expired job is skipped.
    """
    job = get_export(job_id)
    if job is None or job["status"] != STATUS_QUEUED:
        return

    user = CustomUser.objects.filter(pk=job["owner"], is_active=True).first()
    if user is None or not can_see_inactive_rooms(user):
        update_export(job_id, job, status=STATUS_FAILED, error="forbidden")
        return

    try:
        with translation.override(job["language"]):
            content = build_inventory_csv(job["filters"])
    except Exception:
        logger.exception("Room export failed job_id=%s", job_id)
        update_export(job_id, job, status=STATUS_FAILED, error="export_failed")
        return

    update_export(job_id, job, status=STATUS_READY, content=content)
    logger.info("Room export ready job_id=%s", job_id)


@shared_task
def build_room_usage_summary() -> dict[str, int]:
    """
    Daily Beat task: booking counts per room for the last seven days.

    The snapshot replaces the previous one in Redis.
    """
    summary = build_usage_summary()
    save_usage_summary(summary)
    result = {"rooms": len(summary["rooms"]), "bookings": summary["total_bookings"]}
    logger.info(
        "event=room_usage_summary start=%s end=%s rooms=%d bookings=%d",
        summary["window"]["start"],
        summary["window"]["end"],
        result["rooms"],
        result["bookings"],
    )
    return result
