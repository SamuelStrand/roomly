# Roomly API contract

## URLs

- All api urls start with `/api/v1/` and ends with `/`.
- Register new ViewSets in `apps/api/urls.py` with basename.
- Each app has own views and serializers.

## JSON

- Use JSON and snake_case field names
- PATCH changes only given fields

## Auth

- SessionAuthentication and IsAuthenticated by default.
  -Each app checks its own permissions

## Methods and statuses

| Method | Success status |
| ------ | -------------- |
| GET    | 200            |
| POST   | 201            |
| PATCH  | 200            |
| DELETE | 204            |

## Pagination

- Use PageNumberPagination with 20 items per page.
- Use `?page=2` for next page
- Keep order stable.

## Errors

| Status | Reason              |
| ------ | ------------------- |
| 400    | Invalid data        |
| 403    | Not authrnticated   |
| 404    | Not found           |
| 405    | Method not allowed  |
| 409    | Conflict            |
| 429    | Too many requests   |
| 500    | Unexpected error    |
| 503    | Service unavailable |

Field errors use lists. General validation errors use `non_field_errors`.

Errors stay the same for en, ru and kk.
Unexpected errors must stay in django logs.

## Middleware ordering

1. SessionMiddleware
2. CommonMiddleware
3. CsrfViewMiddleware
4. AuthenticationMiddleware

## API example

- GET `api/v1/example/?page=2`
- POST `api/v1/example/?validate`

Use admin session and csrf token for post

Run tests:

```bash
python manage.py test apps.api
```

or

```bash
python3 manage.py test apps.api
```
