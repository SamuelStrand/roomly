# Roomly API contract

## URLs

- All API URLs start with `/api/v1/` and end with `/`.
- Register new viewsets in `apps/api/urls.py` with a basename.
- Each app has its own views and serializers.

## JSON

- Use JSON and snake_case field names.
- PATCH changes only the given fields.

### Read, write and list filters

The table is the proposed Final contract for the five app owners. Entries marked
“planned” are handoffs, so check the named card before publishing client examples.
All paths in the table are relative to `/api/v1/`. List controls `page` and
`page_size` are shared.

| Model / collection                  | Write input                                                                                                                 | Read output                                                                                                                                                                                          | List filters                                                                                                                      | App owner          |
| ----------------------------------- | --------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- | ------------------ |
| CustomUser / `users/`               | `UserCreateSerializer` (password is write-only), `UserEditSerializer` for self and `AdminUserEditSerializer` for superusers | `UserProfileSerializer` for self/superuser; limited directory list uses `UserLookupSerializer` (`id`, `full_name`)                                                                                   | `search` on visible names; `role` and `is_active` for superusers only (proposed parameter names, confirm with Emil in FIN-USR-03) | Emil Kalimullin    |
| Building / `buildings/`             | `name_translations`                                                                                                         | `id`, localized `name`                                                                                                                                                                               | `name` in the displayed language (planned, FIN-SPC-01)                                                                            | Arailym Kabykenova |
| SpaceType / `space-types/`          | `name_translations`                                                                                                         | `id`, localized `name`                                                                                                                                                                               | `name` in the displayed language (planned, FIN-SPC-01)                                                                            | Arailym Kabykenova |
| Equipment / `equipment/`            | `name_translations`                                                                                                         | `id`, localized `name`                                                                                                                                                                               | `name` in the displayed language (planned, FIN-SPC-01)                                                                            | Arailym Kabykenova |
| Space / `spaces/`                   | `building`, `space_type`, `name_translations`, `number`, `floor`, `capacity`, `is_active`                                   | `id`, FK IDs, localized names, `number`, `floor`, `capacity`, `is_active`, equipment summary                                                                                                         | `building`, `space_type`, `min_capacity`, `equipment`; `is_active` for staff with room view rights                                | Arailym Kabykenova |
| SpaceEquipment / `space-equipment/` | `space`, `equipment`                                                                                                        | `id`, `space`, `equipment`                                                                                                                                                                           | `space`, `equipment` (planned, FIN-SPC-02)                                                                                        | Arailym Kabykenova |
| OpeningHours / `opening-hours/`     | `OpeningHoursWriteSerializer`: `space`, `weekday`, `opens_at`, `closes_at`                                                  | `OpeningHoursReadSerializer`: `id`, input fields and localized `weekday_label`                                                                                                                       | `space`, `weekday`                                                                                                                | Danaya Aliyeva     |
| BlockedPeriod / `blocked-periods/`  | `BlockedPeriodWriteSerializer`: `space`, offset-aware `start_time` and `end_time`, `reason_translations`                    | `BlockedPeriodReadSerializer`: `id`, `space`, timestamps and localized `reason`                                                                                                                      | `space`, local calendar `date`                                                                                                    | Danaya Aliyeva     |
| Booking / `bookings/`               | `space`, `start_time`, `end_time`, `purpose_translations`; applicant, status and review fields are assigned by the server   | `id`, `user`, `space`, `purpose`, `start_time`, `end_time`, `status`, `rejection_reason`, `reviewed_by`, `reviewed_at`, `created_at`, `updated_at`; localized `status_display` planned in FIN-BKG-01 | `space`, `status` (planned, FIN-BKG-01)                                                                                           | Kuanysh Tilenshi   |
| Notification / `notifications/`     | Authorized create: `booking`, `recipient`, `message_translations`; PATCH: only `is_read`                                    | `id`, `booking`, `recipient`, localized `message`, `is_read`, `created_at`                                                                                                                           | `is_read=true` or `is_read=false` (planned, FIN-NTF-01)                                                                           | Yerassyl Babayev   |

