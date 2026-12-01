#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
celery_bin="$PWD/.venv/bin/celery"

case "${1:-}" in
    worker)
        exec "$celery_bin" -A settings:celery_app worker --loglevel=INFO --concurrency=2
        ;;
    beat)
        exec flock -n -F -E 73 "$PWD/.venv/roomly-beat.lock" \
            "$celery_bin" -A settings:celery_app beat --loglevel=INFO \
            --schedule "${ROOMLY_BEAT_STATE:-$PWD/celerybeat-schedule}"
        ;;
    *)
        echo "Usage: bash scripts/celery-dev.sh {worker|beat}" >&2
        exit 2
        ;;
esac