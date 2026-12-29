# Behind 6 Stage 2 contract

This file is the shared Stage 2 contract for match stats, rotations, score changes and edit history. The first demo contract in `server/contract.md` still applies. Stage 2 adds optional fields and new endpoints. Old version 1 projects stay valid. Unknown extra keys on the project, sets, rallies, contacts and changes are preserved on save.

The server worker owns `server/`, `scoring/rotations.py` and rotation tests. The stats worker owns `scoring/match_stats.py`, its tests and fixtures. The web worker owns `web/`.

The six starting slots keep their serving order throughout the set. A lineup change with `lineupVersion: 1` can change a slot's occupant. Older substitution, libero and return records without this field stay on the project and have no effect on the walk.

## Compatibility

`GET /api/project`, `PUT /api/project` and `GET /api/report?setId=ID` keep their Stage 1 shapes. Report rows may include extra keys. A stale `revision` still returns HTTP 409 with `{detail, revision}`. `PUT` still increments `revision` by one and still forces `version` to 1.

Lineups remain the starting six occupants in serving order. `homeRotation` and `awayRotation` remain the starting rotations. `firstServer` and `near` remain the starting server and camera side. Derived scores, rotations and sides come from the walk. Do not rewrite starting lineup fields.

## Optional project fields

```
rules?: object
rubricVersion?: string
```

`rules` is preserved when present. It may hold the competition rules below. It may also hold other keys, which the app keeps and does not read.

## Competition rules

Every field is optional. A missing field or `null` means "not set", and nothing is checked for it. `PUT /api/project` returns HTTP 400 when a listed field has another type or is too small.

| Field | Value | Check |
| --- | --- | --- |
| `pointsToWinSet` | whole number, at least 1 | Set ended before the winning score, or play continued after it |
| `pointsToWinDecidingSet` | whole number, at least 1 | The same, for the deciding set |
| `winBy` | whole number, at least 1 | Lead needed to win a set |
| `pointCap` | whole number, at least 1 | The first team to reach it wins the set, whatever `winBy` says |
| `setsInMatch` | whole number, at least 1 | Names the deciding set |
| `substitutionsPerSet` | whole number, 0 or more | Substitutions by one team in one set |
| `reentryOnlyForReplacedPlayer` | boolean | A player who left may only swap back with the same player |
| `liberoMayServe` | boolean | `false` warns when the libero is due to serve |
| `liberoBackRowOnly` | boolean | `true` warns when the libero is in the front row |

Warnings never change a score, a rotation or a stat. `scoring.rules.rule_warnings(project, set_id=None)` and `ruleWarnings` in `web/src/domain/rules.ts` compute them from the score walk. The walk lists the lineup changes it applied in `lineupEvents`. A change that the walk rejects is a conflict and is not counted.

How the checks read the rules:

- A substitution is an applied `substitution` or an applied `return` that undoes one. Libero swaps do not count.
- The deciding set is the set whose position in `project.sets` equals `setsInMatch`. Without `setsInMatch`, every set uses `pointsToWinSet`. The deciding set is not checked against `pointsToWinSet` when `pointsToWinDecidingSet` is missing.
- Without `winBy`, the app cannot tell when play should have stopped, unless a team reached `pointCap`.
- A set counts as ended early only when it is marked complete.
- The libero checks read confirmed rallies only. Each libero stay gives at most one warning of each kind.

Each warning is `{ code, setId, rallyId, team, message }`. `rallyId` and `team` can be `null`. The codes are `excessSubstitution`, `illegalReentry`, `liberoFrontRow`, `liberoServe`, `playAfterSetWon` and `setEndedEarly`.

The web app offers two presets. A preset replaces the fields above and keeps other keys.

| Field | NCAA women's indoor | FIVB indoor |
| --- | --- | --- |
| `pointsToWinSet` | 25 | 25 |
| `pointsToWinDecidingSet` | 15 | 15 |
| `winBy` | 2 | 2 |
| `pointCap` | not set | not set |
| `setsInMatch` | 5 | 5 |
| `substitutionsPerSet` | 15 | 6 |
| `reentryOnlyForReplacedPlayer` | false | true |
| `liberoMayServe` | true | false |
| `liberoBackRowOnly` | true | true |

Neither competition caps the score, so the presets leave `pointCap` unset. These rules are not checked:

- NCAA: a player who returns must take the same place in the serving order, and the libero may serve in only one place in the serving order.
- FIVB: a starter may leave and return once per set, and a substitute may enter once per set.
- Both: the other libero replacement rules, such as the rally that must be played between two libero replacements.

Check the current rule book for your season before you rely on a preset.

## Optional set fields

```
homeSetters?: number[]
awaySetters?: number[]
changes?: Change[]
```

