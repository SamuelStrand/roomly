from celery import shared_task
from django.utils import timezone, translation

from apps.abstracts.translations import get_language_codes
from apps.schedules.timetable import get_timetable
from apps.spaces.models import Space


DEFAULT_TIMETABLE_DAYS = 7


@shared_task
def refresh_room_timetable(space_id, generation):
    """Prewarm the timetable cache for a room in every supported language."""
    if not Space.objects.filter(pk=space_id).exists():
        return

    start = timezone.localdate()

    for language in get_language_codes():
        with translation.override(language):
            get_timetable(
                space_id,
                start,
                DEFAULT_TIMETABLE_DAYS,
                expected_generation=generation,
            )