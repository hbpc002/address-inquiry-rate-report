#!/bin/sh
set -eu
cd /app

(
  while true; do
    python -m app.workers.contract_reminder_worker || true
    echo "[entrypoint] contract reminder worker exited, restarting in 5s..." >&2
    sleep 5
  done
) &

exec uvicorn app.main:app --host 0.0.0.0 --port 8000
