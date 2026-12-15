# Roomly API contract

## URLs

- All API URLs start with `/api/v1/` and end with `/`.
- Register new viewsets in `apps/api/urls.py` with a basename.
- Each app has its own views and serializers.

## JSON

- Use JSON and snake_case field names.
- PATCH changes only the given fields.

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

- Use PageNumberPagination with 20 items per page.
- Use `?page=2` for the second page.
- Keep order stable.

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

- GET `/api/v1/example/?page=2` returns the second page with status 200.
- POST `/api/v1/example/validate/` checks a JSON body such as `{"number": 1}`
  and returns the checked data with status 200.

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
{"rejection_reason_translations": {"en": "Busy", "ru": "Занято", "kk": "Бос емес"}}
```

Wrong actor: 403 (404 if the booking is not visible). Wrong current status:
400 `forbidden_transition`. Early `complete`: 400 `not_ended`. The stored
booking does not change on an error.

### Availability

`GET /api/v1/bookings/availability/?space=1&start=2026-12-10T10:00:00%2B05:00&end=2026-12-10T11:00:00%2B05:00`

```json
{"available": false, "reasons": ["overlap"]}
```

Invalid parameters return 400. The answer is a preview: creating a booking
checks again under the room lock. No other applicant's data is returned.

### Create quota

`POST /api/v1/bookings/` allows 10 requests per minute per account. Over the
limit: 429 `throttled` with `Retry-After`; wait that many seconds before
retrying. Reading is not limited.
