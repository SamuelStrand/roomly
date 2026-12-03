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

## Unread Notifications

- GET `/notifications/unread-count/` returns the unread count.
- POST `/notifications/mark-all-read/` marks unread notifications as read.
- Both actions work only with the current user's notifications.

## Email Digest

- POST `/notifications/digest/` requests an email digest.
- Each user can make 2 requests per minute.
- A successful request returns 202 and a request ID.
- The email contains up to 20 unread notifications.
- The email uses the user's preferred language.
- If the inbox is empty, no email is sent.
- Sending a digest does not change the read state.
