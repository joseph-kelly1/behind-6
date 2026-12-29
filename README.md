# Behind 6

Behind 6 helps indoor volleyball teams review film from one camera behind the end line. The name comes from the view behind position six, the middle of the back row.

The app runs on your computer. It stores the match in SQLite, serves film from local files and needs no account or network after the first dependency install.

## Start the local app

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Node 24](https://nodejs.org/). From the repository root:

```sh
uv sync --python 3.13
(cd web && npm ci && npm run build)
uv run --python 3.13 uvicorn server.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Build `web/dist` first. Without that folder the server can only return JSON. A clean install seeds a fictional Harbor versus Lakeside sample with two sets and ten tagged points. The first start writes one 60 second synthetic clip, so allow about a minute before the sample film is ready. Later starts reuse the encoded clip in `data/sample/`.

If you prefer a requirements file:

```sh
uv venv --python 3.13
uv pip install --python .venv/bin/python -r requirements.txt
(cd web && npm ci && npm run build)
.venv/bin/python -m uvicorn server.main:app --host 127.0.0.1 --port 8000
```

During UI work, the Vite dev server can proxy `/api` to port 8000:

```sh
(cd web && npm ci && npm run dev)
```

Match data lives in `data/` by default. To try the sample again, start the server with a new `BEHIND6_DATA` folder. Keep the original folder and backups private. See the [installation and upgrade guide](docs/INSTALL.md) for an isolated trial, offline startup and rollback.

## Features

* The [court report](docs/OFFICER.md#read-the-court) draws each path from a hit to the next contact, with filters by team, skill and rotation. The [CSV export](docs/OFFICER.md#export-a-csv-report) carries the same totals.
* [Camera calibration](docs/OFFICER.md#calibrate-the-camera) turns marked floor corners or court lines into court positions, and check points show the error in metres.
* The [export library](docs/OFFICER.md#build-and-keep-reels) saves a named filter and renders its matching plays as a reel. A reel is marked out of date when one of its plays changes.
* [Suggestion review](docs/TRACKING.md#saved-suggestions) keeps suggested plays in a queue until a reviewer accepts, edits or rejects each one. An accepted play has no outcome until a reviewer picks one.
* [Player positions](docs/POSITIONS.md) follow the team on the camera's side through each rally. The rotation places a player with no number, and you can correct any name.
* [Season measures](docs/SEASON.md#team-and-player-measures) combine several tournament matches. Each rate divides summed counts, and an empty denominator shows as not available.
* [Footage rights and deletion](docs/OFFICER.md#film-permissions-and-deletion) record whether team review is allowed for each film. Deleting film leaves tagged contacts, scores and history in place.
* [Competition rules](docs/OFFICER.md#set-the-competition-rules) warn about substitutions, libero play and set scores. The warnings never change the score or block a set.

## Review a lineup

In Review, use "Before this rally" to [record a substitution, libero replacement or return](docs/OFFICER.md#record-who-was-on-court). The six serving slots stay in order as players enter and leave.

## Review a season

Open Season and enter a tournament name. Try the two fictional match files in [fixtures/season](fixtures/season). Importing matches leaves the open project and its film alone. Export the season file separately from each match backup. See the [season guide](docs/SEASON.md) for player identity and restore rules.

## Run in a container

Run `docker compose up --build -d` to start the app in Docker on `127.0.0.1:8000`. See the [container section](docs/INSTALL.md#run-in-a-container).

## Test analysis tools

In Tracking, enable player tracking, jersey reading and skill suggestions. Load the fictional example and choose "Evaluate observations". Review the suggested player and skill against the labels. The experiment leaves the scorebook unchanged.

* [Tracking](docs/TRACKING.md) explains the switches, evidence and evaluation.
* [Video observations](docs/OBSERVATIONS.md) explains how to extract motion boxes from a short clip, try local jersey reading and supply corrections. Use `--rally-id` to pick the active lineup for a clip.
* [Rally benchmark](docs/BENCHMARK.md) compares proposed intervals with reviewed rallies. The [sample film check](docs/SAMPLE-CHECK.md) shows where the detector clipped a serve or ending.

In club mode, an admin can configure [Providers](docs/PROVIDERS.md) and grant a coach permission to run a simulated check. Provider tools start off with zero spending limits. Local simulation needs no key. The optional OpenAI summary requires a server key for the club, separate permission and confirmation by the coach. Only rally and contact counts leave the app.

## Reviewer rubric and release

* The [scoring rubric](docs/RUBRIC.md) states what reviewers record for each skill and how the scorer counts it.
* The [status by stage](docs/STATUS.md) lists what is built, which check covers it and what still needs club film or people.
* The [release checklist](docs/RELEASE.md) lists the checks a maintainer runs before tagging a release.

## Checks

Run everything in parallel. The script encodes the sample clip once and shares copies between test processes. It takes about two minutes on a 32 thread computer.

```sh
scripts/check.sh
```

Name one or more parts to run only those: `python`, `web`, `starter` or `e2e`. Set `CHECK_JOBS` to change how many groups of Python tests run at once. The commands below run each part by hand.

Scoring rules and the local API:

```sh
uv run --python 3.13 python -m pytest -q scoring server fixtures
```

Vision media helpers:

```sh
uv run --python 3.13 python -m pytest -q vision
```

Starter detector, segmenter and stats:

```sh
(cd starter && uv run --isolated --python 3.13 --with-requirements requirements.txt python -m pytest -q)
```

Web unit tests:

```sh
(cd web && npm ci && npm test)
```

Run each browser suite separately. Each one starts a local server with a temporary data folder.

* The [match checks](e2e/README.md) cover film, scoring and reports.
* The [club handoff checks](e2e/club-README.md) cover access, ownership transfer and backup restore.
* The [release checks](e2e/release-README.md) cover tracking, simulated charges and a season transfer between clubs.

## Try the video starter

The original detector still runs on its own:

```sh
cd starter
uv run --isolated --python 3.13 --with-requirements requirements.txt python analyze.py "/path/to/set.mp4" first-set
```

Start with a short MP4 recorded at a constant frame rate. Open the numbered clips in `first-set/` and check for missed serves or points that run together. See the [video guide](starter/README.md) for tuning options, tests and known limits.

## Explore the court

Open [the court demo](docs/court-demo.html) in a browser after cloning the repository. Switch between teams, filter by hitter and select a path to inspect a play. The demo uses fictional rallies.

See the [implementation plan](docs/IMPLEMENTATION.md) for the roadmap and source repositories. The shared first demo contract is in [server/contract.md](server/contract.md). Officers handing a match to the next person, exporting reports or working offline should follow the [officer guide](docs/OFFICER.md).

## License

Behind 6 uses the [MIT license](LICENSE). The [ball model](starter/fast.LICENSE), [Clip Maker](starter/clip_maker/LICENSE) and [Volleyball Analysis](starter/vball/LICENSE) retain their original MIT notices. The [source inventory](docs/THIRD-PARTY.md) lists the pinned revisions, local edits and model checksum.
