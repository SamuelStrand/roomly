# Notification Events

- Use `record_notification()` to create notifications.
- The recipient comes from the booking.
- Messages must be in English, Russian and Kazakh.
- Each event has a unique key to avoid duplicates.
- New notifications have the `pending` state.
- Old notifications have the `not_requested` state.
- Emails are sent using Celery after database commit.
- Email delivery has a maximum of 3 attempts.
- Sent notifications are not sent again.
- Temporary errors have a retry delay of 5 minutes.

Automatic retries with Celery Beat will be added in NTF-04.
