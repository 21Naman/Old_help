#!/bin/sh
# Run Suraksha on this machine with sample data. No secret keys needed.
#
#   sh start.sh          then open http://localhost:3000/parent  (stop with Ctrl-C)
#
# Needs Python 3.11+ and Node.js 20+. The first run installs the dependencies (needs internet).
# Anything you set in ally/.env or in your shell is used instead of the defaults below.
set -e
cd "$(dirname "$0")"
ROOT=$(pwd)
API_PORT=${API_PORT:-8002}
WEB_PORT=${WEB_PORT:-3000}

PY=$(command -v python3 || true)
[ -n "$PY" ] || { echo "Python 3.11 or newer is required."; exit 1; }
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is required."; exit 1; }
command -v npm >/dev/null || { echo "Node.js 20 or newer is required."; exit 1; }

# A default applies only when neither the shell nor ally/.env already has a value.
default() {
  eval "current=\${$1:-}"
  [ -n "$current" ] && return 0
  [ -f ally/.env ] && grep -q "^$1=." ally/.env && return 0
  export "$1=$2"
}
random() { "$PY" -c 'import secrets; print(secrets.token_hex(24))'; }

default ALLY_DEV_TOOLS 1            # pick who you are from a menu instead of signing in
default ALLY_DEVICE_KEY device-key  # what the watch and phone apps send; local use only
default ALLY_HMAC_SECRET "$(random)"
default ALLY_JWT_SECRET "$(random)"
default ALLY_INPROC_SCHEDULER 1
default ALLY_SWEEP_EVERY_S 10
default FALL_WINDOW_MIN 1
default ESCALATION_CONTACT_TIMEOUT 60
default CORS_ORIGINS "http://localhost:$WEB_PORT,http://127.0.0.1:$WEB_PORT"
default PUBLIC_WEB_URL "http://localhost:$WEB_PORT"

cd "$ROOT/ally"
if [ ! -x .venv/bin/python ]; then
  echo "Installing the server (first run only)..."
  "$PY" -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
if [ ! -f ally.db ] && [ -z "${DATABASE_URL:-}" ] && ! grep -qs "^DATABASE_URL=." .env; then
  .venv/bin/python scripts/seed.py
fi

cd "$ROOT/web"
if [ ! -d node_modules ]; then
  echo "Installing the web app (first run only)..."
  npm ci --no-audit --no-fund
fi

# Both servers listen on this machine only: the who-am-I menu is not safe to expose.
cd "$ROOT/ally"
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port "$API_PORT" --no-access-log &
API_PID=$!
cd "$ROOT/web"
NEXT_PUBLIC_SURAKSHA_API_URL="http://localhost:$API_PORT" NEXT_PUBLIC_AUTH=dev ./node_modules/.bin/next dev -H 127.0.0.1 -p "$WEB_PORT" &
WEB_PID=$!
trap 'kill $API_PID $WEB_PID 2>/dev/null' EXIT INT TERM

for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30; do
  curl -s -m 2 -o /dev/null "http://localhost:$API_PORT/health" && break
  sleep 1
done
# Mark her as up today, so the first thing you see is not a "she is not up yet" alert.
curl -s -m 30 -o /dev/null -X POST "http://localhost:$API_PORT/ally/watch" \
  -H "X-Ally-Device-Key: ${ALLY_DEVICE_KEY:-device-key}" -H 'Content-Type: application/json' \
  -d '{"kind":"wake","source":"phone"}' || true

cat <<MSG

Suraksha is running.
  Parent screen   http://localhost:$WEB_PORT/parent
  Family screen   http://127.0.0.1:$WEB_PORT/home      (choose Family or Neighbour at the top)

Without a GROQ_API_KEY: Help, alerts, call requests and spoken replies work;
speaking to it and free conversation do not. A free key from console.groq.com in ally/.env turns them on.
MSG
if grep -qs "^CALL_PRIMARY_NUMBER=." ally/.env "$ROOT/ally/.env"; then
  echo "WARNING: phone numbers are set in ally/.env, so Help and falls will ring real phones."
fi
wait
