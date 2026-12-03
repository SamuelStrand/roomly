#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
celery_bin="$PWD/.venv/bin/celery"

case "${1:-}" in
    worker)
        exec "$celery_bin" -A settings:celery_app worker --loglevel=INFO --concurrency=2
        ;;
    beat)
        beat_state="${ROOMLY_BEAT_STATE:-$PWD/celerybeat-schedule}"
        exec flock -n -F -E 73 "${ROOMLY_BEAT_LOCK:-${beat_state}.lock}" \
            "$celery_bin" -A settings:celery_app beat --loglevel=INFO \
            --schedule "$beat_state"
        ;;
    *)
        echo "Usage: bash scripts/celery-dev.sh {worker|beat}" >&2
        exit 2
        ;;
esac
