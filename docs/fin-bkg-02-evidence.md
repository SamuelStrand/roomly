# FIN-BKG-02 evidence

HTTP statuses asserted by `ArchivePermissionTest.test_matrix` in
`apps/bookings/test_archive_permissions.py`. The booking belongs to a student
(the owner) and has not started. All staff accounts have `is_staff`.

| Actor              | GET | approve | cancel | DELETE active | DELETE terminal |
| ------------------ | --- | ------- | ------ | ------------- | --------------- |
| owner              | 200 | 403     | 200    | 204           | 204             |
| unrelated student  | 404 | 404     | 404    | 404           | 404             |
| view-only          | 200 | 403     | 403    | 403           | 403             |
| change-only        | 200 | 200     | 200    | 403           | 403             |
| view + delete      | 200 | 403     | 403    | 403           | 204             |
| view+change+delete | 200 | 200     | 200    | 204           | 204             |
| delete-only        | 404 | 404     | 404    | 404           | 404             |

"Authorized staff" is `view+change+delete` for an active booking and
`view + delete` is enough for a terminal one.

## Manager-owned requests

An employee's own booking follows the customer rules for cancel and DELETE: no
`delete_booking` needed, and after the start both return 403
`cancel_after_start` (in Admin, a form error on `status`). `approve`, `reject`
and `complete` still need only `change_booking`, so a manager may approve their
own request.

- `test_manager_owned_started_follows_customer_rules`
- `test_manager_owned_upcoming`
- `test_admin_cancel_of_own_started_is_a_form_error`

## Denied operation, data unchanged

`test_denied_delete_changes_nothing`: a change-only moderator sends DELETE for
someone else's approved booking and for someone else's rejected booking. Both
return 403, no notice is queued, and the full row (`.values().get()`, including
`status`, `deleted_at` and `updated_at`) equals the snapshot taken before.

## Exactly once

`test_active_archive_cancels_once_and_hides`: the first DELETE returns 204,
queues one `booking-cancelled` notice and hides the row; the second returns 404
and queues nothing.

## Test run, 2026-12-16

- `manage.py test apps.bookings.test_archive_permissions`: 9/9 pass.
- `manage.py test`: 201 tests. Run locally without Redis, which leaves 48
  failures and errors. The same 48 fail on the code from before this change
  (35 in bookings, 13 in other apps): same test ids, and for the 35 in bookings
  also the same failure messages. Not run with Redis or on PostgreSQL.
