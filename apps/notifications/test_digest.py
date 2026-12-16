from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.core import mail
from django.test import TestCase, override_settings

from apps.api.rate_limit import get_client
from apps.bookings.test_api import BookingApiFixture
from apps.notifications.models import Notification
from apps.notifications.tasks import (
    DIGEST_CLAIM_TTL,
    FINISH_DIGEST_CLAIM,
    deliver_notification_email,
    send_unread_digest,
)
from apps.users.models import CustomUser


@override_settings(ROOMLY_EMAIL_ENABLED=True)
class DigestTests(BookingApiFixture, TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.notice = Notification.objects.create(
            recipient=self.owner, booking=self.stored(), message="Digest"
        )
        self.redis = get_client(settings.REDIS_CACHE_URL)
        self.task_id = uuid4().hex
        self.key = self.key_for(self.owner, self.task_id)

    def key_for(self, user: CustomUser, task_id: str) -> str:
        key = f"{settings.REDIS_KEY_PREFIX}:digest:{user.pk}:{task_id}"
        self.addCleanup(self.redis.delete, key)
        return key

    def send(self, user: CustomUser, task_id: str) -> str:
        return send_unread_digest.apply(
            args=[user.pk], task_id=task_id, throw=True
        ).get()

    def test_duplicate_and_independent_deliveries(self) -> None:
        self.assertEqual(self.send(self.owner, self.task_id), "sent")
        self.assertEqual(self.redis.get(self.key), b"sent")
        self.assertIn(
            self.redis.ttl(self.key), (DIGEST_CLAIM_TTL, DIGEST_CLAIM_TTL - 1)
        )
        self.assertEqual(self.send(self.owner, self.task_id), "duplicate")
        other_id = uuid4().hex
        self.key_for(self.owner, other_id)
        self.key_for(self.other, self.task_id)
        Notification.objects.create(
            recipient=self.other,
            booking=self.stored(12, user=self.other),
            message="Other",
        )
        self.assertEqual(self.send(self.owner, other_id), "sent")
        self.assertEqual(self.send(self.other, self.task_id), "sent")
        self.assertEqual(
            [m.to for m in mail.outbox],
            [[self.owner.email], [self.owner.email], [self.other.email]],
        )

    def test_running_claim_and_expiry(self) -> None:
        self.redis.set(self.key, "running:new", ex=60)
        self.assertEqual(self.send(self.owner, self.task_id), "running")
        for ttl in (0, DIGEST_CLAIM_TTL):
            self.assertEqual(
                self.redis.eval(FINISH_DIGEST_CLAIM, 1, self.key, "running:old", ttl), 0
            )
        self.assertEqual(self.redis.get(self.key), b"running:new")
        self.redis.expire(self.key, 0)
        self.assertEqual(self.send(self.owner, self.task_id), "sent")
        self.assertEqual(len(mail.outbox), 1)

    def test_open_failure_releases_claim(self) -> None:
        with patch("apps.notifications.tasks.get_connection") as connection:
            connection.return_value.open.side_effect = OSError
            with self.assertRaises(OSError):
                self.send(self.owner, self.task_id)
        self.assertIsNone(self.redis.get(self.key))
        self.assertEqual(self.send(self.owner, self.task_id), "sent")

    def test_notification_retry(self) -> None:
        self.notice.delivery_state = Notification.DeliveryState.PENDING
        self.notice.save()
        with patch("apps.notifications.tasks.get_connection") as connection:
            connection.return_value.open.side_effect = OSError
            self.assertEqual(deliver_notification_email(self.notice.pk), "retryable")
        self.assertEqual(deliver_notification_email(self.notice.pk), "skipped")
        Notification.objects.filter(pk=self.notice.pk).update(
            next_attempt_at=self.notice.created_at
        )
        self.assertEqual(deliver_notification_email(self.notice.pk), "sent")
        self.assertEqual(len(mail.outbox), 1)
