#!/usr/bin/env bash
# Isolated Stage 3 club checks against the production UI, FastAPI and SQLite.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
E2E="$ROOT/e2e"
WORKDIR=""
DATA=""
SERVER_PID=""
APP_ROOT="$ROOT"

if [[ -f /home/joek4/.cache/mailcart-node/browser-env.sh ]]; then
  # Node 24 and Chromium libraries for this machine.
  # shellcheck disable=SC1091
  source /home/joek4/.cache/mailcart-node/browser-env.sh
fi

cleanup() {
  if [[ -n "${SERVER_PID}" ]] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  if [[ "${BEHIND6_E2E_KEEP:-0}" != "1" ]]; then
    [[ -n "$DATA" ]] && rm -rf "$DATA"
    [[ -n "$WORKDIR" ]] && rm -rf "$WORKDIR"
  fi
}
trap cleanup EXIT

need() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "Missing required command: $1" >&2
    exit 1
  }
}

need uv
need node
need npm
need python3

WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/behind6-club-src.XXXXXX")"
APP_ROOT="$WORKDIR"
tar -C "$ROOT" \
  --exclude='.git' \
  --exclude='.venv' \
  --exclude='web/node_modules' \
  --exclude='web/dist' \
  --exclude='e2e/node_modules' \
  --exclude='e2e/test-results' \
  --exclude='e2e/playwright-report' \
  --exclude='data' \
  --exclude='__pycache__' \
  -cf - . | tar -C "$WORKDIR" -xf -

if [[ -d "$ROOT/web/node_modules" ]]; then
  # Tool caches can change while another check runs, so leave them behind.
  tar -C "$ROOT/web" --exclude='node_modules/.vite*' --exclude='node_modules/.tmp' -cf - node_modules | tar -C "$APP_ROOT/web" -xf -
fi
if [[ -d "$ROOT/.venv" ]]; then
  cp -a "$ROOT/.venv" "$APP_ROOT/.venv"
fi

DATA="$(mktemp -d "${TMPDIR:-/tmp}/behind6-club-data.XXXXXX")"
CLIPDIR="$(mktemp -d "${TMPDIR:-/tmp}/behind6-club-clips.XXXXXX")"

PORT="${BEHIND6_CLUB_E2E_PORT:-}"
if [[ -z "$PORT" ]]; then
  PORT="$(python3 - <<'PY'
import socket
sock = socket.socket()
sock.bind(("127.0.0.1", 0))
print(sock.getsockname()[1])
sock.close()
PY
)"
fi

if [[ "$PORT" == "8000" ]]; then
  echo "Refusing default port 8000. Set BEHIND6_CLUB_E2E_PORT to a dedicated loopback port." >&2
  exit 1
fi

echo "HEAD $(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo unknown)"
echo "Uncommitted inputs:"
git -C "$ROOT" status --short || true
echo "APP_ROOT $APP_ROOT"
echo "BEHIND6_DATA $DATA"
echo "PORT $PORT"

if [[ ! -d "$APP_ROOT/web/node_modules" ]]; then
  (cd "$APP_ROOT/web" && npm install)
fi

echo "Building production UI"
if ! (cd "$APP_ROOT/web" && npm run build); then
  echo "Production build failed. Club UI checks cannot start." >&2
  exit 1
fi

if [[ ! -f "$APP_ROOT/web/dist/index.html" ]]; then
  echo "web/dist/index.html is missing after the production build." >&2
  exit 1
fi

if [[ ! -d "$E2E/node_modules/@playwright/test" ]]; then
  (cd "$E2E" && npm install)
fi

PYTHON_BIN="$APP_ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(cd "$APP_ROOT" && uv run --python 3.13 python -c 'import sys; print(sys.executable)')"
fi

export BEHIND6_DATA="$DATA"
export BEHIND6_E2E_BASE_URL="http://127.0.0.1:${PORT}"
export BEHIND6_E2E_ROOT="$APP_ROOT"
export BEHIND6_E2E_WORKDIR="$CLIPDIR"
export BEHIND6_E2E_PYTHON="$PYTHON_BIN"
export BEHIND6_CLUB_E2E=1

(
  cd "$APP_ROOT"
  "$PYTHON_BIN" -m uvicorn server.main:app --host 127.0.0.1 --port "$PORT"
) >"$CLIPDIR/server.log" 2>&1 &
SERVER_PID=$!

python3 - "$PORT" "$CLIPDIR/server.log" <<'PY'
import sys, time, urllib.request
port, log_path = sys.argv[1], sys.argv[2]
url = f"http://127.0.0.1:{port}/api/session"
deadline = time.time() + 90
last = None
while time.time() < deadline:
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            if response.status == 200:
                sys.exit(0)
    except Exception as exc:
        last = exc
        time.sleep(0.4)
print(f"Server did not become ready: {last}", file=sys.stderr)
try:
    print(open(log_path, encoding="utf-8").read(), file=sys.stderr)
except OSError:
    pass
sys.exit(1)
PY

python3 - "$PORT" <<'PY'
import sys, urllib.request
port = sys.argv[1]
with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
    body = response.read().decode("utf-8", "replace")
if "Behind 6" not in body and "root" not in body:
    raise SystemExit("UI root did not return the React app")
if '"ui": "Build the web app into web/dist' in body:
    raise SystemExit("Server is not serving the production UI")
PY

cd "$E2E"
npx playwright test club.spec.ts "$@"
