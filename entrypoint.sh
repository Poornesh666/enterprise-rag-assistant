#!/bin/sh
set -eu

# Initialize SQLite tables (does not load embeddings)
python -m app.db.init_db

# Idempotently seed optional demo accounts if configured via environment variables
python -m app.db.seed_db

# Start single-worker FastAPI server honoring Render's dynamic PORT
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