Setter values are 1 based slot numbers. One or two setters are allowed.

Each remaining change applies before the rally named by `rallyId`, in array order:

```
{
  id: string,
  rallyId: string,
  kind: "switch" | "adjustment" | "sanction" | "checkpoint" | "substitution" | "libero" | "return",
  lineupVersion?: 1,
  team?: "home" | "away",
  slot?: number,
  playerId?: string,
  delta?: number,
  homeScore?: number,
  awayScore?: number,
  reason?: string
}
```

- `switch` toggles `near`.
- `adjustment` changes the score without rotating. Use `team` plus `delta`, or set `homeScore` and `awayScore`.
- `sanction` awards a point to the other team. Default `delta` is 1. If the sanctioned team was serving, the other team gains serve and rotates once.
- `checkpoint` records the scorebook score before that rally. If the walked score differs, the set reports a conflict and then continues from the checkpoint score.

### Lineup changes

Include `lineupVersion: 1`, the team, a serving slot numbered 1 through 6 and a player ID on that team's roster. The named rally must belong to the set. Apply changes before deriving the server for that rally. A lineup change does not award a point or advance either rotation.

| Kind | Which player does `playerId` name? | Effect |
| --- | --- | --- |
| `substitution` | Incoming player | Record the previous occupant and place the incoming player in the slot. |
| `libero` | Incoming libero | Record the previous occupant. Only one libero can be active for a team at a time. |
| `return` | Player leaving the slot | Restore the player whom the current occupant replaced. |

The walk reports conflicts for duplicate occupants and unmatched returns. An invalid change leaves the affected lineup unchanged. Track players separately for each team, even if both rosters use the same local IDs.

A receiving win is still a side out and rotates that team once. The side out counts under the receiving rotation before the point. A serving win keeps order. A replay leaves score and serve order unchanged and does not advance rotation. Unconfirmed rallies do not move the score.

If a winner is corrected, later scores and rotations are recomputed from the starting fields until the next checkpoint. Conflicts stay on the match report. Rally, contact and change IDs stay as saved.

At 12 to 12, a receive in rotation four that wins stays attributed to rotation four. The next serve starts at 13 to 12 in rotation five. A replay does not advance that rotation.

## Optional rally and contact fields

`rally.cause` may be a string. It is the terminal point cause when a reviewer records one.

Contacts may also carry:

```
type?: string
target?: string
tempo?: string
linkedId?: string
assist?: boolean
opportunity?: boolean
controlled?: boolean
participants?: string[]
blockCredit?: "solo" | "assist" | "touch" | "deflection" | "error"
disputed?: boolean
```

`participants` is a list of player IDs. Extra contact keys stay on save.

`PUT /api/project` and restore refuse with a message any body that `web/src/schema.ts` cannot load. That includes a required key that is missing, true or false in a number field, a number that is not finite anywhere in the body and text that is not valid Unicode.

## Camera calibration

A set can carry `calibrations?: Calibration[]`. Each one applies from `start` seconds of film until the next one starts.

```
{
  id: string,
  start: number,
  corners?: [[x, y], [x, y], [x, y], [x, y]],
  points?: [{ pixel: [x, y], court: {x, y} }, x4],
  width: number,
  height: number,
  version: number,
  checks?: [{ pixel: [x, y], court: {x, y}, name?: string }],
  error?: { pixels: number, metres: number } | null,
  earlierFilm?: boolean
}
```

Each calibration holds `corners` or `points`, never both. Both use source film pixels, and `width` and `height` are the film's picture size. A pixel may be outside the picture.

`corners` are in near left, near right, far right, far left order. They map to (0, 0), (9, 0), (9, 18) and (0, 18). "Mark four corners" saves this form. "Mark court lines" saves it too when it can.

`points` are saved when a corner is behind the camera or more than ten picture widths out. They are where the two sidelines cross two court lines. `court` is in metres, in the order (0, a), (9, a), (9, b), (0, b), with a < b taken from 0, 6, 9, 12 and 18.

Either form gives four pixels and four court positions, so one homography reads both:

```python
if "points" in calibration:
    pixels = [p["pixel"] for p in calibration["points"]]
    court = [(p["court"]["x"], p["court"]["y"]) for p in calibration["points"]]
else:
    pixels = calibration["corners"]
    court = [(0, 0), (9, 0), (9, 18), (0, 18)]
# H maps a film pixel to court metres.
H = cv2.getPerspectiveTransform(np.float32(pixels), np.float32(court))
```

A pixel is on the floor when its homogeneous `w` under `H` has the same sign as the `w` of the mean of the four `pixels`.

`error` is the average over the check points and is null without them. `version` rises when the corners, points or picture size change.

