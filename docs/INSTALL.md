# Install or upgrade Behind 6

Use a separate folder for the app and another for club data. Keep the club folder on a private drive. The commands below use a shell on Linux and run from the repository root.

## Install the app

Install [uv](https://docs.astral.sh/uv/) and [Node.js 24](https://nodejs.org/). Connect to the network for the first install. The lock files select the Python and web packages.

```sh
uv sync --locked --python 3.13
(cd web && npm ci && npm run build)
```

The build writes the interface to `web/dist`. If the browser shows JSON instead of the app, check that `web/dist/index.html` exists and restart the server.

## Try a clean sample

Run this in a new terminal from the same directory. Keep the printed folder path if you want to reopen this trial.

```sh
trial="$(mktemp -d)"
printf '%s\n' "$trial"
BEHIND6_DATA="$trial" .venv/bin/python -m uvicorn server.main:app --host 127.0.0.1 --port 8765
```

Open [the trial](http://127.0.0.1:8765) in a fresh browser profile. The server builds a minute of synthetic film on first use. Wait for startup to finish. Check that the header says "server project".

1. Open Review. Select the last rally of Set 1. The film should seek to 56 seconds.
2. Open Report. Set 1 has ten tagged rallies. The score is 7 to 2 because one rally is a replay. Both sets are incomplete.
3. Switch to Set 2. The teams have changed ends. The score is 0 to 0.
4. In Backup, select "Include media in the ZIP" and choose "Download backup ZIP". Follow the [officer handoff](OFFICER.md#handoff-to-the-next-officer) with a second empty folder.

Stop each server with Control+C. A trial folder can contain private material if you restore a real backup into it.

## Rehearse a handoff

Run the [automated handoff drill](../e2e/handoff-README.md) on the installed app before moving a club. The drill creates two temporary clubs. It transfers a generated MP4, a match with edit history and two season entries. It checks the entire playback file again after restarting the destination app. It also checks that the receiving club keeps its members and permissions.

```sh
.venv/bin/python -m pytest -q server/test_handoff.py
```

The drill runs on one computer. For a real transfer, follow the [officer guide](OFFICER.md#handoff-to-the-next-officer) on the incoming computer. Keep the original installation until the incoming officer verifies the scores, reports and film.

## Run offline

Use the same absolute path each time. If you already have a club in the default `data/` directory, point `BEHIND6_DATA` there. An empty folder starts a new sample.

```sh
export BEHIND6_DATA="$HOME/behind6-club"
.venv/bin/python -m uvicorn server.main:app --host 127.0.0.1 --port 8000
```

Open [Behind 6](http://127.0.0.1:8000). This command uses the installed environment and the built interface. It works without a package download. Set up club access in Team before sharing the computer. Keep the server on the loopback address.

## Upgrade and roll back

1. Wait for the last save. Export the match with media and keep a separate copy of the camera files. Record the current scores and one late contact time.
2. Stop the server. Make a private copy of the entire data folder, including the databases and media. A project ZIP leaves out club accounts and settings.
3. Keep the old app and environment. Install the new version in a separate directory. Run the sample check there first.
4. Start the new version against a copy of the club folder on a different port. Check login, permissions, the saved scores, film playback and a report export. Stop the test server.
5. Start the new version with the original club path. Never run two versions against the same folder.

If a check fails, stop the new version. Keep any new edits separately. Start the old version against the untouched copy you made before the upgrade. Edits made after that copy will be absent.
