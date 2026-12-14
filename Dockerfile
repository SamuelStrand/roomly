# syntax=docker/dockerfile:1

FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS python-base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt requirements-deploy.txt ./
RUN python -m pip install --no-cache-dir -r requirements-deploy.txt

FROM python-base AS django-build
RUN apt-get update \
    && apt-get install -y --no-install-recommends gettext \
    && rm -rf /var/lib/apt/lists/*
COPY manage.py ./
COPY settings/ settings/
COPY apps/ apps/
COPY locale/ locale/
# These settings only generate assets and translations inside the build stage.
ENV ROOMLY_ENV_ID=local ROOMLY_SECRET_KEY=compile-assets-only
RUN python manage.py compilemessages \
    && python manage.py collectstatic --noinput

FROM caddy:2.11.9-alpine AS proxy
WORKDIR /srv
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=frontend-build /build/frontend/dist/ frontend/dist/
COPY --from=django-build /app/staticfiles/ staticfiles/

FROM python-base AS app
RUN groupadd --system roomly \
    && useradd --system --gid roomly roomly \
    && install -d -m 0750 -o roomly -g roomly /run/roomly /var/lib/roomly
COPY --from=django-build /app/manage.py ./
COPY --from=django-build /app/settings/ settings/
COPY --from=django-build /app/apps/ apps/
COPY --from=django-build /app/locale/ locale/
USER roomly
CMD ["waitress-serve", "--unix-socket=/run/roomly/django.sock", "--unix-socket-perms=660", "--trusted-proxy=localhost", "--trusted-proxy-headers=x-forwarded-for x-forwarded-proto", "settings.wsgi:application"]
