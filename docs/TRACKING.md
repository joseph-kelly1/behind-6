# Local tracking experiment

Tracking uses frame observations supplied as JSON. It leaves rallies, scores and player totals unchanged. Load a fictional example in Tracking or [extract observations from a short clip](OBSERVATIONS.md). Observation extraction can try an opt in local jersey template baseline. Treat its readings as provisional and review them.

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

Each switch controls work independently. Skill suggestions require the `playerTracking` switch. If tracking is off, the API skips association and returns a notice that skill suggestions are unavailable. Disabled suggestions report unavailable precision and coverage with zero misses. Jersey reading off means no jersey evidence is collected and no lineup identity can be assigned. Nothing is saved by evaluation.

## Offline check

Fetch `/api/tracking/fixtures`, enable the three switches, and post each fixture to `/api/tracking/evaluate`. Check that `fictional-clean` suggests the attack for `p1` and the dig for `p2`, reports one missed block, and gives 1.0 precision and coverage for attack and identity. Check that `fictional-obstruction` leaves the player unknown after conflicting jersey readings, records an observation gap reset, and reports one missed serve.

The fixtures are invented and do not establish model accuracy. Identity precision and coverage use only tracks with `truthPlayerId`. If a fixture has no labeled tracks, identity precision and coverage are unavailable. Skill precision and coverage use only events listed in `labels`. No network or paid provider is used by this experiment.
