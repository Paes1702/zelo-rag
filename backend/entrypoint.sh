#!/bin/sh
# Backend container entrypoint: bring the database schema up to date before
# serving, so `docker compose up` yields a working stack with no manual step.
# Without this, every DB-touching endpoint 500s until an operator remembers to
# run `alembic upgrade head` by hand.
set -e

echo "Running database migrations..."
alembic upgrade head

echo "Starting Zelo backend..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