Use a write serializer for create and update, with `partial=True` for PATCH.
Validate with `is_valid(raise_exception=True)`, then save through the existing
domain service or `perform_create` / `perform_update`. Keep locks, model
validation, and post-commit behavior in their current domain. Pass the saved
instance to the read serializer with `context=self.get_serializer_context()`.
Return its `.data` with 201 for create or 200 for update. Keep routes and
existing read keys. Do not return passwords, password confirmation or
`*_translations` inputs.

Example with an English session and no existing hours for room 42 on Monday.
The first JSON is the POST body and the second is the 201 response.

```http
POST /api/v1/opening-hours/
Content-Type: application/json

{"space":42,"weekday":0,"opens_at":"09:00:00","closes_at":"18:00:00"}

201 Created
{"id":7,"space":42,"weekday":0,"weekday_label":"Monday",
 "opens_at":"09:00:00","closes_at":"18:00:00"}
```

A list first applies permissions and queryset visibility, then validates and
applies the resource filters, then uses stable ordering with a unique key, and
finally counts and paginates the filtered rows. For example,
`GET /api/v1/opening-hours/?space=42&weekday=0&page_size=1` uses
`(space_id, weekday, pk)` and returns `count`, `next`, `previous` and `results`.
Keep summaries, timetable responses and downloads in their existing formats.

```http
GET /api/v1/example/?page=99
404 Not Found
{"errors":{"detail":{"code":"not_found","message":"Invalid page."}}}

POST /api/v1/example/validate/
Content-Type: application/json

{"number":0}

400 Bad Request
{"errors":{"number":[{"code":"min_value",
 "message":"Ensure this value is greater than or equal to 1."}]}}

GET /api/v1/opening-hours/
403 Forbidden
{"errors":{"detail":{"code":"permission_denied",
 "message":"You do not have permission to access this schedule."}}}
```

The 403 sample is for a signed-in English student without schedule rights.
A missing or hidden resource returns the same 404 shape.

## Auth

- Use SessionAuthentication and IsAuthenticated by default.
- Each app checks its own permissions.

POST `/api/v1/auth/register/` accepts `email`, `full_name`, `password`, and
`password_confirmation` from a guest. Obtain a CSRF token from
`/api/v1/auth/csrf/` first and send it with the request. The endpoint creates
a student account, starts a session, and returns the refreshed `csrf_token`
with status 201. Registration allows five attempts per minute per IP.

GET `/api/v1/users/me/capabilities/` returns `administrator`, the caller's
staff campus permission codes in `permissions`, and `email_enabled` for
navigation. The API actions check permissions independently.

## Methods and statuses

| Method | Success status   |
| ------ | ---------------- |
| GET    | 200              |
| POST   | 201 for creation |
| PATCH  | 200              |
| DELETE | 204              |

## Pagination

- The default size is 20 items per page. Use `?page=2&page_size=5` to request another size.
- A positive size over 100 is capped at 100. A missian or invalid size uses 20.
- The answer contains `count`, `next`, `previous` and `results`.
- Sort by a stable key before counting and paging the visible, filtered rows.

## Errors

| Status | Reason                                |
| ------ | ------------------------------------- |
| 400    | Invalid data                          |
| 403    | Authentication or permission required |
| 404    | Not found                             |
| 405    | Method not allowed                    |
| 409    | Conflict                              |
| 429    | Too many requests                     |
| 500    | Unexpected error                      |
| 503    | Service unavailable                   |

Handled API errors use an `errors` object with separate `code` and `message`
fields for each error. Field errors use lists. General validation errors use
`non_field_errors`.

Error codes stay the same across languages. Messages can be translated.
Django logs unexpected errors.

## Rate limiting

`rate_limit(scope, limit, per, bucket)` from `apps/api/rate_limit.py`.

- `scope`: `ip`, `user` (login required), `user_or_ip`.
- `per`: `second` or `minute`. `bucket` names a separate counter.
- Put it on the view method, below `@action`, so DRF authentication runs first.
- Over the quota: 429 with `Retry-After`. Redis failure: 503.
- `X-Forwarded-For` is read only from `ROOMLY_RATE_TRUSTED_PROXIES`.

