import logging
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import uuid4

from django.core.cache import cache
from django.utils import timezone, translation
from redis.exceptions import RedisError

from apps.schedules.models import BlockedPeriod, OpeningHours

logger = logging.getLogger(__name__)

TIMETABLE_TTL = 300


def generation_key(space_id: int) -> str:
    """Build the cache key used to track a room timetable generation."""
    return f"schedules:timetable:generation:{space_id}"


def current_generation(space_id: int) -> str | None:
    """Retrieve or initialize the current cache generation for a room."""
    key = generation_key(space_id)
    generation = cache.get(key)

    if generation is None:
        cache.add(key, uuid4().hex, timeout=None)
        generation = cache.get(key)

    return generation


def build_timetable(space_id: int, start: date, days: int) -> dict[str, Any]:
    """Build a timetable containing opening hours and blocked periods."""
    first = timezone.make_aware(datetime.combine(start, time.min))
    last = first + timedelta(days=days)

    hours = {row.weekday: row for row in OpeningHours.objects.filter(space_id=space_id)}

    blocks = list(
        BlockedPeriod.objects.filter(
            space_id=space_id,
            start_time__lt=last,
            end_time__gt=first,
        )
        .order_by("start_time", "pk")
        .values_list("start_time", "end_time")
    )

    result = []

    for offset in range(days):
        day_start = first + timedelta(days=offset)
        day_end = day_start + timedelta(days=1)
        weekday = OpeningHours.Weekday(day_start.weekday())
        row = hours.get(weekday.value)

        opening = None

        if row:
            opening = {
                "opens_at": row.opens_at.isoformat(),
                "closes_at": row.closes_at.isoformat(),
            }

        blocked = []

        for start_time, end_time in blocks:
            if start_time < day_end and end_time > day_start:
                blocked.append(
                    {
                        "start_time": timezone.localtime(
                            max(start_time, day_start)
                        ).isoformat(),
                        "end_time": timezone.localtime(
                            min(end_time, day_end)
                        ).isoformat(),
                    }
                )

        result.append(
            {
                "date": day_start.date().isoformat(),
                "weekday": weekday.value,
                "weekday_label": str(weekday.label),
                "opening": opening,
                "blocked_periods": blocked,
            }
        )

    return {"space": space_id, "days": result}


def get_timetable(
    space_id: int, start: date, days: int, expected_generation: str | None = None
) -> dict[str, Any] | None:
    """Retrieve a cached timetable or build and cache a fresh one."""
    key = None

    try:
        generation = current_generation(space_id)

        if expected_generation is not None and expected_generation != generation:
            return None

        if generation is not None:
            key = (
                f"schedules:timetable:{space_id}:{start.isoformat()}:{days}:"
                f"{generation}:{translation.get_language()}"
            )

            cached = cache.get(key)

            if cached is not None:
                return cached

    except RedisError:
        logger.warning(
            "Could not read timetable cache for room %s",
            space_id,
        )

        if expected_generation is not None:
            return None

        key = None

    result = build_timetable(space_id, start, days)

    if key is not None:
        try:
            cache.set(key, result, timeout=TIMETABLE_TTL)
        except RedisError:
            logger.warning(
                "Could not write timetable cache for room %s",
                space_id,
            )

    return result
