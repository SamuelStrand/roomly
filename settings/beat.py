from celery.schedules import crontab

BEAT_SLOTS = {
    "purge-expired-sessions": {
        "task": "apps.users.tasks.purge_expired_sessions",
        "schedule": crontab(hour=2, minute=0),
    },
    "build-room-usage-summary": {
        "task": "apps.spaces.tasks.build_room_usage_summary",
        "schedule": crontab(hour=7, minute=0),
    },
    "complete-ended-bookings": {
        "task": "apps.bookings.tasks.complete_ended_bookings",
        "schedule": crontab(minute="*/5"),
    },
    "audit-rooms-without-opening-hours": {
        "task": "apps.schedules.tasks.audit_rooms_without_opening_hours",
        "schedule": crontab(hour=8, minute=0),
    },
    "retry-pending-deliveries": {
        "task": "apps.notifications.tasks.retry_pending_deliveries",
        "schedule": crontab(minute="*/5"),
    },
}

ACTIVE_BEAT_SLOTS: tuple[str, ...] = (
    "purge-expired-sessions",
    "complete-ended-bookings",
    "retry-pending-deliveries",
    "audit-rooms-without-opening-hours",
    "build-room-usage-summary",
)

BEAT_SCHEDULE = {slot: BEAT_SLOTS[slot] for slot in ACTIVE_BEAT_SLOTS}
