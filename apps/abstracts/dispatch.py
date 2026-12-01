import logging

from django.db import transaction
from kombu.exceptions import OperationalError

logger = logging.getLogger(__name__)


def enqueue_on_commit(task, *, event_id: str, args=(), using=None) -> None:
    """Publish JSON scalar arguments after the given database commits."""
    task_args = tuple(args)

    def publish() -> None:
        try:
            result = task.delay(*task_args)
        except OperationalError as exc:
            logger.error(
                "event=task_enqueue_failed task=%s event_id=%s error_type=%s",
                task.name, event_id, type(exc).__name__,
            )
        else:
            logger.info(
                "event=task_enqueued task=%s event_id=%s task_id=%s",
                task.name, event_id, result.id,
            )

    transaction.on_commit(publish, using=using)