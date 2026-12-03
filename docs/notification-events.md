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
- Celery beat checs for due deliveries every 5 minutes.
- Each retry task selects up to 100 notifications.
- New notifications have a grace period of 1 min.
