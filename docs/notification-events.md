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
- Celery Beat checks for due deliveries every 5 minutes.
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

## Manual notice

POST `/api/v1/notifications/` as staff with add permission. Use a real
booking ID and the user ID of its applicant.

```json
{
  "booking": 42,
  "recipient": 7,
  "message_translations": {
    "en": "We received your booking request.",
    "ru": "Мы получили вашу заявку на бронирование.",
    "kk": "Брондау туралы өтінішіңізді алдық."
  }
}
```

## DEL-03 handoff

- The model adds `message_ru`, `message_kk`, `event_key` (unique when set),
  `delivery_state`, `attempt_count`, `next_attempt_at`, `claimed_until` and
  `sent_at`.
- The worker moves `pending` to `sending` with a five-minute claim. Success
  sets `sent` and `sent_at`. A `failed` row can retry if it has a
  `next_attempt_at` value. Beat also checks expired claims. Old rows in
  `not_requested` stay in the inbox.
- If mail is accepted and the worker stops before saving `sent`, a retry
  can send the same email again.
- Delivery fields are for staff Admin. Inbox responses have the localized
  `message` and `is_read`. PATCH can change `is_read`. DELETE archives the
  notice and hides it from the inbox and digest.

See [local acceptance output](ntf-06-evidence.txt) for the language and worker checks.
