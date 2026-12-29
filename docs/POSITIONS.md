# Player positions

The app can follow the players on the camera's side of the net through each rally of a set. It shows where the six were at the serve and where they moved, and it names them. A player with no jersey number still gets a court position from the rotation. You can correct any name by hand.

## Set up

1. Install the models once: `.venv/bin/python -m vision.models`. The app never downloads them by itself. They go in the `models` folder. Set `BEHIND6_MODELS` to use another folder, for example in a container where the app folder is read only.
2. Open Tracking and turn on **Player tracking**. An administrator changes this switch in club mode. **Jersey reading** lets the app use the numbers it reads.
3. [Calibrate the camera](OFFICER.md#calibrate-the-camera) at or before the first rally. Rallies that start before the first calibration are skipped.
4. Enter each team's lineup, rotation and camera side, and cut the rallies.
5. In Tracking, press **Track players in this set**.

Tracking runs as a background job. You can cancel it, and the rallies it finished are kept. Running it again reads only the rallies whose times, camera side or calibration changed. Coaches and admins can use it. Players cannot.

## Read the result

Pick a rally. The film shows a box and a name on each tracked person. The court diagram shows six dots that move with the film.

| Words in the list | Meaning |
| --- | --- |
| Read the number | The app read the jersey number. |
| From the rotation and clothes | The rotational order and the clothes named the player. |
| Entered by you | A coach or admin entered the name or the place. |
| Not seen | The film did not show the player at the serve and nobody entered a place. |
| Check this | Another name fits almost as well. |

A hollow dot marked "not seen, usual place" is the usual place for that court position. The app did not measure it. "Last seen here" means the app lost the player after that point.

Names are worked out from the saved match each time. A lineup or rotation edit takes effect at once, with no film work.

## Correct a name

Choose the right player in **Correct who this is**, next to a player or an unnamed person. Choose **Not a player** for a referee or a bench player. **Clear my entry** removes what you entered. A name you enter also helps the app recognize that player in the other rallies.

For a player the film does not show at the serve, often the server behind the camera, press **Place on the court**. Click where they stood, or type the two distances.

## Limits

* It tracks one team, the one on the camera's side of the net.
* The camera may turn but must not move. A moved camera needs a new calibration.
* A player hidden behind a teammate keeps the last place the app saw in the 1.6 seconds before the serve. If the app did not see them then, names from the rotation alone read "Check this".
* When your team serves, the players bunch at the net and the server is often behind the camera. Expect more "Check this" and "Not seen" in those rallies.
* A small or turned number often cannot be read. The rotation then decides, and it can swap two players.
* A bystander standing behind the end line can be taken for a server who is off camera.
* A manual name is tied to a place and time. After you change a calibration and track again, check the names you entered.
* The serve time is the rally's tagged serve contact. Without one it is the rally start.

## What one real match showed

We checked one set of club film: a phone behind the end line, 1080p, with two players in plain shirts. These figures come from the same film we used to adjust the settings, so expect other film to do worse.

At 19 rally starts we hid one player's number at a time, then compared the name with the number or shirt colour on the film. That gave 62 names to check.

| Result | Names |
| --- | --- |
| Right and clear | 45 |
| Right, marked "Check this" | 9 |
| Wrong, marked "Check this" | 2 |
| Wrong and clear | 0 |
| No name given | 6 |

The rotation at each start was the one that best fit the numbers on the film. In the app it comes from your lineup and scores, so a wrong score or lineup gives wrong names.

## Stored data

Tracks and manual entries stay in the store's `app.sqlite`. They hold times, court positions, boxes, jersey readings and clothing colours, with no pictures. A backup carries them in `positions.json`. Deleting a film deletes its tracks and entries.

## Routes

Every route needs a coach or admin. Local mode has full rights.

| Method and path | Purpose |
| --- | --- |
| `POST /api/jobs` with `{ "kind": "positions", "setId" }` | Track the set. Needs the player tracking switch. |
| `GET /api/positions?setId=` | Return every rally with its status and names, without samples. |
| `GET /api/positions/rally?setId=&rallyId=` | Return one rally with each person's samples. |
| `PUT /api/positions/entries` | Save a name or a place. A new one replaces the one it corrects. |
| `DELETE /api/positions/entries/{id}` | Remove an entry. |

A rally is `{ rallyId, number, start, end, serve, team, serving, status, reason, players, others }`. `status` is `ready`, `outOfDate`, `missing` or `skipped`. Each of the six `players` is `{ playerId, position, source, clear, at, usual, seenAtServe, anchor, entryIds }`. `at` is the place at the serve, or null. Each of the `others` is `{ trackId, anchor, notPlayer, entryIds }`. The rally route adds `path`, a list of `[seconds, court x, court y, box x1, y1, x2, y2]`.

An entry body is `{ setId, rallyId, kind: "name", time, x, y, playerId }`, where `time`, `x` and `y` come from the person's `anchor` and a null `playerId` means not a player. A place is `{ setId, rallyId, kind: "spot", playerId, x, y }`. Court `x` runs from -3 to 12 and `y` from -5 to 23.
