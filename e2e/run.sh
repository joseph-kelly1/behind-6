#!/usr/bin/env bash
# Start an isolated Behind 6 server and run the Playwright MVP checks.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
E2E="$ROOT/e2e"
ISOLATE="${BEHIND6_E2E_ISOLATE:-0}"
WORKDIR=""
DATA=""
CLIPDIR=""
SERVER_PID=""
APP_ROOT="$ROOT"

cleanup() {
  local incoming_status=$?
  trap - EXIT
  if [[ -n "${SERVER_PID}" ]] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  if [[ "${BEHIND6_E2E_KEEP:-0}" != "1" ]]; then
    if [[ -n "$DATA" ]]; then rm -rf "$DATA" || true; fi
    if [[ -n "$WORKDIR" ]]; then rm -rf "$WORKDIR" || true; fi
    if [[ -n "$CLIPDIR" ]]; then rm -rf "$CLIPDIR" || true; fi
  fi
  exit "$incoming_status"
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

if [[ "$ISOLATE" == "1" ]]; then
  WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/behind6-e2e-src.XXXXXX")"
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
fi

DATA="$(mktemp -d "${TMPDIR:-/tmp}/behind6-e2e-data.XXXXXX")"
CLIPDIR="$(mktemp -d "${TMPDIR:-/tmp}/behind6-e2e-clips.XXXXXX")"

# Always isolate persistence. Leave any existing default data directory untouched.
echo "Using isolated BEHIND6_DATA at $DATA"

PORT="${BEHIND6_E2E_PORT:-}"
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
  echo "Refusing default port 8000. Set BEHIND6_E2E_PORT to a dedicated loopback port." >&2
  exit 1
fi

echo "HEAD $(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo unknown)"
echo "APP_ROOT $APP_ROOT"
echo "BEHIND6_DATA $DATA"
echo "PORT $PORT"

if [[ ! -d "$APP_ROOT/web/node_modules" ]]; then
  (cd "$APP_ROOT/web" && npm install)
fi

if [[ "${BEHIND6_E2E_SKIP_BUILD:-0}" == "1" && -f "$APP_ROOT/web/dist/index.html" ]]; then
  echo "Using the existing production UI"
elif echo "Building production UI" && ! (cd "$APP_ROOT/web" && npm run build); then
  echo "Production build failed. Playwright UI checks cannot start." >&2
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

(
  cd "$APP_ROOT"
  "$PYTHON_BIN" -m uvicorn server.main:app --host 127.0.0.1 --port "$PORT"
) >"$CLIPDIR/server.log" 2>&1 &
SERVER_PID=$!

python3 - "$PORT" "$CLIPDIR/server.log" <<'PY'
import sys, time, urllib.request
port, log_path = sys.argv[1], sys.argv[2]
url = f"http://127.0.0.1:{port}/api/project"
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

# Confirm the UI is the production bundle, not a JSON fallback.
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
npx playwright test "$@"
