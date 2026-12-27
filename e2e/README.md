# Behind 6 MVP integration tests

These Playwright checks run tickets 01 through 08 against the real React production build and FastAPI server. They use a temporary `BEHIND6_DATA` directory and a dedicated loopback port. They never write the default `data/` folder.

## Requirements

* Python 3.13 with `uv`
* Node 20 or newer
* Chromium for Playwright (`npx playwright install chromium` from `e2e/` if the browser is missing)
* Project Python packages from the repository root (`uv sync` or the existing `.venv`)

Optional: if this machine needs extra Chromium libraries, load them in the current shell before running. Do not hardcode those paths into the tests.

## Run

From the repository root:

```sh
bash e2e/run.sh
```

The script builds `web/`, starts Uvicorn on `127.0.0.1` with a free port, seeds a temp data directory, and runs `e2e/mvp.spec.ts`.

Useful overrides:

```sh
BEHIND6_E2E_ISOLATE=1 bash e2e/run.sh
BEHIND6_E2E_PORT=8765 bash e2e/run.sh
BEHIND6_E2E_KEEP=1 bash e2e/run.sh
```

`BEHIND6_E2E_ISOLATE=1` copies the current working tree to a temporary directory before building. Use that when other processes are editing `web/` or `server/` in the checkout.

Rerun a single check:

```sh
bash e2e/run.sh mvp.spec.ts -g "named filter"
```

## What the suite proves

1. A clean install opens the sample teams, two opposite sets and playable film.
2. Sample and imported synthetic clips play, seek to a rally or contact, and keep variable frame rate source times.
3. Manual split, undo, winner and confirm survive reload. Detection can be switched off. A later proposal import keeps edited rallies.
4. Lineups show six slots. A side out rotates once. A replay leaves score and serve order unchanged.
5. Selecting a court path opens its rally. Moving a linked dig moves the attack endpoint. The four sample corners map to the court.
6. A lone serve tag does not become an ace. Correcting a kill updates verified totals.
7. A named filter can match two attacks in one rally and still export one clip. The confirmed reel and manifest download.
8. Completing a set after the score check, then exporting and restoring JSON, keeps scores, timestamps, grades and locations.

The tests generate their own short MP4 files. They do not use club footage.
