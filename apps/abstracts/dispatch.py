import logging
from collections.abc import Iterable

from celery.app.task import Task
from django.db import transaction

logger = logging.getLogger(__name__)


def enqueue_on_commit(
    task: Task, *, event_id: str, args: Iterable[object] = (), using: str | None = None
) -> None:
    """Publish args after commit. Pass the event key in args if the task needs it.

    The event_id is used for logging.
    """
    task_args = tuple(args)

    def publish() -> None:
        try:
            result = task.delay(*task_args)
        # Log any task error so the next callback can run.
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "event=task_enqueue_failed task=%s event_id=%s error_type=%s",
                task.name,
                event_id,
                type(exc).__name__,
            )
        else:
            logger.info(
                "event=task_enqueued task=%s event_id=%s task_id=%s",
                task.name,
                event_id,
                result.id,
            )

    transaction.on_commit(publish, using=using, robust=True)
