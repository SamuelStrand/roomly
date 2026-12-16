# FIN-BKG-02: archive permissions (short design)

## Intent

Today staff with `change_booking` alone can DELETE someone else's booking, both
terminal and active (reproduced: 204 in both cases), and a manager can cancel or
archive their own booking after it has started. Adopt the Endterm archive rule.

## Rules

| Booking | DELETE needs |
| --- | --- |
| own, any actor | customer rules: terminal always, active only before the start |
| foreign, terminal | staff + visible (`view_booking` or `change_booking`) + `delete_booking` |
| foreign, active | the above + `change_booking` |
| foreign, not visible | 404 |

- `cancel`: owner before the start; manager at any time on a foreign booking.
- **Manager-owned requests:** cancel and DELETE follow customer rules, with no
  after-start exemption. `approve`, `reject`, `complete` stay gated only by
  `change_booking`, so a manager may approve their own request.

## Goals / non-goals / anti-goals

- Goals: the table above in API and service, the same cancel rule in Admin,
  contract and tests aligned, DoD matrix produced from a test run.
- Non-goals: frontend (it will keep showing Archive to change-only reviewers and
  Cancel on a reviewer's own started booking; both will get 403 - report it),
  enabling Admin delete, a no-self-approval rule.
- Anti-goal: a hidden booking answering 403 instead of 404.

## Constraints

- Work in the current `feat/fin-bkg` tree on top of the uncommitted 05/04/01
  work. No commits, no branch switching, no changes to that work.
- DRF + existing helpers only; no new modules besides tests.

## Approaches

1. **Picked:** rule in one service function `check_can_archive(booking, user)`,
   called by `archive_booking` and by `has_object_permission` for `destroy`;
   narrow the exemption in `check_can_cancel` to
   `is_manager(user) and booking.user_id != user.pk`. One source for API and service.
2. Rule only in the permission class. Shorter, but `archive_booking` stays open
   to any other caller, and the card asks for the service to be aligned.
3. Restrict DELETE only and keep manager cancel-any-time on own bookings. Less
   churn, but contradicts "apply customer rules to employees booking for
   themselves" and leaves the same after-start effect open through cancel.

## How

- `permissions.py`: `has_permission` requires authenticated and `is_active`; for
  `MANAGER_ACTIONS` by a non-manager it looks the pk up in `view.get_queryset()`
  with DRF's `get_object_or_404` (hidden or malformed -> 404), then returns False
  (visible -> 403). `has_object_permission` keeps the manager check, and for
  `destroy` delegates to the service rule.
- `services.py`: `check_can_archive` raises DRF `PermissionDenied` for a foreign
  booking without the required rights, then `check_can_cancel`.
- Admin: bind the request user to the form in `get_form`; in the form, a change
  from a saved active status to `cancelled` that `check_can_cancel` refuses
  becomes an error on `status` (DRF's exception must not escape as a 500).
  Delete stays disabled, so Admin has no archive path.
- `docs/api-contract.md`: DELETE bullet, cancel row, own-booking sentence.

## Checks

One new test module over the real API: matrix of owner, unrelated student,
view-only, change-only, view+delete, authorized staff; manager-owned rows; a
denied DELETE compared with a full row snapshot; active archive queues exactly
one `cancelled` notice and a repeat DELETE is 404; Admin refusal is a form error.
Existing manager-DELETE expectations move to an account with `delete_booking`.
