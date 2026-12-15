from unittest.mock import Mock

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TransactionTestCase
from kombu.exceptions import EncodeError, OperationalError

from apps.abstracts.dispatch import enqueue_on_commit


class EnqueueOnCommitTests(TransactionTestCase):
    """Test task dispatch behavior around database transactions."""
    
    def test_committed_task_receives_event_key(self) -> None:
        """Publish the task with its arguments after the transaction commits."""
        
        task = Mock()
        event_key = "booking-created:42"

        with transaction.atomic():
            enqueue_on_commit(task, event_id=event_key, args=(42, event_key))
            task.delay.assert_not_called()

        task.delay.assert_called_once_with(42, event_key)

    def test_rollback_does_not_publish_task(self) -> None:
        """Do not publish the task when the transaction rolls back."""
        
        task = Mock()

        with transaction.atomic():
            enqueue_on_commit(task, event_id="booking-created:42")
            transaction.set_rollback(True)

        task.delay.assert_not_called()

    def test_publish_failure_is_logged_and_later_callback_runs(self) -> None:
        """Log task publish failures and continue running later commit callbacks."""
        
        user_model = get_user_model()
        for error in (EncodeError, TypeError, OperationalError):
            with self.subTest(error=error.__name__):
                task = Mock()
                task.name = "example_task"
                task.delay.side_effect = error("publish failed")
                next_callback = Mock()
                event_key = f"user-created:{error.__name__}"

                with self.assertLogs("apps.abstracts.dispatch", level="ERROR") as logs:
                    with transaction.atomic():
                        user = user_model.objects.create_user(
                            email=f"{error.__name__}@example.test",
                            full_name="Test User",
                        )
                        enqueue_on_commit(
                            task, event_id=event_key, args=(user.pk, event_key)
                        )
                        transaction.on_commit(next_callback)

                self.assertTrue(user_model.objects.filter(pk=user.pk).exists())
                next_callback.assert_called_once_with()
                self.assertIn("event=task_enqueue_failed", logs.output[0])
                self.assertIn(f"event_id={event_key}", logs.output[0])
