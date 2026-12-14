# Roomly web app

Roomly is a React and Vite client for the Django room booking API. It uses
Django sessions, the account's language preference, and server-side permissions
for every workflow.

## Run locally

Use Node.js 22.12 or newer. Start Django and Redis following the
[project setup](../README.md). Run migrations, then load the showcase data into
your local database:

```sh
python manage.py migrate
python manage.py seed_showcase
python manage.py runserver
```

The seed command creates the KBTU building, three rooms, weekly hours, and two
accounts. It prints randomly generated passwords for new accounts. Existing
accounts and room details are kept on subsequent runs. If you need a fresh
password for an existing showcase account, use Django's `changepassword`.

Open another terminal and start the frontend:

```sh
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173 and sign in as `student@roomly.example` or
`moderator@roomly.example` with the corresponding password. Start the Celery
worker and Beat from the [local Celery instructions](../README.md#worker-and-beat-on-linux)
for notifications, emails, CSV exports, and periodic jobs.

Vite proxies `/api`, `/admin`, and `/static` to Django at
`http://127.0.0.1:8000`. For another local port or address, set
`ROOMLY_DJANGO_URL` in `frontend/.env.local` and restart Vite. Use the same
frontend hostname throughout a session.

## Walkthrough

1. Sign in as the student, open Independence Hall, and submit a request for an
   open future interval. Confirm it is pending in My bookings.
2. In another browser profile or a private window, sign in as the moderator
   and open Account → Campus management → Booking review. Approve the request.
3. Return to the student session. My bookings shows the new status. The
   worker adds the decision to Notifications.
4. As a moderator, open Inventory & usage. Request an export and download
   the CSV when the worker finishes.

The moderator's permissions are granted in Django. The account role itself
does not grant access. Account provisioning and archiving use an existing
Django superuser. Local Django prints outgoing email to the worker console.

## Build

Run `npm run build` in `frontend`. Vite writes the bundle to
`frontend/dist/`. Run `npm run preview` to try that bundle locally.
Follow the [Docker deployment guide](../deploy/README.md) to serve Roomly over HTTPS.

Booking times are entered and displayed in campus time (UTC+5). The UI
accepts English, Russian, and Kazakh text where the API requires translations.
The [API contract](../docs/api-contract.md) documents the response formats.

## Images and design

The translucent navigation, filter bar, and dialogs use backdrop blur,
saturation, and edge highlights. Reduced-motion and reduced-transparency
preferences are respected. [Apple Human Interface Guidelines for materials](https://developer.apple.com/design/human-interface-guidelines/materials)

The showcase uses real KBTU locations. Opening hours, bookings, and unconfirmed
room details are sample data for this student project.
[Photo and room credits](public/photo-credits.html)
