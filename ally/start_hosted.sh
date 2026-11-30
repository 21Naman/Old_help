#!/bin/sh
# Container start for a hosted demo (see render.yaml).
# Without DATABASE_URL the data lives in a SQLite file that a restart wipes, so sample data is loaded on every start.
set -e
cd "$(dirname "$0")"
PORT=${PORT:-8002}

if [ -z "${DATABASE_URL:-}" ]; then
  if [ -n "${ALLY_SEED_PASSWORD:-}" ]; then
    python scripts/seed.py --users
  else
    echo "WARNING: ALLY_SEED_PASSWORD is not set, so nobody can sign in."
    python scripts/seed.py
  fi
  # Mark her as up today, so a freshly started demo does not open on a missed wake-up alert.
  python - <<'PY' &
import json, os, time, urllib.request
url = "http://127.0.0.1:%s" % os.getenv("PORT", "8002")
for _ in range(60):
    try:
        urllib.request.urlopen(url + "/health", timeout=2)
        request = urllib.request.Request(
            url + "/ally/watch",
            data=json.dumps({"kind": "wake", "source": "phone"}).encode(),
            headers={"Content-Type": "application/json", "X-Ally-Device-Key": os.getenv("ALLY_DEVICE_KEY", "")},
        )
        urllib.request.urlopen(request, timeout=30)
        break
    except Exception:
        time.sleep(1)
PY
fi

exec python -m uvicorn app:app --host 0.0.0.0 --port "$PORT" --no-access-log
