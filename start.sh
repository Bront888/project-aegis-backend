#!/bin/sh

set -e

echo "==> Starting database migrations..."
alembic upgrade head
echo "==> Database migrations completed."

echo "==> Starting admin seed..."
python -m app.seed_admin
echo "==> Admin seed completed."

echo "==> Starting Uvicorn on port ${PORT:-8000}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
