#!/bin/sh
# Container entrypoint: migrate the database, then serve the API.
# RUN_MIGRATIONS=0 skips the migration step (for example when a separate release job already ran it).
# A failed migration stops the container, so a broken release is never marked healthy.
set -e
if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
  echo "Applying database migrations..."
  python -m alembic upgrade head
fi
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
