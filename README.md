# Roomly

Roomly is a university room and coworking reservation system built with Django.
It helps staff manage rooms, weekly availability, booking requests, and
notifications for students and teachers.

Roomly has five domain applications, a Django Admin interface powered by
Unfold, and a React client for student bookings and staff moderation.
See the [frontend setup](frontend/README.md) and the
[Docker deployment guide](deploy/README.md).

## Features

- Custom users with email login, university roles, and permission-based access.
- Room catalog with buildings, room types, capacity, and equipment.
- Weekly opening hours and one-off periods of unavailability.
- Booking validation for overlapping intervals, closed hours, and inactive rooms
  or applicants.
- Approval, rejection, cancellation, and manual completion of bookings.
- Manually created notification records with recipient validation and read status.
- Unfold Admin with light and dark themes, search, filters, autocomplete, and
  equipment and schedule inlines.

## Technology

| Component | Version / configuration |
| --- | --- |
| Python | 3.12 |
| Django | 5.2.18 |
| Django Unfold | 0.108.0 |
| python-decouple | 3.8 |
| PostgreSQL driver | psycopg[binary] 3.3.6 |
| Redis client | redis 8.2.0 |
| Celery | celery[redis] 5.7.0 |
| Local database | SQLite by default, PostgreSQL optional |
| Production database configuration | PostgreSQL |
| Local services | PostgreSQL and Redis with Docker Compose |
| Time zone | Asia/Qyzylorda, with `USE_TZ=True` |

Runtime dependencies are pinned in [requirements.txt](requirements.txt).


## Project structure

~~~text
roomly/
|-- apps/
|   |-- abstracts/
|   |-- users/
|   |-- spaces/
|   |-- bookings/
|   |-- schedules/
|   `-- notifications/
|-- settings/
|   |-- base.py
|   |-- conf.py
|   |-- env/
|   |   |-- local.py
|   |   `-- prod.py
|   |-- urls.py
|   |-- wsgi.py
|   `-- asgi.py
|-- docs/
|-- .env.example
|-- compose.yaml
|-- manage.py
|-- requirements.txt
`-- README.md
~~~

