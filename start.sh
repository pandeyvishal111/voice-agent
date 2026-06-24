#!/usr/bin/env bash
# start.sh - start uvicorn with multiple workers
set -e

# optional: pre-warm model or run migrations here
echo "Starting Ultravox FastAPI server..."
exec uvicorn app:app --host 0.0.0.0 --port 80 --workers 1
