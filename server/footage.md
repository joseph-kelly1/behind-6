# Footage rights, storage and deletion

`server/footage.py` keeps one record for each film in a club's own store and deletes film only when an admin asks.

## The record

Table `footage`, keyed by video id:

| Field | Meaning |
| --- | --- |
| `name` | Display name. An import uses the file name. |
| `importedAt` | Set by the server. |
| `recordedOn` | Optional date, `YYYY-MM-DD`. |
| `teamReview`, `modelImprovement`, `publicDemo` | `allowed`, `not_allowed` or `not_recorded`. |
| `consentNote` | Who agreed, up to 500 characters. |
| `keepUntil` | Optional date. |
| `synthetic` | True for the bundled sample. |

An import starts with team review `allowed` and the other two `not_recorded`. `not_recorded` always counts as no. A film stored before this table gets the same values, the date of its file and the name "Film imported <date>". The bundled sample is named "Synthetic sample film".

Model improvement and public demo have no feature behind them. The server only records them.

## Routes

`GET /api/footage` needs read access and returns `{ films }`. Each film has the record, `videoId`, `originalBytes`, `playbackBytes` (null when missing), `missingOriginal`, `missingPlayback`, `daysOverdue` (null unless keep-until has passed), `sets`, `reels` and `deletionPending`. Players do not receive `consentNote`. A set that names a film with no stored media appears with `missingOriginal: true`.

`PATCH /api/footage/{id}` needs admin. The body takes any of `name`, `recordedOn`, `teamReview`, `modelImprovement`, `publicDemo`, `consentNote` and `keepUntil`.

`GET /api/footage/{id}/deletion-preview?scope=` needs admin. It returns `files` (path and bytes), `bytes`, `reels`, `jobs`, `trackedRallies`, `positionEntries`, `sets`, `stays`, `blocked`, `resuming` and `digest`.

`DELETE /api/footage/{id}` needs admin. Body `{ videoId, scope, digest }`. `videoId` must repeat the id in the path, or the server answers 400. If the files, reels, live jobs or sets changed since the preview, the server answers 409 and deletes nothing.

`POST /api/footage/{id}/rebuild-playback` needs admin. It encodes the playback copy again from the original.

`POST /api/footage/{id}/carry-restriction` needs edit. Body `{ from }`. The web app calls it on relink. If the old film did not allow team review, the new film takes the same value. It never grants a permission.

## Deletion scopes

| Scope | Removes | Keeps |
| --- | --- | --- |
| `playback` | The playback copy. | The original. The server refuses this scope when the original is missing. |
| `reels` | Every reel made from the film. Cancels its reel jobs. | The original and the playback copy. |
| `film` | The film's folder, its reels, its uploaded suggestion files, its player tracks and manual position entries, and its footage record. Cancels its jobs. | Tagged contacts, scores, history, saved suggestions and playlists. |

The project is not changed. A set keeps its `videoId`, has no film and can be relinked. Saved suggestions hold times, labels and jersey readings, with no image data, so they stay.

A reel made by an earlier version may not record its film. It stays, and the preview says so. The same applies to suggestion files uploaded before this table.

Backups and downloaded copies are outside the app. Nothing is deleted when keep-until passes.

## Jobs and interrupted deletes

Before removing files, the server cancels queued jobs for the film and asks running ones to stop. It waits up to 20 seconds. If a job is still running, it answers 409 and deletes nothing. The cancel request stays.

The server then removes the database rows and writes the list of paths to `footage_deletions` in one transaction. It removes the files after that. If this fails or the process stops, `deletionPending` shows the scope. The admin opens the preview for the same scope and deletes again. The server does not finish a deletion on its own.

Every path must be inside `media/<id>`, `reels/<reel id>` or `uploads`. If a film folder is a link to somewhere else, the server refuses. A link inside a folder is removed without touching its target.

## Access and missing film

When team review is not `allowed`, a player gets 403 from `GET /api/video/{id}`, `GET /api/reel/{id}` and the reel manifest, and cannot make a reel from the film. While any film is restricted, a player also cannot open a reel that does not record its film. Coaches and admins keep access.

A missing playback copy answers 404 with a message that says whether to rebuild or relink. A missing original stops reel and suggestion jobs with a message that says to relink. An existing playback copy still plays.

## Backups

A backup holds `footage.json` with the records of the films the project uses. A restore writes them under the restored film ids. A `not_allowed` already on the destination for that film stays. A backup without `footage.json` restores as before.

A restore checks the project, history, `media.json`, `footage.json`, `proposals.json` and `positions.json` before it copies film or changes a record. A backup that fails a check answers 400 and changes nothing.
