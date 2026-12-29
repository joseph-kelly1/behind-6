# Local tracking experiment

Tracking uses frame observations supplied as JSON. Evaluating them leaves rallies, scores and player totals unchanged. A reviewer can save the suggestions and decide each one. Load a fictional example in Tracking or [extract observations from a short clip](OBSERVATIONS.md). Observation extraction can try an opt in local jersey template baseline. Treat its readings as provisional and review them.

To follow players on the match film itself, see [player positions](POSITIONS.md). It uses the same player tracking and jersey reading switches.

## Routes

All routes use the app's normal session access rules. Coaches and admins can run evaluation. Only admins can change switches in club mode. Local mode uses the local administrator context. Data lives in each store's `app.sqlite` database, so club settings do not cross between clubs.

| Method and path | Access | Purpose |
| --- | --- | --- |
| `GET /api/tracking/settings` | Read | Return `enabled` and `reviewOnly`. |
| `PATCH /api/tracking/settings` | Admin | Update any subset of `playerTracking`, `jerseyReading`, and `skillSuggestions`. All start off. |
| `POST /api/tracking/evaluate` | Review | Process one observation fixture and return tracks, provisional suggestions, and skill evaluation. At least one switch must be on. |
| `GET /api/tracking/fixtures` | Read | Return invented examples for offline evaluation. |

The evaluate body has this shape:

```json
{
  "players": [{"id": "p1", "name": "Ari", "number": "7"}],
  "lineup": [{"id": "p1", "jersey": "7"}],
  "frames": [
    {"time": 1.0, "detections": [{"box": [90, 90, 110, 110], "jersey": "7", "jerseyConfidence": 0.8}]}
  ],
  "events": [
    {"id": "e1", "time": 1.0, "ball": [100, 100], "cue": "ball_contact", "candidateSkill": "attack"}
  ],
  "labels": [{"eventId": "e1", "skill": "attack", "playerId": "p1"}]
}
```

`box` and `ball` use pixels in the same frame coordinate system. Frame and event times use seconds from the start of the source. `jerseyConfidence` is between zero and one. The supported cue values are `ball_contact`, `serve_motion`, and `near_ball`. Supported skills are attack, serve, reception, set, dig, and block. Put ground truth only in `labels` for skill evaluation. Optional `truthPlayerId` on a detection is used only for identity evaluation. Neither label source affects tracking or suggestions.

The tracker links detections in consecutive frames by nearest center, up to 110 pixels. A gap starts a new track and reports an `observation_gap` reset when a nearby prior track exists. Jersey readings use confidence weighted votes across a track. The winning jersey must appear exactly once in the active lineup. Otherwise the player stays unknown. This small baseline does not handle camera motion, crossings, persistent occlusion, or substitutions supplied as time changes. Split a fixture at a lineup change and pass the active lineup for each part.

Skill suggestions require an observable event cue, ball point, and a tracked player center within the event radius. They use the nearest lineup matched track. They do not read labels. Evaluation compares suggestions with the separate labeled events and reports suggested count, true positives, false positives, precision, coverage, and misses for each skill. Empty precision or coverage denominators return `null`.

Each switch controls work independently. Skill suggestions require the `playerTracking` switch. Saving suggestions requires both switches. Turning a switch off later does not remove saved suggestions, and a reviewer can still decide them. If tracking is off, the API skips association and returns a notice that skill suggestions are unavailable. Disabled suggestions report unavailable precision and coverage with zero misses. Jersey reading off means no jersey evidence is collected and no lineup identity can be assigned. Nothing is saved by evaluation.

## Saved suggestions

After an evaluation, "Save suggestions for review" stores each contact suggestion in the club's `proposals` table, apart from the project. The server runs the evaluation again from the posted observations, so a client cannot write its own suggestion. Each row keeps the set, rally, model name and version, input digest, proposed values, confidence, evidence, status, reviewer, decision time, final values and creation time.

Saving the same observations twice adds no rows. A suggestion of the same skill within 0.25 seconds of a decided one is not saved again, so a rerun does not reopen a decision.

All routes need review access. Players get 403.

| Method and path | Purpose |
| --- | --- |
| `POST /api/proposals` | Body `{setId, fixture, side?, camera?, offset?}`. `side` names the team in the observations. `offset` is the clip's start in the set film, in seconds. |
| `GET /api/proposals` | Filter by `setId`, `status` and `skill`. Open rows with a disagreement come first, then the lowest confidence. |
| `GET /api/proposals/metrics` | Results per camera label and skill. Accepts `setId`. |
| `POST /api/proposals/{id}/decide` | Body `{decision: "accept" or "reject", revision?, time?, skill?, team?, playerId?, reopenRally?, seconds?}`. |
| `POST /api/proposals/undo` | Body `{setId, revision}`. Undoes the most recent decision in that set. |

The queue marks three disagreements: jersey readings on the player conflict, two suggestions describe one contact differently, or a tagged contact within 0.25 seconds says something else.

### What accepting does

Accepting adds one contact to the rally that holds its time. The server saves the project revision and the decision in one database transaction. A stale `revision` returns the usual 409 body, and neither changes.

The contact keeps `proposalId`. Its outcome is `unknown`, with no assist and no linked contact. It earns no kill, ace, assist or successful dig. A reviewer picks the outcome in Review.

A confirmed rally returns to unconfirmed, and its set returns to incomplete. Its point and contacts leave the confirmed totals until a reviewer confirms it again. The server refuses the accept unless the request sends `reopenRally: true`. The queue shows this warning on the suggestion before the reviewer accepts.

A suggestion whose time falls in no rally stays open. Rejecting changes nothing in the project. A reviewer can change the time, skill, team or player before accepting, including to an opponent or an unknown player. The server records that decision as `edited`.

Undo removes the added contact and reopens the suggestion. It confirms the rally again only when the set then matches what it was before the accept. Accepting or undoing clears the Review undo list, because the server already saved a newer revision.

### Results

Precision is the share of decided suggestions accepted unchanged, compared with the 90 percent pilot target. Below 20 decisions for a camera and skill, the verdict reads "not enough reviewed suggestions". Missed counts tagged contacts that no open, accepted or edited suggestion of the same skill covered within 0.5 seconds, inside the observed time range. A rejected suggestion covers nothing. If a reviewer rejects a suggestion and tags a contact of that skill at that time by hand, the report counts one rejected and one missed. It includes contacts tagged before the suggestions were saved. Median seconds counts the time from first focusing a suggestion to deciding it. These numbers describe one club's reviewed suggestions and camera labels.

### Backup

A backup includes suggestions and decisions in `proposals.json`. Restoring it replaces the club's suggestions. Restoring an older backup without that file leaves the current suggestions in place. A version of Behind 6 without this file cannot read a newer backup.

## Offline check

Fetch `/api/tracking/fixtures`, enable the three switches, and post each fixture to `/api/tracking/evaluate`. Check that `fictional-clean` suggests the attack for `p1` and the dig for `p2`, reports one missed block, and gives 1.0 precision and coverage for attack and identity. Check that `fictional-obstruction` leaves the player unknown after conflicting jersey readings, records an observation gap reset, and reports one missed serve.

The fixtures are invented and do not establish model accuracy. Identity precision and coverage use only tracks with `truthPlayerId`. If a fixture has no labeled tracks, identity precision and coverage are unavailable. Skill precision and coverage use only events listed in `labels`. A skill with no labels reports unavailable precision and coverage and counts no false positives. No network or paid provider is used by this experiment.

The switches for player tracking, jersey readings and skill suggestions are separate. Ball detection and rally suggestions have their own club switches. This version has no path estimation, so it has no switch for it.