The server applies the same quadrilateral rule to the four pixels of either form. It rejects repeated pixels, three in a line, pixels out of order, numbers that are not finite, duplicate calibration ids in a set and a start time outside the film.

Relinking a set to other film keeps its calibrations and sets `earlierFilm: true` on them. The app does not use a marked calibration for the court lines or for placing points, and saved video points read `needsReview`. The reviewer confirms them all with one button, which suits a relink of the same film, or removes them. A calibration stays marked when the new picture size differs or it starts after the new film ends. The server accepts any start time on a marked calibration, so a shorter film never blocks a save.

A contact can carry `originSource`, `endSource` and `ballSource`:

```
{
  pixel: [x, y] | null,
  time: number,
  pointType: "floor" | "takeoff" | "ball",
  from: "videoClick" | "courtClick",
  calibrationId: string | null,
  calibrationVersion: number | null,
  review: "placed" | "needsReview" | "kept",
  keptFor?: { id: string, version: number } | null
}
```

A point with `estimated: true` is a takeoff estimate. `ballSource` holds the pixel of a ball in the air. The app never maps it onto the floor. `review` becomes `needsReview` when the calibration covering that film time is no longer the one that produced the point. The coordinate stays as saved until a reviewer recomputes it. `keptFor` names the calibration the reviewer saw when choosing Keep.

## Match report

`GET /api/match-report` covers the full match. Optional query fields:

- `setId`: limit set rows to one set. Unknown `setId` returns HTTP 404.
- `rotationTeam`: reference side, `home` or `away`. Defaults to `home`. Any other value returns HTTP 400.
- `rotation`: `1` through `6`. Omit it for every rally. Any other value returns HTTP 400.

```
{
  sets: [{
    id,
    homeScore,
    awayScore,
    rows,
    conflicts: string[],
    complete
  }],
  stats,
  warnings
}
```

Each row extends a Stage 1 report row:

```
{
  rallyId, homeScore, awayScore, server, homeRotation, awayRotation,
  homeLineup: string[],
  awayLineup: string[],
  near: "home" | "away",
  serverPlayerId: string | null
}
```

Scores, rotations, lineups, `near` and `serverPlayerId` are the values before that rally, after applying its changes. Each row's `homeLineup` and `awayLineup` list the current occupants of the six slots. `serverPlayerId` is the occupant of the serving slot.

Full set scores and walk rows stay on the match report. Rotation filters apply only to `stats`.

`stats` is `scoring.match_stats.match_stats(project, set_id=None, rotation_team="home", rotation=None)` returned unchanged. The server maps `setId` to `set_id` and `rotationTeam` to `rotation_team`. Omit `setId` to pass `set_id=None`. Omit `rotation` to pass `rotation=None`.

`players` and `teams` inside `stats` use the selected rotation filter. Both teams are filtered by the reference team's pre rally rotation. Opponent attacks while home is in rotation four appear when `rotationTeam` is `home` and `rotation` is `4`. Choose `rotationTeam=away` to use the opponent rotation as the reference.

`stats.rotationRows` is `[{rotation, players, teams}, ...]` with six entries for rotations 1 through 6. Those rows use the same reference team and the same player and team row format. They do not change when `rotation` selects one bucket.

Keep film links on contributing rally IDs. Empty denominators stay unavailable.

Until the stats module accepts the rotation keyword arguments, the server still calls that signature. If the module is missing, `stats` is `null`.

`GET /api/report?setId=ID` still returns Stage 1 keys. Its rows come from the same walk, so they include the new row keys.

`warnings` is the list of [competition rule](#competition-rules) warnings for the sets in the report.

## History

Every successful `PUT /api/project` stores the saved snapshot in the same SQLite transaction as the project row.

`GET /api/history` returns `{ revisions: [{ revision, createdAt, summary }] }` newest first.

`GET /api/history/{revision}` returns the full project snapshot for that revision. Unknown revisions return HTTP 404.

Restore by reading a snapshot and sending it through the existing `PUT /api/project` with the current revision. That creates a new revision. History survives restart.

An existing install migrates in place. Current project, media and reels stay. The current project is copied into history if that revision is missing.

## Walk helper

`scoring.rotations.walk_set(set_obj, project=None)` still returns `rows`, `homeScore`, `awayScore`, `homeRotation`, `awayRotation` and `server`. It also returns `conflicts`, `near`, `homeLineup` and `awayLineup` for the state after the last rally. `lineupEvents` lists the applied lineup changes as `{ changeId, rallyId, team, slot, kind, playerIn, playerOut }`, where `kind` is `substitution`, `libero` or `liberoReturn`.

Callers that only read Stage 1 keys keep working. `walk_set(set_obj)` remains valid.
