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

## Booking events

Contract between bookings (producer) and notifications (consumer), FIN-BKG-04.

Both tasks, `create_booking_receipt` and `create_booking_decision_notice`, take
`(booking_id, event_key, snapshot)` and are published after commit. A write that
fails or rolls back publishes nothing.

| Event | Task | `event_key` | `snapshot.status` |
| --- | --- | --- | --- |
| request created | receipt | `booking-submitted:<booking_id>` | `pending` |
| approved | decision | `booking-approved:<booking_id>` | `approved` |
| rejected | decision | `booking-rejected:<booking_id>` | `rejected` |
| cancelled, also by DELETE | decision | `booking-cancelled:<booking_id>` | `cancelled` |

Completion sends nothing.

| `snapshot` key | Type | Value |
| --- | --- | --- |
| `status` | string | machine status, never translated |
| `room_number` | string | room number at event time, e.g. `"461"` |
| `room_names` | object | `en`, `ru`, `kk`: number + name at event time, e.g. `"461 Зертхана"` |
| `room` | string | `str(space)` at event time; fallback for older workers |
| `start`, `end` | string | ISO 8601 with offset |
| `purpose` | object | `en`, `ru`, `kk`; an empty translation is filled with the English text |
| `rejection_reason` | object | `en`, `ru`, `kk`; meaningful only when `status` is `rejected`, ignore it otherwise |

Rules for the consumer:

- Build the text from the snapshot only. The room or the booking may have changed
  by the time the job runs.
- Jobs queued by older releases may have no `room_number`, or no `room_number`
  and no `room_names`. Use `room_names[language]` if present, otherwise `room`.
- Ignore unknown keys: new ones can be added. Existing keys keep their name and type.
- `event_key` is stable. Running a job again with the same key reuses the stored
  notification and sends no second email.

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