Each domain application contains its models, Admin configuration, and committed
migrations. The configuration layout follows the
[instructor's project structure](https://github.com/MaratulyTemirbolat/crm-django/tree/8b221654ecdbc444b8d5bb9322a28261a89ed4a5).

## Getting started

The commands below use Windows PowerShell and Python 3.12. They run the virtual
environment's Python directly, so activating the environment is optional.

### 1. Clone and install

Clone the `dev` branch containing the midterm implementation:

~~~powershell
git clone --branch dev https://github.com/SamuelStrand/roomly.git
cd roomly
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item -LiteralPath .env.example -Destination .env
~~~

If you already have a `.env` file, skip the copy command. Add any missing settings
you need from `.env.example` and keep your existing values and secret key.

On macOS or Linux, create the environment with `python3.12 -m venv .venv`,
copy the template with `cp .env.example .env`, and use `.venv/bin/python`
instead of `.\.venv\Scripts\python.exe` in the following commands.

### 2. Configure the local environment

For a new `.env`, generate a Django secret key:

~~~powershell
.\.venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
~~~

Then open `.env` and set:

~~~dotenv
ROOMLY_ENV_ID=local
ROOMLY_SECRET_KEY='paste-your-generated-secret-key-here'
~~~

Keep the generated key in single quotes. PostgreSQL variables are used in
`prod` and when local PostgreSQL is enabled.

### 3. Create the database and administrator

~~~powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
~~~

The superuser command asks for an email address, full name, and password.
The repository includes initial migrations for all five domain applications;
a normal installation uses `migrate`. To fill the admin and prepare the included
Postman collection, run:

~~~powershell
.\.venv\Scripts\python.exe manage.py seed_demo
~~~

This creates sample rooms, opening hours, a blocked period, bookings, a
notification, four login-ready demo accounts, and 18 additional student
profiles for the Postman pagination examples. The command is repeatable and
keeps unrelated users; it refreshes the four reserved demo accounts and their
passwords. Demo login credentials are printed after it completes. Use these
accounts with `docs/roomly.postman_collection.json`.

### 4. Start the development server

~~~powershell
.\.venv\Scripts\python.exe manage.py runserver
~~~

Open [http://127.0.0.1:8000/admin/](http://127.0.0.1:8000/admin/) and sign in
with the superuser's email and password. The project interface is under
`/admin/`; no homepage is configured at `/`.

## Environment configuration

[settings/base.py](settings/base.py) contains shared Django and Unfold settings.
[settings/conf.py](settings/conf.py) reads configuration through python-decouple.
CLI, WSGI, and ASGI select `settings.env.<ENV_ID>` consistently.

| Variable | Required in | Purpose |
| --- | --- | --- |
| `ROOMLY_ENV_ID` | local, prod | Select `local` or `prod` |
| `ROOMLY_SECRET_KEY` | local, prod | Django secret key |
| `ROOMLY_ALLOWED_HOSTS` | prod | Comma-separated explicit host names |
| `ROOMLY_USE_POSTGRES` | Optional in local | Use PostgreSQL when set to `true` |
| `ROOMLY_POSTGRES_DB` | PostgreSQL | Database name |
| `ROOMLY_POSTGRES_USER` | PostgreSQL | Database user |
| `ROOMLY_POSTGRES_PASSWORD` | PostgreSQL | Database password |
| `ROOMLY_POSTGRES_HOST` | PostgreSQL | Database host |
| `ROOMLY_POSTGRES_PORT` | PostgreSQL | Database port |
| `ROOMLY_REDIS_HOST` | Optional | Redis host (default `127.0.0.1`) |
| `ROOMLY_REDIS_PORT` | Optional | Redis port (default `6379`) |
| `ROOMLY_REDIS_CACHE_URL` | Optional | Override the cache URL |
| `ROOMLY_RATE_REDIS_URL` | Optional | Override the rate counter URL |
| `ROOMLY_CELERY_BROKER_URL` | Optional | Override the Celery broker URL |
| `ROOMLY_REDIS_KEY_PREFIX` | Optional | Base key prefix (default `roomly:<env>`) |
| `ROOMLY_REDIS_SOCKET_TIMEOUT` | Optional | Cache and broker socket and connect timeout (default 2 seconds) |

Process environment variables take precedence over `.env`. The `.env` file,
virtual environments, and local SQLite database are excluded from Git.

- `local` uses SQLite at `db.sqlite3` by default, with `DEBUG=True` and localhost hosts.
- `prod` uses an existing PostgreSQL database, with `DEBUG=False` and explicit allowed hosts.

The Redis URLs use the configured host and port with database 0 for cache,
1 for rate counters, and 2 for the Celery broker. Their key prefixes add
`:cache`, `:rate`, and `:broker:` to the base prefix. The default cache TTL is
300 seconds.

Planned cache TTLs are one hour for user language preferences and ten minutes
for the room catalog. The planned room usage summary also needs a bounded TTL.

### Local PostgreSQL and Redis

Set the service ports and a local database password in `.env`. Start the services:

~~~powershell
docker compose up -d
~~~

Set `ROOMLY_USE_POSTGRES=true` in `.env` and run the checks below:

~~~powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py shell -c "from django.db import connection; connection.ensure_connection(); assert connection.vendor == 'postgresql'; print(connection.vendor)"
docker compose exec redis redis-cli ping
~~~

Redis should return `PONG`. Check that Django can write and read a cache key
and that it expires:

~~~powershell
.\.venv\Scripts\python.exe manage.py shell -c "from time import sleep; from uuid import uuid4; from django.core.cache import cache; key = uuid4().hex; cache.set(key, 'ok', 2); assert cache.get(key) == 'ok'; sleep(3); assert cache.get(key) is None; print('Cache key expired')"
~~~

For disposable environments, use different Compose project names (`-p`),
environment files (`--env-file`), and ports. Pass the matching service settings
to Django through the process environment.

## Worker and Beat on Linux

Follow [Local PostgreSQL and Redis](#local-postgresql-and-redis) first.
Use the same local settings for Django, the worker, and Beat. On Linux, use
`.venv/bin/python` for Django commands. The Beat script needs `flock`.

Open two terminals in the project folder. Run one command in each:

~~~bash
bash scripts/celery-dev.sh worker
bash scripts/celery-dev.sh beat
~~~

Run only one Beat per broker queue, even across checkouts or hosts. On the
same host, use the same absolute `ROOMLY_BEAT_LOCK` path for checkouts sharing
a queue. The file lock is local to that host. For isolated queues, set a
different `ROOMLY_BEAT_STATE` path for each environment. The lock defaults to
that path with `.lock` appended, and `ROOMLY_BEAT_LOCK` overrides it.
The worker prints local email in its terminal.

Check the worker from a third terminal:

~~~bash
.venv/bin/celery -A settings:celery_app inspect ping
.venv/bin/celery -A settings:celery_app inspect registered
~~~

Linux smoke test (Ubuntu/WSL, 2026-12-02): Redis returned `PONG` and the worker
connected to Redis, returned `pong`, and discovered a temporary test task.
Beat used `Asia/Qyzylorda` and logged `Scheduler: Sending due task smoke-test`.
The worker received `record_id=42` and `event_key=beat-smoke:42`. A second Beat
using the same lock exited with code `73`.

### Add a task

- Put the task in your app's `tasks.py`.
- For a task that follows a database write and takes an event key, call
  `enqueue_on_commit(task, event_id=event_key, args=(record_id, event_key))`.
  `event_id` is used for logging. The task receives the values in `args`.
  If you write to a different database, pass the same `using` value.
- To enable a registered periodic task, add its slot to `ACTIVE_BEAT_SLOTS`
  in `settings/beat.py` and restart Beat.

### Clearing expired sessions

The `purge-expired-sessions` slot runs daily at 02:00 in `Asia/Qyzylorda`.
It uses Django's database session cleanup and logs `expired_sessions_purged`
after each run. Sessions that are still valid keep their expiry times.

### Completing ended bookings

Beat runs `apps.bookings.tasks.complete_ended_bookings` every five minutes
(the `complete-ended-bookings` slot). It moves approved, not archived bookings
whose end time has passed to `completed`, rechecking each row under the room
lock. The worker logs `selected`, `updated` and `skipped`; a skipped row was
changed meanwhile and is checked again on the next run. Running it twice is safe.

### Booking notices

Submitting, approving, rejecting and cancelling a booking (API or Admin, also
cancellation through DELETE) queues a notice after commit. The task writes one
`Notification` through `record_notification()` with the text in English, Russian
and Kazakh. Event keys:
`booking-submitted:<id>`, `booking-approved:<id>`, `booking-rejected:<id>`,
`booking-cancelled:<id>`. `Notification.event_key` is unique, so a repeated task
adds nothing. Database errors are retried three times with backoff up to 30 s.

If the web log shows `task_enqueue_failed` with `event_id=booking-approved:12`,
the booking is saved but the notice is not queued. When Redis is back, check the
booking and send the same event again (`approved` and `12` come from the key):

~~~bash
python manage.py shell -c "from apps.bookings.models import Booking; from apps.bookings.services import queue_notice; queue_notice(Booking.objects.get(pk=12), 'approved')"
~~~


- Retry only errors that may go away. Start with up to three retries. Use backoff up to 30 seconds and jitter, a small random wait.
- If the log shows `task_enqueue_failed`, find the event by its ID. Check that
  the database save worked and the task still needs to run. When Redis is back,
  send the same task with the same arguments, for example
  `task.delay(record_id, event_key)`. Check the worker log.
- A task can run twice. Make sure a second run is safe.

## Users and permissions

`CustomUser` inherits from `AbstractBaseUser`, `PermissionsMixin`, and
`AbstractBaseModel`. It uses email as its login identifier and stores full name,
phone, identity number, and a university role.

Available roles are Student, Teacher, Headman, and Moderator. A role is a profile
attribute: access to Admin is controlled separately by `is_active`, `is_staff`,
groups, and permissions.

Superusers manage accounts, passwords, groups, and authorization. Authorized
moderators can view user profiles; password and permission fields are hidden,
and user changes remain restricted to superusers.

### Set up a moderator

Sign in as a superuser:

1. Open **Groups** and create a group named **Moderators**.
2. Assign the permissions listed below.
3. Create or edit the moderator in **Users**.
4. Set the role to **Moderator**, enable **Active** and **Staff**, and add the
   account to **Moderators**. Leave **Superuser** disabled.
5. Set a password and sign in with that account to verify its access.

| Models | Moderator permissions |
| --- | --- |
| CustomUser | View only |
| Building, SpaceType, Equipment, Space, SpaceEquipment | View, add, change |
| Booking | View, add, change |
| OpeningHours, BlockedPeriod | View, add, change |
| Notification | View, add, change; includes marking records as read |
| Groups and authorization | No management permissions |

Moderator delete permissions are omitted. Superusers can remove one-off
blocked periods. User passwords can be changed from the user's Admin card;
ordinary profile edits preserve the existing password hash.

## Using Roomly Admin

Use **All applications** in the sidebar to find the domain models.

### Prepare the catalog and schedule

1. Add a **Building**, **Space type**, and one or more **Equipment** items.
2. Create a **Space** with a room number, floor, capacity, and active status.
3. Add equipment through its inline on the Space page.
4. Add **Opening hours** through the Space inline or the standalone model page.
5. Add a **Blocked period** when the room is unavailable for maintenance or
   another event.

Room numbers are unique within a building, capacity must be positive, and the
same equipment item can be linked to a room only once.

### Create and review a booking

1. Create the applicant in **Users** as a Student, Teacher, or Headman.
2. In **Bookings**, select the applicant and room, enter a purpose, and choose
   a future start and end time within the room's opening hours.
3. Save the request. Its initial status is **Pending**.
4. Open the request to approve, reject, or cancel it. Rejection requires a reason.
5. After an approved booking ends, set it to **Completed** manually.

The Admin records the reviewing user and review time when a booking is approved
or rejected. Applicant changes are prohibited after creation; room, purpose,
and interval can be changed only while the booking is pending.

### Create a notification

Open **Notifications**, select a booking and its applicant as the recipient,
enter a message, and save. New notifications are unread. Existing message text
and relations are read-only; staff with change permission can edit read status
or use **Mark selected unread notification as read**.

Notifications can be created manually in Admin. Booking changes also create
them automatically, see [Booking notices](#booking-notices). No email is sent.

## Booking and schedule rules

| Current status | Allowed next statuses |
| --- | --- |
| `pending` | `approved`, `rejected`, `cancelled` |
| `approved` | `cancelled`, `completed` |
| `rejected`, `cancelled`, `completed` | No further transitions |

- Pending and approved bookings reserve their time intervals.
- Identical, partially overlapping, and nested intervals are rejected.
  Back-to-back bookings are allowed, and an edited booking excludes itself.
- An overlap exists when `existing.start_time < new.end_time` and
  `existing.end_time > new.start_time`.
- Start must be before end. New and rescheduled requests require active
  applicants and rooms and must start in the future. Approval must also occur
  before the start.
- A booking must fit inside a single opening interval on one local date.
  Weekdays use `0=Monday` through `6=Sunday`; a missing schedule means closed.
- One-off blocked periods prevent overlapping bookings.
- Schedule changes cannot invalidate upcoming or ongoing pending/approved
  bookings.
- Rejection and cancellation free the interval. Completion is available only
  after an approved booking ends.

Validation is implemented in model `clean()` methods and is called by Admin
forms. Django's ordinary `save()` does not call `full_clean()`: when creating or
editing rooms, bookings or schedules from code or the shell, use
`save_with_locks()` (see below). For other records, call `full_clean()` before
`save()`.

## Write protocol

Booking writes and schedule edits take the same locks, defined in
[apps/spaces/locking.py](apps/spaces/locking.py): the affected `Space` rows in
ascending primary key order, then the row being written. Validation runs after
the locks are held. An instance that was changed since it was read is rejected
with the `stale` code.

| Operation | Rooms locked |
| --- | --- |
| Booking create, edit, status change | Old and new room |
| Blocked period create, change | Old and new room |
| Opening hours create, change, including the Space page inline | The room |
| Room edit and deactivation | The room |

Outside the protocol: blocked period deletion (it only frees time), room
creation, room deletion (disabled in Admin), soft `delete()` (availability
ignores `deleted_at`), applicant deactivation, catalog records and
notifications. `QuerySet.update()` takes none of these locks and leaves
`updated_at` unchanged, so do not use it for the operations in the table.

Admin forms use `SpaceLockForm`; the locks last until Admin's transaction ends
and errors appear in the form. Other code calls `save_with_locks(instance)`.

An API handler builds or updates the instance and saves it with the helper
instead of `serializer.save()`. `api_exception_handler` already turns the
Django `ValidationError`, including `stale`, into a 400 response.

~~~python
def perform_create(self, serializer):
    booking = Booking(user=self.request.user, **serializer.validated_data)
    save_with_locks(booking)
    serializer.instance = booking

def perform_update(self, serializer):
    booking = serializer.instance
    for field, value in serializer.validated_data.items():
        setattr(booking, field, value)
    save_with_locks(booking)  # A move locks the old and the new room.
~~~

A periodic job saves one record per transaction. Do not wrap the loop in
`atomic()`: room locks would then be taken out of order.

~~~python
for booking in Booking.objects.filter(
    status=Booking.Status.APPROVED,
    end_time__lte=timezone.now(),
):
    booking.status = Booking.Status.COMPLETED
    try:
        save_with_locks(booking)
    except ValidationError:
        continue  # Changed meanwhile or invalid; check it on the next run.
~~~

### SQLite and PostgreSQL

SQLite ignores `select_for_update()`, so the protocol gives no concurrency
guarantee there. Use PostgreSQL wherever writes can happen in parallel. The
concurrent tests are skipped on SQLite; run them with `ROOMLY_USE_POSTGRES=true`
and the PostgreSQL settings:

~~~bash
python manage.py test apps.bookings
~~~

Verified with PostgreSQL 16.13 and `ROOMLY_USE_POSTGRES=true`.
`python manage.py check` reported no issues, and `python manage.py migrate`
applied all migrations on a fresh database.
`python manage.py test apps.bookings` passed all 18 tests, including all 10
concurrency tests, with zero skips.

## Timestamps and deletion

All ten concrete domain models inherit `created_at`, `updated_at`, and nullable
`deleted_at` from `AbstractBaseModel`.

Calling `instance.delete()` marks the record by setting only `deleted_at`.
It retains the row, primary key, activity flag, and update timestamp. Marked
rows remain visible to normal queries and retain their unique values.
`QuerySet.delete()` performs physical deletion and applies relation policies
such as PROTECT, CASCADE, and SET_NULL.

Admin uses explicit policies for each workflow:

| Records | Admin behavior |
| --- | --- |
| Users | Superuser-only **Mark selected users as deleted** action; disable **Active** to prevent login |
| Buildings, room types, equipment, rooms | Standard deletion disabled; rooms can be deactivated |
| Room-equipment links | Removing an inline link physically deletes the association |
| Bookings | Deletion disabled; cancel or reject to release time |
| Opening hours | Deletion disabled, including inlines |
| Blocked periods | Single and bulk deletion physically remove selected blocks and release their intervals |
| Notifications | Deletion disabled; records can be marked read |

Marking a user as deleted does not deactivate the account. Marking an active
booking does not cancel it or release its interval.

## Database diagram

![Roomly domain ER diagram](docs/roomly_erd.png)

The diagram covers the ten domain models. Django's built-in authentication,
session, content type, and Admin log tables are omitted for readability.

## Translations

Roomly supports English (`en`, default), Russian (`ru`) and Kazakh (`kk`).
Each app keeps its own catalog in `apps/<app>/locale/`. See
[docs/i18n.md](docs/i18n.md) for the rules and the translated data contract.

Install GNU gettext (`winget install --id mlocati.GetText -e` on Windows,
`brew install gettext` on macOS, `sudo apt install gettext` on Linux).
Compile the catalogs after cloning and after every `.po` change:

~~~powershell
.\.venv\Scripts\python.exe manage.py compilemessages --ignore .venv --ignore venv
~~~

After adding translatable strings, update the catalogs and fill in the new
RU and KK entries:

~~~powershell
.\.venv\Scripts\python.exe manage.py makemessages --locale ru --locale kk --add-location file --no-obsolete --ignore .venv --ignore venv
~~~

## Development checks

Run from the project root:

~~~powershell
.\.venv\Scripts\python.exe manage.py compilemessages --ignore .venv --ignore venv
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe manage.py test
~~~

Compile the catalogs before the tests: without the `.mo` files the RU and KK
tests get English messages and fail. The rate limit tests need Redis.

When changing a model, generate and commit the corresponding migration:

~~~powershell
.\.venv\Scripts\python.exe manage.py makemigrations
.\.venv\Scripts\python.exe manage.py migrate
~~~
