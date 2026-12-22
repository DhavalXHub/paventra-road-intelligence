#!/bin/sh
# Start script (run from backend/). Used by Render's native Python runtime and, through docker-entrypoint.sh, by the
# optional Docker image. Migrates the database, optionally load the synthetic demo data, then serve the API.
# RUN_MIGRATIONS=0 skips the migration step (for example when a separate release job already ran it).
# A failed migration stops the container, so a broken release is never marked healthy.
# SEED_PUBLIC_DEMO=1 loads the synthetic demo accounts and reports (app/seed_public_demo.py). It is for hosts whose disk
# is wiped on every restart (the free Render plan), so the site is never empty. A failed seed is logged, not fatal.
set -e

# On Render's native runtime the project folder is read-only at run time: keep the database and uploads in /tmp and serve the
# React build that scripts/render-build.sh produced. Explicit settings always win.
if [ "${RENDER:-}" = "true" ]; then
  mkdir -p /tmp/paventra/uploads
  : "${DATABASE_URL:=sqlite+aiosqlite:////tmp/paventra/paventra.db}"; export DATABASE_URL
  : "${UPLOAD_DIR:=/tmp/paventra/uploads}"; export UPLOAD_DIR
  : "${FRONTEND_DIST_DIR:=$(cd .. && pwd)/frontend/dist}"; export FRONTEND_DIST_DIR
fi

# Render tells the service its own public address; use it for CORS and links unless it was set explicitly.
if [ -n "${RENDER_EXTERNAL_URL:-}" ]; then
  : "${CORS_ORIGINS:=$RENDER_EXTERNAL_URL}"; export CORS_ORIGINS
  : "${PUBLIC_ORIGIN:=$RENDER_EXTERNAL_URL}"; export PUBLIC_ORIGIN
fi

if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
  echo "Applying database migrations..."
  python -m alembic upgrade head
fi
if [ "${SEED_PUBLIC_DEMO:-0}" = "1" ]; then
  echo "Loading synthetic demo data..."
  python -m app.seed_public_demo || echo "WARNING: demo data could not be loaded (see the message above); starting anyway."
fi
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
