#!/usr/bin/env bash
# Run every check with independent parts in parallel.
# Usage: scripts/check.sh [python] [web] [starter] [e2e]   No argument runs all four.
#        CHECK_JOBS sets how many Python test files run at once. The default is 6.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
WANT=" ${*:-python web starter e2e} "
JOBS="${CHECK_JOBS:-6}"
LOGS="$(mktemp -d "${TMPDIR:-/tmp}/behind6-check.XXXXXX")"
PY="${BEHIND6_PYTHON:-$ROOT/.venv/bin/python}"
if [[ -f "$HOME/.cache/mailcart-node/browser-env.sh" ]]; then
  # shellcheck disable=SC1091
  source "$HOME/.cache/mailcart-node/browser-env.sh"
elif ! command -v node >/dev/null && [[ -x "$HOME/.local/node/bin/node" ]]; then
  export PATH="$HOME/.local/node/bin:$PATH"
fi
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-2}" OPENBLAS_NUM_THREADS="${OPENBLAS_NUM_THREADS:-2}"

run() { # name, command...
  local name="$1" began=$SECONDS code=0
  shift
  "$@" >"$LOGS/$name.log" 2>&1 || code=$?
  echo "$code" >"$LOGS/$name.code"
  printf '%-34s %s  %ss\n' "$name" "$([[ $code == 0 ]] && echo ok || echo FAILED)" "$((SECONDS - began))"
}
export -f run
export LOGS PY

python_checks() {
  # Encode the sample clip once. Each test process works on its own copy.
  run sample-clip "$PY" -c "import sys; from pathlib import Path; from server.vision_bridge import cached_sample; cached_sample(Path(sys.argv[1]))" "$LOGS/sample"
  [[ -f "$LOGS/sample/info.json" ]] && export BEHIND6_SAMPLE_SEED="$LOGS/sample"
  ls -S server/test_*.py vision/test_*.py fixtures/test_*.py scoring/test_*.py |
    xargs -P "$JOBS" -I{} bash -c 'n="${1//\//-}"; run "${n%.py}" "$PY" -m pytest -q -p no:cacheprovider "$1"' _ {}
}

starter_checks() {
  (cd starter && uv run --isolated --python 3.13 --with-requirements requirements.txt python -m pytest -q -p no:cacheprovider)
}

browser_suite() { # name, spec, then environment assignments
  local name="$1" spec="$2"
  shift 2
  run "e2e-$name" env BEHIND6_E2E_SKIP_BUILD=1 BEHIND6_E2E_REPORT="$LOGS/report-$name" "$@" \
    bash e2e/run.sh "$spec" --output "$LOGS/results-$name"
}

[[ -d web/node_modules ]] || (cd web && npm ci >"$LOGS/npm-web.log" 2>&1)
[[ $WANT == *" python "* ]] && python_checks &
[[ $WANT == *" starter "* ]] && run starter starter_checks &
if [[ $WANT == *" web "* ]]; then
  run web-unit npm --prefix web test &
  run web-lint npm --prefix web run lint &
fi
if [[ $WANT == *" web "* || $WANT == *" e2e "* ]]; then
  run web-build npm --prefix web run build
fi
if [[ $WANT == *" e2e "* ]]; then
  [[ -d e2e/node_modules ]] || (cd e2e && npm ci >"$LOGS/npm-e2e.log" 2>&1)
  for spec in e2e/*.spec.ts; do
    name="$(basename "$spec" .spec.ts)"
    case "$name" in
      club) run e2e-club bash e2e/club-run.sh & ;;
      release) browser_suite release release.spec.ts BEHIND6_RELEASE_E2E=1 & ;;
      *) browser_suite "$name" "$name.spec.ts" & ;;
    esac
  done
fi
wait

failed=0
for code in "$LOGS"/*.code; do
  if [[ "$(cat "$code")" != 0 ]]; then
    failed=1
    echo "--- $(basename "$code" .code)"
    tail -n 60 "${code%.code}.log"
  fi
done
grep -hE '^[0-9]+ passed|[0-9]+ failed|Tests +[0-9]|^ +[0-9]+ passed' "$LOGS"/*.log | sed 's/^ */  /' | sort | uniq -c
echo "Logs: $LOGS"
exit "$failed"
