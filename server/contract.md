# Behind 6 shared contract

This file is the contract for the first demo. The backend owns `server/`, `scoring/` and `fixtures/`. The web worker owns `web/`. The vision worker owns `vision/`.

## Process

Run from the repository root:

```
uv sync --python 3.13
(cd web && npm ci && npm run build)
uv run --python 3.13 uvicorn server.main:app --host 127.0.0.1 --port 8000
```

The server listens on loopback port 8000. It serves the built UI from `web/dist` and the JSON API under `/api`. Build the UI first or the root path can only return JSON.

## Project

`GET /api/project` returns the project object.

`PUT /api/project` accepts the full project, including `revision`. On success it returns the updated project with `revision` incremented by one. A stale `revision` returns HTTP 409.

The UI downloads the project JSON for backup and restores it with `PUT /api/project`. Filter selection, undo and edits stay in the UI and are saved through that same PUT.

All IDs are strings. All times are seconds. Outcomes use lowercase words such as `kill`, `error`, `play`, `ace` and `dig`.

```
{
  version: 1,
  revision: number,
  name: string,
  home: { name: string, players: [{ id, name, number: string }] },
  away: { name: string, players: [{ id, name, number: string }] },
  sets: [{
    id, name,
    videoId: string | null,
    duration, fps,
    near: "home" | "away",
    firstServer: "home" | "away",
    homeLineup: string[],
    awayLineup: string[],
    homeRotation: 1,
    awayRotation: 1,
    complete: boolean,
    rallies: [{
      id, start, end,
      winner: "home" | "away" | "replay" | null,
      confirmed: boolean,
      contacts: [{
        id, time,
        team: "home" | "away",
        playerId: string | null,
        skill: "attack" | "dig" | "serve" | "reception" | "set" | "block",
        outcome: string,
        grade: string,
        phase: string,
        origin: { x, y } | null,
        end: { x, y } | null,
        nextId: string | null
      }]
    }]
  }],
  filters: [{ name, criteria: object }]
}
```

A point may add `estimated: boolean` to mark an approximate location. The server rejects any other type. `criteria` may hold the court filters `passGrade`, `attackType`, `killKind` and `onCourt` (a list of player ids).

Lineups are six player IDs in serving order. Rotation `1` means the first lineup slot is due to serve. A side out rotates that team once. A replay leaves score and serve order unchanged. Report rows use the score and rotation **before** each rally.

Verified stats only. A lone serve tag cannot earn an inferred ace. Unconfirmed rallies stay out of totals.

## Report

`GET /api/report?setId=ID` returns:

```
{
  rows: [{ rallyId, homeScore, awayScore, server, homeRotation, awayRotation }],
  homeScore, awayScore,
  homePointsConceded, awayPointsConceded,
  stats: [{ team, playerId, attacks, kills, errors, digs, aces, pointsConceded }]
}
```

`server` is `"home"` or `"away"`. Scores on each row are the scores before that rally starts. Team points conceded count each confirmed opposing win once. Stats `playerId` may be null for unknown credited contacts. Replay contacts are skipped. The errors column counts attack errors only.

## Video

`POST /api/video` multipart field `file` returns `{ videoId, duration, fps, times }`. `times` is the list of source presentation times in seconds.

`GET /api/video/{videoId}` serves the playback copy and supports HTTP Range requests.

`GET /api/video/{videoId}/timing` returns `{ times, duration, fps }` so the UI can step frames after a reload.

Media IDs are opaque and path safe. A blank reinstall seeds the sample again. Relink by posting a new file and writing the new `videoId` onto the set.

## Suggestions

`POST /api/suggestions` multipart fields:

- `videoId` (required)
- `file` (optional): starter `manifest.json` or `ball.csv`
- `padding` (optional): seconds to add to each side of each cut, from 0 through 60. The default is 0. Padding stays inside the film and does not join separate cuts.

Without a file the server runs the bundled detector. Response: `{ intervals: [{ start, end }] }`.

## Reel

`POST /api/reel` JSON body `{ videoId, intervals: [{ id, start, end }], before, after }` returns `{ url, manifestUrl }`. `GET` those URLs to download the MP4 and the JSON manifest.

## Calibration

`POST /api/calibrate` JSON body `{ corners: [[x, y], ...], point: [x, y] }`. Corners are image pixels in this order: near left, near right, far right, far left. The server calls `vision.media.calibrate(corners, point)` and returns `{ x, y }` in app metres: near left `(0, 0)`, far right `(9, 18)`, net at `y = 9`.

## Vision module (`vision/media.py`)

All file arguments are `pathlib.Path`.

- `make_sample(path)` writes a 60 second MP4.
- `prepare(source, playback)` writes a playback copy and returns a dict with `duration`, `fps` and `times`.
- `suggest(source, times, duration, proposal=None)`: `proposal` is a `Path` to `.json` or `.csv`, or `None` to run the bundled detector. Returns a list of `{ start, end }`.
- `render(source, output, intervals, before, after)` writes the reel and returns a JSON compatible manifest.
- `calibrate(corners, point)` returns `{ x, y }`.

The sample project attaches one synthetic 60 second clip through `vision.media.make_sample` and reuses that source for both sets. Sample rally windows follow the ten points drawn in that clip.

## Seed

A clean install opens a sample with no signup and no network. Two rosters of at least six players. Two sets with the teams on opposite ends. Ten playable sample points covering an out ball, a block, a linked dig and an unknown player. Edits persist across restart.
