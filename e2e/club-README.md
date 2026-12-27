# Behind 6 Stage 3 club checks

These Playwright checks cover the club pilot against the real React production build, FastAPI and SQLite. They use a temporary `BEHIND6_DATA` directory, a dedicated loopback port, and local synthetic film only. They do not write the default `data/` folder.

The suite stays in `e2e/club*` files so it can run apart from the earlier MVP and Stage 2 checks. Club setup switches a process into protected mode, so this runner starts its own server.

## Requirements

* Python 3.13 with `uv`
* Node 20 or newer
* Chromium for Playwright
* Project packages from the repository root

On this machine, load Node 24 and Chromium libraries first:

```sh
source ~/.cache/mailcart-node/browser-env.sh
```

## Run

From the repository root:

```sh
bash e2e/club-run.sh
```

The script copies the current tree to a temporary directory, builds `web/`, starts Uvicorn on `127.0.0.1` with a free port, and runs `e2e/club.spec.ts`.

Useful overrides:

```sh
BEHIND6_CLUB_E2E_PORT=8766 bash e2e/club-run.sh
BEHIND6_E2E_KEEP=1 bash e2e/club-run.sh
```

Rerun one check:

```sh
bash e2e/club-run.sh -g "ownership transfer"
```

The earlier standard suite should still be run with `bash e2e/run.sh mvp.spec.ts` and the Stage 2 file owned by that worker. Club checks skip unless `BEHIND6_CLUB_E2E=1`.

## What the suite proves

1. Local mode still opens the sample, then club setup keeps that film and asks members to sign in.
2. Bulk confirm skips rallies with no winner. Stats, undo and reload keep the saved score.
3. Manual review, scoring and CSV still work with ball detection and rally suggestions off.
4. Player, coach and admin rights match the Stage 3 contract.
5. Sign out clears private film. Sign in restores it.
6. A second club cannot read the first club film, reports or exports.
7. Rotation filtered CSV matches the report filter.
8. Ownership transfer and revocation work from the Team page.
9. A second officer can sign in, play film and export.
10. An admin can download a ZIP with media, restore it through the Backup file picker into a fresh install, and keep destination members and policy.
11. Imported history entries that received remapped revision numbers can still be opened from the destination Backup page.
12. A corrupt backup is rejected and the current project stays unchanged.
