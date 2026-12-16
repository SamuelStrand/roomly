# Deploy Roomly with Docker Compose

Caddy serves the React app, Django API, and Django Admin on one HTTPS origin.
The production Compose file builds the frontend and Django assets and runs
Django, Celery worker and Beat, PostgreSQL, and Redis.

## Build and start on a server

Install Docker Engine with the Compose plugin. Point the domain's DNS records
at the server and allow inbound TCP ports 80 and 443. Clone or copy the project
to the server and run the commands below from the repository root.

```sh
cp deploy/.env.example .env.prod
```

Set `ROOMLY_DOMAIN` in `.env.prod` to the hostname without a scheme, path, or
port. Set `ROOMLY_SECRET_KEY` and `ROOMLY_POSTGRES_PASSWORD` to different random
values generated with `openssl rand -hex 32`. Keep `.env.prod` on the server.

```sh
docker compose --env-file .env.prod -f compose.prod.yaml up -d --build
docker compose --env-file .env.prod -f compose.prod.yaml ps -a
docker compose --env-file .env.prod -f compose.prod.yaml exec web python manage.py createsuperuser
```

The `migrate` service exits with code `0` after applying migrations. Django
and Celery start after it succeeds. Open `https://<your-domain>/` for the site
and `https://<your-domain>/admin/` for Django Admin once Caddy obtains its
certificate.

To build the images separately, run the `build` command.

```sh
docker compose --env-file .env.prod -f compose.prod.yaml build
```

## Use an existing Nginx Proxy Manager instance

Set `ROOMLY_PROXY_NETWORK` to the Docker network shared with Nginx Proxy Manager
and `ROOMLY_NPM_ADDRESS` to the proxy container's IP on that network.

```sh
docker inspect --format '{{(index .NetworkSettings.Networks "proxy").IPAddress}}' npm
docker compose --env-file .env.prod -f compose.prod.yaml -f deploy/compose.npm.yaml up -d
```

Build or load the Roomly images before starting this deployment. In Nginx
Proxy Manager, point the domain at `http://roomly-ingress:8080` and enable HTTPS
for the host. The override puts Caddy on the shared proxy network and sets CPU
and memory limits for a small demonstration.

## Enable production email through Resend

1. Add `roomly.emilkalimullin.com` in [Resend Domains](https://resend.com/domains).
   Copy the sending DNS records shown by Resend into the `emilkalimullin.com`
   zone. Set the sending CNAME records to DNS only and wait for Resend to verify
   the domain. Follow the
   [Resend guide for Cloudflare](https://resend.com/docs/guides/dns/cloudflare).
2. Create a [Resend API key](https://resend.com/api-keys) with Sending access
   limited to `roomly.emilkalimullin.com`. Set `ROOMLY_RESEND_API_KEY` in the
   server's `.env.prod`. The default sender is
   `Roomly <noreply@roomly.emilkalimullin.com>`. Set `ROOMLY_EMAIL_FROM` to use
   another address on a domain verified by Resend and allowed by the key.
3. Rebuild and recreate the stack using the same Compose files as the existing
   deployment. Celery sends via `smtp.resend.com` on TCP port `2465` with TLS.

After setting the key, run the following command with your own email address to
check delivery from the Celery worker container. Include `-f deploy/compose.npm.yaml`
after `-f compose.prod.yaml` if you use the Nginx Proxy Manager override.

```sh
docker compose --env-file .env.prod -f compose.prod.yaml exec worker python manage.py sendtestemail you@example.com
```

Check your inbox and [Resend Emails](https://resend.com/emails). The key enables
account emails, booking notifications, notification digests, and timetable
emails. With an empty key, Roomly uses the on-site inbox for booking notices.

## Operate the deployment

Use `up -d --build` again after updating the source. Compose keeps PostgreSQL,
Redis, the Beat schedule, and Caddy's certificates on named volumes. Back up
PostgreSQL and verify a restore before opening real access. Keep one Beat
instance per deployment.

```sh
docker compose --env-file .env.prod -f compose.prod.yaml logs --tail=100 migrate web worker beat caddy
docker compose --env-file .env.prod -f compose.prod.yaml exec web python manage.py check --deploy
```

HSTS is scoped to the Roomly hostname. Django may report optional warnings
for HSTS subdomains and browser preloading.

## Check the pilot workflow

Create named student and moderator accounts in Django Admin. Moderators need
staff access and the booking permissions for their duties. Enter verified
rooms and opening hours before accepting campus reservations.

- Confirm sign-in over HTTPS, Secure session and CSRF cookies, and the
  student's lack of access to moderation.
- Submit overlapping requests on PostgreSQL. Exactly one should succeed.
- Approve a request as moderator. Check the booking status and inbox
  notification in the student's browser. With Resend configured, check the
  student's email for the booking notice as well.
- Verify the Celery worker, Beat, and CSV export.
