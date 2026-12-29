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

The script builds `web/`, starts Uvicorn on `127.0.0.1` with a free port, seeds a temp data directory, and runs every `e2e/*.spec.ts` file, including the MVP checks and the Stage 2 checks.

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

Stage 2 checks, in `e2e/stage2.spec.ts`:

9. Review can add, remove and persist dated substitutions, libero replacements and returns before a named rally. Each change keeps the six serving slots and score rotation. A libero return restores the player displaced from that slot. Legacy changes without `lineupVersion: 1` stay inert.
10. A side out stays on the receiving rotation. The next rally uses the advanced rotation. A replay leaves score and rotation unchanged.
11. At 12 to 12, a receive in rotation four that wins stays on rotation four. The next serve is rotation five. A later replay does not advance it.
12. Verified player totals cover serve, reception, set, attack, block and dig. Assist and solo block credit update after review.
13. The rotation table lists rotations 1 through 6 and sorts by rotation or scored points.
14. A rotation filter uses the chosen reference team, applies to both teams, and keeps opponent attacks in our rotation.
15. This set totals and whole match totals stay distinct.
16. A contributing rally opens Review and seeks the film to that rally start.
17. A winner correction, side switch, matching checkpoint, conflicting checkpoint and score adjustment rewrite later rows.
18. Restoring an earlier revision writes a new save and keeps the old snapshots.
19. The fictional full match reconciles 25 to 21, 22 to 25 and 15 to 13, plus independent six skill counts.

The tests generate their own short MP4 files. They do not use club footage.
