# Jobs, export library and imports

`server/jobs.py` holds the queue, the worker, the library and these routes. `server/imports.py` holds the import checks. The [first demo contract](contract.md) still applies. `POST /api/reel`, `POST /api/suggestions` and `POST /api/video` keep their request and response shapes.

## Tables

Both tables live in each store's `app.sqlite`.

- `jobs` holds the kind, input key, parameters, status, progress, attempts, error, result, lease and creator.
- `reel_library` holds one JSON record per reel: name, video, project revision, clip mode, padding, source ids, digest, time and creator.

Backups include neither table and no reel files. Positions jobs save their tracks and manual entries in `position_tracks` and `position_entries`, which backups do include.

## Routes

| Route | Access |
| --- | --- |
| `POST /api/jobs` | reel: export. suggestions: review and the suggestion switches. positions: review and the player tracking switch |
| `GET /api/jobs` | the kinds the caller may use. The newest 50 |
| `GET /api/jobs/{id}` | the access of the job's kind |
| `POST /api/jobs/{id}/cancel` | the access of the job's kind. A player can cancel only their own job |
| `GET /api/reels` | export |
| `DELETE /api/reels/{id}` | export. A player can delete only their own reel |

A job or reel of another club returns 404.

### Request a job

```
{ "kind": "reel", "setId": "...", "mode": "rally" | "contact",
  "sources": [ { "rallyId": "...", "contactId": "..." } ],
  "before": 2, "after": 1, "name": "..." }
{ "kind": "reel", "rebuildOf": "reel id" }
{ "kind": "suggestions", "videoId": "..." }
{ "kind": "positions", "setId": "..." }
```

`contactId` is required in contact mode and ignored in rally mode. `before` and `after` are seconds from 0 to 10. The defaults are 2 and 1 for rallies and 1 and 1 for contacts. A contact clip needs `before + after` of at least 0.5. The server reads the times from the saved project, so save edits first. Overlapping clips merge.

`rebuildOf` uses the reel's saved source ids, mode and padding with the current times. It leaves out removed sources and reports the count as `skipped`. It returns 409 when none remain. Rebuild does not rerun the filter.

Suggestion jobs run the local detector only. The result is `{ "intervals": [ { "start", "end" } ] }`. The job does not change the project. Proposal files still go to `POST /api/suggestions`. The web app has no control for suggestion jobs.

A positions job reads the film for each rally that has no current result and saves the tracks. A result is current while the film, the rally times, the camera side, the calibration and the model version are the same. Each rally is saved as it finishes, so a cancelled or failed job keeps them. The result is `{ "tracked", "kept", "skipped": [ { "rallyId", "reason" } ] }`. A finished positions job is never reused. Its routes are in [docs/POSITIONS.md](../docs/POSITIONS.md).

### Job

```
{ id, kind, status, progress, attempts, error, cancelRequested,
  createdBy, createdAt, updatedAt, request, result }
```

`status` is `queued`, `running`, `done`, `failed` or `cancelled`. `progress` runs from 0 to 1. A finished reel job has `result: { reelId, url, manifestUrl, skipped }`. `POST /api/jobs` adds `reused` and `skipped`. To retry, post `request` again.

### Reuse

The input key covers the kind, video, source ids, intervals, padding, mode and the source digest, or the video and detector settings for suggestions. A request with the same key returns the queued or running job. It also returns a finished job while its reel file exists. A rebuild always renders again unless an identical job is waiting or running. Failed and cancelled jobs are never reused.

In club mode a member can have 5 jobs queued or running. A new job past that answers 429 with a message. A request that returns an existing job still works. Local mode has no limit.

### Reel

```
{ reelId, name, url, manifestUrl, createdAt, projectRevision, mode, before, after,
  sourceIds, outOfDate, note, canRebuild, canDelete }
```

`outOfDate` is true when a source was removed, its set now uses other film, or a field the reel depends on changed. Those fields are:

- rally mode: rally start, end, winner and confirmed flag, and each contact's id, team, player, skill and outcome
- contact mode: rally winner and confirmed flag, and the contact's id, time, team, player, skill and outcome

Other edits leave it false. `outOfDate` is null, with a `note`, for reels made before the library and for `POST /api/reel` calls whose interval ids are not rallies in the saved project.

A reel job's manifest adds `mode`, `sources` and `projectRevision`. In contact mode each clip also lists `contactIds`.

## Worker

Each app has one worker thread. It starts with the server, or on the first `POST /api/jobs`. One job runs at a time in the process. The worker looks in the local store in local mode and in every club store in club mode.

A second server process on the same data folder has its own worker. The claim transaction and the lease give each job to one worker. Project saves and season changes each run in one write transaction, so neither process overwrites the other.

A claim happens in one `BEGIN IMMEDIATE` transaction and takes a 30 second lease, renewed every 10 seconds. A job whose lease expired is claimed again. After 3 claims it fails. A clean server stop puts the running job back in the queue without using an attempt. First club setup does the same before it moves the local data, and the job then runs again in the club folder. Setup answers 409 and moves nothing if the job does not stop within 30 seconds. A render error fails the job at once.

Before a club job runs, the worker checks the creator's membership, role and the policy again.

A reel renders to `reel.part.mp4`. The file is renamed and the reel rows are written only when the render finishes. No route serves a partial file. A later attempt removes the folder an interrupted one left.

Cancel takes effect at once for a queued job. A running job stops at its next progress step. The renderer reports no progress while it first reads the frame times, so a cancel waits for that pass.

## Imports

`POST /api/video` checks free space before it writes the film: the original plus 1.5 times its size for the playback copy, plus 256 MB. After the upload it decodes the first 5 frames, then checks space again against an estimate from duration, size and frame rate. It returns 507 when space is short and 400 when the film cannot be decoded. A failed import removes the files it created. A reel job also fails when free space is less than the film size plus 256 MB.