Integrations (owner, card): login — Emil, USR-02; CSRF — Emil, USR-02;
booking-create — Kuanysh, BKG-02; digest — Yerassyl, NTF-05.

## Middleware ordering

1. SessionMiddleware
2. CommonMiddleware
3. CsrfViewMiddleware
4. AuthenticationMiddleware
5. PreferredLanguageMiddleware

Signed-in requests use the language saved on the account. Anonymous requests
use a supported `Accept-Language` preference and fall back to English (`en`).
The response reports the selected language in `Content-Language`.

## API example

- GET `/api/v1/example/?page=2` returns the second page with status 200 using `ExampleReadSerializer`.
- GET `/api/v1/example/?number=2&page_size=1` returns one matching record with `count: 1`.
- Invalid `number` values, such as `0` or `abc`, return a 400 field error.
- POST `/api/v1/example/validate/` validates a JSON body such as `{"number": 1}` using `ExampleInputSerializer` and returns the validated data through `ExampleReadSerializer` with status 200.
- GET `/api/v1/opening-hours/999999/` returns 404 for authorized staff if the resource does not exist. The error code remains `not_found`, while the message depends on the selected language:
  - EN: Resource not found.
  - RU: Ресурс не найден.
  - KK: Ресурс табылмады.

Sign in through the admin to get a session. Send the CSRF token in the
`X-CSRFToken` header for the POST request.

Run tests:

```bash
python manage.py test apps.api
```

## Bookings

`/api/v1/bookings/` and `/api/v1/bookings/{id}/`: GET, POST, PATCH, DELETE.

- A signed-in account sees and changes its own bookings. Staff with
  `view_booking` see all of them; staff with `change_booking` also manage them.
  Someone else's booking returns 404. A visible booking you may not change
  returns 403.
- The server sets `user`, `status` (`pending`), `reviewed_by` and `reviewed_at`.
- Only a pending booking can be edited (`details_locked` otherwise).
- DELETE archives the booking and cancels it if it is pending or approved.
  After the start only a manager may do that (`cancel_after_start`, 403).
  Archived bookings are hidden from the API and kept in the database.
- Rule errors return 400 with a stable code: `time_order`, `start_in_past`,
  `multi_day`, `closed_hours`, `blocked`, `overlap`, `inactive_space`,
  `inactive_user`, `details_locked`, `stale`.

```http
POST /api/v1/bookings/
{"space": 1,
 "purpose_translations": {"en": "Study", "ru": "Учёба", "kk": "Оқу"},
 "start_time": "2026-12-10T10:00:00+05:00",
 "end_time": "2026-12-10T11:00:00+05:00"}

201 {"id": 5, "user": 2, "space": 1, "purpose": "Study", "status": "pending",
     "rejection_reason": "", "reviewed_by": null, "reviewed_at": null, ...}
```

### Actions

`POST /api/v1/bookings/{id}/{action}/` returns the booking with status 200.

| Action   | From              | Who                                      |
| -------- | ----------------- | ---------------------------------------- |
| approve  | pending           | staff with `change_booking`              |
| reject   | pending           | staff with `change_booking`              |
| cancel   | pending, approved | owner before the start; manager any time |
| complete | approved, ended   | staff with `change_booking`              |

`reject` needs the reason in three languages:

```json
{
  "rejection_reason_translations": {
    "en": "Busy",
    "ru": "Занято",
    "kk": "Бос емес"
  }
}
```

Wrong actor: 403 (404 if the booking is not visible). Wrong current status:
400 `forbidden_transition`. Early `complete`: 400 `not_ended`. The stored
booking does not change on an error.

### Availability

`GET /api/v1/bookings/availability/?space=1&start=2026-12-10T10:00:00%2B05:00&end=2026-12-10T11:00:00%2B05:00`

```json
{ "available": false, "reasons": ["overlap"] }
```

Invalid parameters return 400. The answer is a preview: creating a booking
checks again under the room lock. No other applicant's data is returned.

### Create quota

`POST /api/v1/bookings/` allows 10 requests per minute per account. Over the
limit: 429 `throttled` with `Retry-After`; wait that many seconds before
retrying. Reading is not limited.
