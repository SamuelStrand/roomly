# Deploy Roomly to a private staging host

Caddy serves the React build and Django Admin assets on the same HTTPS origin
as the API. The existing Compose services can provide PostgreSQL and Redis.

## Prepare the release

From the repository root, with the project virtual environment activated:

```sh
python -m pip install -r requirements-deploy.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

Use a separate database and Redis configuration for staging. Set
`ROOMLY_ENV_ID=prod`, a unique `ROOMLY_SECRET_KEY`, and
`ROOMLY_ALLOWED_HOSTS` to the hostname without scheme or port. Configure the
PostgreSQL and Redis settings using the [example file](../.env.example).

```sh
python manage.py check --deploy
python manage.py migrate --noinput
python manage.py compilemessages --ignore .venv
python manage.py collectstatic --noinput
python manage.py createsuperuser
```

Translation compilation requires GNU gettext. Create named student and
moderator accounts in Django Admin. Moderators need staff access and the
booking permissions for their duties. Enter verified rooms and opening hours
before accepting campus reservations.

HSTS is scoped to the Roomly host. Django reports optional warnings for HSTS
subdomains and browser preloading. Enable those only after confirming the
domain's HTTPS policy.

## Start the services

From the repository root, run each command as its own service with the same
Django environment:

```sh
waitress-serve --listen=127.0.0.1:8000 --trusted-proxy=127.0.0.1 --trusted-proxy-headers="x-forwarded-for x-forwarded-proto" settings.wsgi:application
celery -A settings:celery_app worker --loglevel=INFO
celery -A settings:celery_app beat --loglevel=INFO
```

Keep Django, PostgreSQL and Redis on private addresses. With this Waitress
command, leave `ROOMLY_RATE_TRUSTED_PROXIES` empty. Waitress derives the client
address from the header set by Caddy. Run one Beat per broker queue and keep
its state in a persistent writable location.

Set `ROOMLY_SITE_ADDRESS` in Caddy's environment to the HTTPS hostname. Use
`ROOMLY_UPSTREAM` if Waitress listens on a different loopback port.

```sh
caddy validate --config deploy/Caddyfile --adapter caddyfile
caddy run --config deploy/Caddyfile --adapter caddyfile
```

Use a trusted TLS certificate and restrict staging access to the intended
testers. Back up PostgreSQL and verify a restore before opening real access.

## Check the pilot workflow

- Confirm sign-in over HTTPS, Secure session and CSRF cookies, and the
  student's lack of access to moderation.
- Submit overlapping requests on PostgreSQL. Exactly one should succeed.
- Approve a request as moderator. Check the booking status and inbox
  notification in the student's browser.
- Verify the Celery worker, Beat, and CSV export.

Production uses the on-site inbox. Email delivery is disabled in production
settings pending SMTP configuration.
