# Officer guide

This guide is for a club officer who runs Behind 6 on a team computer, exports reports, and hands the match to the next officer. The app stays on the local machine. It needs no provider account and no network after the first dependency install.

## Start and work offline

From the repository root:

```sh
uv sync --python 3.13
(cd web && npm ci && npm run build)
uv run --python 3.13 uvicorn server.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). After that first install, unplug the network if you want a fully offline review. Manual tagging, scoring, reports, CSV export, backup and restore keep working with ball detection and rally suggestions switched off.

Match data lives in `data/` unless `BEHIND6_DATA` points at another folder. Keep team footage and backups off public commits.

## Club mode and local mode

Until an owner completes setup, the server stays in local mode. There is no signup. The caller has every right, including export, backup and restore.

Protected club mode starts after `POST /api/club/setup` with `{ clubName, name, password }`. The password must be at least 8 characters. The browser then keeps an HttpOnly cookie named `behind6_session`. Each club has its own isolated store under the data folder. A session is bound to one club. A member of one club cannot read another club's film, reports, project or backups.

`POST /api/login` takes `{ clubId, name, password }`. `POST /api/logout` clears the session. `GET /api/clubs` lists club names for the login screen.

`GET /api/session` reports the current mode, user, club, owner flag and policy.

Roles:

- An admin manages members, ownership, policy, backups and restore.
- A coach can review, upload, export reports and save the project.
- A player can read permitted film and reports. Player export stays off until an admin sets `playerExport` to true.

New clubs start with ball detection and rally suggestions on, and with player upload and player export off.

Policy switches live on `PATCH /api/policy` and require an admin. Manual review stays available when both analysis switches are off.

## Record who was on court

Start with the six players in serving order. In Review, select the first rally after a change. Under "Before this rally", choose the team and serving slot. Keep the original starting lineup intact.

* For "Substitute", choose the player coming in. For "Libero replace", choose the incoming libero.
* For "Return", choose the player leaving the court. The previous occupant takes the slot again.
* Choose "Add lineup change". Check the on court list and the server. If a change belongs to a different rally, remove it and add it before the correct rally.

For example, in the sample, substitute Casey Nguyen for Maya Chen in Harbor's first serving slot before the first rally. Select the second rally, choose "Return" in that slot and select Casey. Maya should occupy slot one again. Neither change advances the rotation.

Older lineup records marked inactive do not change the six on court. Check them against the scorebook before entering a replacement. Correct any conflicts in rally order. For local video analysis, [split the recording at lineup changes](OBSERVATIONS.md) and give each clip its first rally ID.

## Set the competition rules

Open **Team**. Under **Competition rules**, choose **Use NCAA women's indoor rules** or **Use FIVB indoor rules**, or type your league's values. Leave a field empty or on **Not set** to skip that check.

The app warns about too many substitutions, a player who returns for the wrong player, a libero in the front row or due to serve, and a set that ended before the winning score or continued after it. The warnings show under **Competition rules** and under **Complete set after score check**. They do not change the score or the stats, and you can still complete the set.

The presets do not check every rule. [The contract](../server/stage2.md#competition-rules) lists the values and what stays unchecked.

## Build and keep reels

In Report, set the named filter, then go to "Export library". Choose a clip mode. "Full rally" cuts each matching rally. "Each contact" cuts a short window around each matching contact. Set the seconds before and after, from 0 to 10, and choose "Queue reel". The server renders one reel at a time while you keep working. You can cancel a waiting or running reel and retry a failed one. If the server stops during a render, it starts that reel again when it next runs.

A reel is marked "Out of date" when a source rally or contact changed after the reel was made, for example a corrected boundary, winner or player. "Rebuild" makes a new reel from the same rallies with their current times and keeps the old one. Rebuild does not add rallies that now match the filter. Queue a new reel for that. "Delete" removes the reel file and never the match film. Reels made before the library existed show no status because the app did not record their rallies.

Backups do not include reels. Save the MP4 files you want to hand over.

An import is refused when the disk does not have room for the film and its playback copy, or when the app cannot decode the film. Free some space, or convert the film to MP4 (H.264), and import it again.

## Calibrate the camera

Calibration lets a click on the film become a position on the court. Open Review and use the Court calibration panel.

1. Choose "Mark four corners" when you can see all four floor corners. Click the near left, near right, far right and far left corners. Near means nearer to the camera.
2. Choose "Mark court lines" when a corner is outside the picture. Pick two lines that cross the court. The app starts with the near attack line and the net line, on the floor under the net. Click two points far apart on the left sideline, then two on the right sideline, then two on each cross line. "Undo last click" removes a click.
3. Check the yellow lines against the film. "Show court lines" hides or shows them. "Adjust corners" lets you drag a corner or move it with the arrow keys. Choose "Save corners" when the lines fit. You cannot drag a corner that is outside the picture. Choose "Mark court lines again" to change it.
4. Add check points where the lines cross. The panel shows the error for each one in metres and pixels. Without check points the error is not measured.
5. If the camera moves, pause at the first frame after the move and choose "Start a new calibration here" or "Start a new calibration here from lines".

To place a point, select a contact and choose "Click origin on video" or "Click end on video". For a hit in the air, click where the player left the floor. The app saves that as a takeoff estimate. To record where the ball was in the air, set the point type to "Ball in the air". The app keeps the pixel and does not turn it into a court position. "Mark origin unknown" and "Mark end unknown" clear a point.

If you change a calibration, the points that used it appear under "Needs review". They do not move. Open each contact, then choose "Recompute from the saved pixel" or "Keep".

## Read the court

The Court view draws the current set or the whole match. Filter by team, skill, hitter or player, rotation and whose rotation it is, phase, outcome, pass grade, attack type, players on court and kill kind. Pass grade means the grade of the reception that led to the attack on the same side. Ungraded means that reception has no grade. A clean floor kill has no recorded block touch. Save court filter keeps these choices under a name.

Full rally numbers the contacts of one rally and highlights the segment at the film time.

A square marks a block touch and a diamond marks a dig contact. To draw a point as approximate, open the contact in Review and check Origin is an estimate or End is an estimate. The path is then dashed and labelled estimate. A missing start or endpoint is labelled on the court. The app does not fill it in.

The table shows the number of attacks, how many have an endpoint and how many do not, the kills and the kill rate. Draw area lets you drag a rectangle. You can also type its four sides in metres. The result reads like this: 6 kills on 24 mapped attacks ending here, 25% of mapped attacks, 4 other attacks unmapped. An attack that touched a block and links to it ends at the block. A dig endpoint is where the dig was observed, not where the ball would have landed. Area metres follow team view, so the counts stay the same in camera view and after teams change ends. Counts use confirmed rallies only.

Select a path or a list entry to open its rally. The film plays the whole rally and pauses at its end. Open contact plays from one second before the contact to two seconds after and then pauses. Press Play, step or seek and the film no longer pauses by itself. If the browser blocks playback, the film waits at the start until you press Play. Show rally on court switches to full rally.

## Export a CSV report

`GET /api/export.csv` downloads the six skill team and player report. Optional query fields match the match report:

- `setId` limits the report to one set. An unknown set returns HTTP 404.
- `rotationTeam` is `home` or `away`. The default is `home`.
- `rotation` is `1` through `6`. Omit it for every rally.

The file uses the same verified totals as `scoring.match_stats`. It includes the selected player and team rows, all six rotation buckets, and the pre rally walk rows for score, server and rotation.

Cells that a spreadsheet might treat as a formula are prefixed so they stay text.

Admin and coach can export. A player can export only when `playerExport` is true. Local mode can export.

## Back up a club

`GET /api/backup` requires admin. Local mode can also download a backup.

Query field `includeMedia` is `true` or `false`. The default is `false`.

The response is a streamed ZIP with backup format version 1:

- `manifest.json` with format version, checksums and whether media is included
- `project.json` with the current project
- `history.json` with saved project snapshots
- `media.json` with film references, durations, frame times and checksums
- `footage.json` with each film's name, permissions, consent note and keep-until date
- `reports/match.json` and `reports/export.csv`
- original and playback film under `media/` when `includeMedia=true`

The archive does not include accounts, password hashes, sessions, membership, roles, ownership or policy.

Keep one backup with media for handoff, and keep a second copy of the original camera files if the ZIP would be too large to move.

## Restore a backup

`POST /api/restore` requires admin. Send multipart fields `file` and `revision`. `revision` must be the current project revision. A stale revision returns HTTP 409 and leaves the saved project unchanged.

On success the server returns the restored project with `revision` incremented by one.

Restore reads the ZIP by member name. It rejects path traversal, unexpected files, checksum mismatches, missing project data and damaged archives. A rejected restore does not overwrite the current project.

Restore replaces that club's project events and, when the archive includes media, film files. Membership, roles, ownership and policy stay as they were. Earlier history on the destination club stays in place with its original edit times and revision numbers. Imported historical entries keep the edit times stored in the ZIP when those times are present. If an imported revision number is already used, that snapshot is kept under an unused earlier history revision and still keeps its original edit time. The restore remains the latest history revision. Older backups without those times still restore. The restore itself is saved as a new revision with a fresh timestamp.

Film IDs are remapped when a destination already holds a different file under the same ID. That keeps one club from picking up another club's footage.

## Relink missing film

A backup with `includeMedia=false` restores scores, timestamps, grades and links, but it does not carry the video bytes. If a set then has no playable file, import the original recording with `POST /api/video` and save the new `videoId` on the set. The existing relink flow is unchanged.

Deleting a playback copy never deletes the original. If the original is missing, restore from a media backup or relink the camera file. A restore brings back the film records in the backup. A team review refusal that this computer already has for a film stays.

## Film permissions and deletion

Open Backup and find "Film storage and permissions". Each film shows its size, the sets that use it, its reels and three permissions: team review, model improvement and public demo.

An admin records what people agreed to with "Edit record". "Not recorded" counts as no. A new import allows team review only. If team review is not allowed, players cannot watch the film or its reels. Coaches and admins still can. The app has no model improvement or public demo feature yet, so it only records those answers.

A keep-until date does not delete anything. The list shows how many days a film is past it.

To free space or remove film, choose one of three actions. Each shows the files that will go and what stays before you confirm.

- "Delete playback copy" keeps the original. "Rebuild playback" makes the copy again.
- "Delete reels" removes the reels made from the film.
- "Delete film" removes the original, the playback copy, the reels and the uploaded suggestion files. Tagged contacts, scores and history stay. The sets that used the film show no film until you relink one.

The app cannot delete backup ZIPs or files that someone downloaded. Delete those yourself. If a deletion stops partway, choose "Finish deletion".

A relinked film is a new record. It keeps a team review refusal from the old one. Enter the other answers again.

## Handoff to the next officer

1. Finish the score check and mark each reviewed set complete. Wait for the saved revision in the footer.
2. Export the report as CSV. Compare it with the scorebook and note one late contact time.
3. In Backup, check "Include media in the ZIP" and choose "Download backup ZIP". This archive covers the active match and its history. Export the season separately in Season. Keep both files private.
4. On a [clean install](INSTALL.md), have the incoming officer create their own admin account in Team. In Backup, acknowledge the replacement and select the archive under "Restore backup ZIP".
5. In Season, restore the season file into the empty season. Check the tournament names, match count and player totals. The season file carries no film. Keep an archive with media for each match you want to reopen.
6. Open the late rally in Review. Check the film time, scores, grades and court links against the outgoing copy. Download the CSV again and compare the totals.
7. Check the destination members and analysis settings. The match archive and season file exclude logins, analysis settings and provider permissions. Leave external summaries disabled until the incoming officer has checked the club's grants, spending limits and server configuration.
8. After the restore check, transfer ownership if needed and revoke old access.

If the incoming computer already has a club, restore into that club as an admin. Do not unpack the ZIP by hand into another club's data folder.

## Working without models

Turn ball detection and rally suggestions off on the policy page, or leave them off for a new workflow that starts from manual cuts. Tag rallies, confirm winners, grade the six skills and export the same CSV. Backup and restore do not need a model file.

## Limits

The club pilot runs on one computer. Rules warnings cover only the rules listed in [Set the competition rules](#set-the-competition-rules), so check substitutions against the competition's rule book. Tracking leaves match totals unchanged. Jersey readings are provisional. The [provider simulation](PROVIDERS.md) runs locally. An optional external summary sends rally and contact counts to OpenAI after a coach confirms the request. It sends no film or player names.
