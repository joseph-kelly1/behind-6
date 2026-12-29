# Match statistics contract

`scoring.match_stats.match_stats(project, set_id=None, rotation_team="home", rotation=None)` returns one JSON object. The web report reads this object.

Pass `set_id` to limit the totals to one set. Omit it for the whole match. `rotation_team` is the reference side, `home` or `away`, and defaults to `home`. Pass `rotation` as `1` through `6` to keep only rallies whose reference team was in that pre rally rotation. Omit `rotation` for every rally.

The shared match report uses the same filters: `GET /api/match-report?rotationTeam=home&rotation=4` with optional `setId`. The server maps `rotationTeam` to `rotation_team` and `setId` to `set_id`. Full set scores and walk rows stay on the match report. Only `stats` is filtered.

The function is pure. It reads the project and does not write it. Existing MVP helpers in `scoring.stats` stay unchanged.

Substitution and libero tracking are out of scope. Starting lineups stay the six serving slots. First serve, rotation and court ends still drive the walk.

## Top level

```
{
  players: [ player row, ... ],
  teams: [ team row, ... ],
  partial: boolean,
  rubricVersion: string,
  rotationTeam: "home" | "away",
  rotation: 1 | 2 | 3 | 4 | 5 | 6 | null,
  rotationRows: [
    { rotation: 1, players: [ player row, ... ], teams: [ team row, ... ] },
    ...
    { rotation: 6, players: [ player row, ... ], teams: [ team row, ... ] }
  ]
}
```

`players` and `teams` use the selected rotation filter. Both teams are filtered by the reference team's pre rally rotation. Opponent attacks while home is in rotation four appear when `rotation_team` is `home` and `rotation` is `4`. Choose `rotation_team` `away` to use the opponent rotation as the reference.

`rotationRows` always holds six entries, rotations `1` through `6`, using the same reference team and the same player and team row format. Those six rows do not change when `rotation` selects one bucket. Adding the six rotation buckets recreates the unfiltered match or set totals for every count.

`partial` is true when any set in scope has `complete` false, or any rally in scope is unconfirmed, or any confirmed rally has no winner.

`rubricVersion` is `project.rubricVersion` when that field is a nonempty string. Otherwise it is `"club-1"`.

Optional `project.rules` is ignored for counting. It only produces warnings, described in [server/stage2.md](../server/stage2.md#competition-rules). Club interpretation lives in the rubric version.

## Shared row rules

Every player row and every team row uses flat camelCase keys. Nested objects appear only for breakdown lists. Each breakdown item is itself a flat object.

Counts are integers. Rates are fractions in `[0, 1]` or signed hitting percentages, stored at full precision, or `null` when the denominator is zero. Display strings use half up rounding to three decimal places. Hitting percentage display follows volleyball form: `.313`, `.000`, `-.125`. Other rates display with a leading zero: `0.625`. A null rate displays as `null`.

Unknowns stay out of grade and opportunity denominators. An empty denominator is unavailable, not zero.

Each row includes contributing rally IDs so the film view can open the plays behind a number.

Verified results only. A contact counts when its rally is confirmed and the winner is `home` or `away`. Replay rallies award no statistical credit. Unconfirmed rallies stay out of totals. Outcomes count only when a reviewer stored them. A lone serve tag cannot earn an inferred ace. A set does not earn an assist unless `assist` is true. A defensive miss counts only when a reviewer stored the miss. Starter inference is not used.

Unknown player credit rolls into a row with `playerId` null for that team. A confirmed team kill still counts for the team when the hitter is unknown.

Roster players appear even when every count is zero. Unknown rows appear only when that team has at least one unknown credited contact in the current filter.

## Outcome conventions for the UI

Store lowercase outcome words. Empty string means the reviewer has not stored a result.

| Skill | Verified outcomes | Notes |
| --- | --- | --- |
| attack | `kill`, `error`, `play` | `play` means the attack stayed in play. |
| serve | `ace`, `error`, `play` | `play` means the serve was in. |
| reception | `play`, `error` | Grade `0` also records a reception error. |
| set | `play`, `error` | Assist credit uses the `assist` boolean, not the outcome. |
| dig | `dig`, `play`, `error`, `miss` | `error` and `miss` are reviewer assigned misses. |
| block | `kill`, `play`, `error` | Solo or assist credit uses `blockCredit`. |

Grade is `0`, `1`, `2` or `3`, as a number or a digit string. Club reception scale: `3` allows all attacks, `2` limits the offense, `1` forces an out of system play, `0` is a reception error. Positive receptions are grades `2` and `3`.

Optional contact fields:

- `type`, `target`, `tempo`, `linkedId`: strings
- `assist`, `opportunity`, `controlled`, `disputed`: booleans
- `participants`: array of player IDs
- `blockCredit`: `solo`, `assist`, `touch`, `deflection` or `error`

Optional rally field `cause` is the single terminal point cause. Allowed values: `kill`, `ace`, `block`, `attackError`, `serveError`, `receptionError`, `blockError`, `otherError`, `unknown`. When `cause` is missing, the scorer uses the last contact only if that contact already stores a scoring outcome. It never infers an ace, assist or miss from contact order. The next section gives the full order.

## Terminal point

`scoring.match_stats.terminal_point(rally, loser)` picks the point cause and the one contact that concedes the point. The team rows, the player `pointsConceded` and `scoring.stats.verified_stats` all use it.

With a stored `cause`:

- `kill`, `ace`, `block` and `unknown` concede no player point. The receiver of an ace gets a reception error and no conceded point. A defender who misses a kill gets no conceded point.
- `attackError`, `serveError`, `receptionError` and `blockError` concede the point to the last error of that skill by the losing team. A reception graded 0 and a block with `blockCredit` `error` count as errors here.
- `otherError` concedes the point to the last set or dig error of the losing team.

Without a stored `cause`:

- The scorer looks at the errors at the end of the rally, made by the losing team with no other contact between them. Only the first of these successive faults counts. It sets the cause and concedes the point.
- If the contact before those errors is the winning team's stored ace, kill or scoring block, that is the cause and no player concedes.
- If the last contact is not an error by the losing team, it decides the cause as above and no player concedes.

## Pre rally state

Call `scoring.rotations.walk_set` for score, server and rotation before each rally. Pass the project when that helper accepts it. When walk rows include `homeLineup`, `awayLineup`, `near` and `serverPlayerId`, those values are used. Until that walk lands, match stats fills the same four fields from the starting six slots, `set.near` and `set.firstServer`.

A receiving win is a side out and rotates that team once. The side out counts under the receiving rotation stored before the point. A serving win keeps order. A replay leaves score and serve order unchanged and awards no credit. Unconfirmed rallies do not move the score.

At 12 to 12, a receive in rotation four that wins stays attributed to rotation four. The next serve starts in rotation five.

Optional `set.homeSetters` and `set.awaySetters` are 1 based setter slots. Optional `set.changes` may still record a side `switch`, a score `adjustment`, a `sanction` or a `checkpoint`. Those kinds can change ends or the score. They do not rewrite the starting six. Substitution, libero and return kinds are ignored.

A switch toggles `near`. An adjustment changes the score without rotating. A sanction awards a point to the other team. Default `delta` is 1. If the sanctioned team was serving, the other team gains serve and rotates once. A checkpoint writes the stored scorebook score and continues from that score.

Front row slots for a team at rotation `R` are the occupants of slots `R+1`, `R+2` and `R+3`, wrapping from 6 to 1. Slot `R` is the server in position 1.

Rotation breakdown lists sort from `1` through `6`.

## Player row

```
{
  team, playerId,
  attackAttempts, attackKills, attackErrors, attackPlays, attackUnknown,
  attackKillRate, attackHittingPct, attackKillRateDisplay, attackHittingPctDisplay,
  serveAttempts, serveAces, serveErrors, servePlays, serveUnknown,
  serveInRate, serveInRateDisplay, serveRun,
  receptionAttempts, receptionErrors, receptionGraded, receptionUnknownGrade,
  receptionGrade0, receptionGrade1, receptionGrade2, receptionGrade3,
  receptionPositive, receptionPositiveRate, receptionAverageGrade,
  receptionPositiveRateDisplay, receptionAverageGradeDisplay,
  setAttempts, setAssists, setErrors, setPlays,
  digs, controlledDigs, digMisses, digOpportunities, digOpportunityDigs, digUnknownOpportunities, digDisputed,
  digSuccessRate, digSuccessRateDisplay,
  blockSolos, blockAssists, blockTouches, blockDeflections, blockErrors, blockShares,
  blockSharesDisplay,
  pointsConceded,
  rallyIds, attackRallyIds, serveRallyIds, receptionRallyIds, setRallyIds, digRallyIds, blockRallyIds
}
```

Attack kill rate is kills divided by attempts. Hitting percentage is kills minus errors, then divided by attempts. For 14 kills, 4 errors and 32 attempts the stored value is `0.3125` and the display is `.313`.

Serve in rate is serves that were not errors, divided by serve attempts with a stored outcome. Serve run is the longest streak of consecutive confirmed rallies this player served and the serving team won, counted inside the current filter.

Reception positive rate is graded receptions at 2 or 3 divided by graded receptions. Average grade uses the same graded receptions.

A dig counts when the skill is `dig` and the outcome is `dig` or `play`, or when `controlled` is true. A controlled dig also requires `controlled` true. Dig success rate is `digOpportunityDigs` divided by `digOpportunities`. `digOpportunities` counts digs the reviewer marked `opportunity` true. `digOpportunityDigs` counts the successful ones among them. Disputed digs stay in `digDisputed` and out of both numbers. `digs` counts every successful dig, so it can be larger than the numerator. The rate cannot exceed 1.

Block shares equal solo blocks plus half of block assists. Touches, deflections and errors do not add shares.

`pointsConceded` counts confirmed opponent wins whose terminal cause is this player's stored error. One rally concedes at most one point to one contact. See [Terminal point](#terminal-point).

## Team row

```
{
  team,
  attackAttempts, attackKills, attackErrors, attackPlays, attackUnknown,
  attackKillRate, attackHittingPct, attackKillRateDisplay, attackHittingPctDisplay,
  serveAttempts, serveAces, serveErrors, servePlays, serveUnknown,
  serveInRate, serveInRateDisplay,
  opponentReceptionGraded, opponentReceptionAverageGrade, opponentReceptionAverageGradeDisplay,
  receptionAttempts, receptionErrors, receptionGraded, receptionUnknownGrade,
  receptionGrade0, receptionGrade1, receptionGrade2, receptionGrade3,
  receptionPositive, receptionPositiveRate, receptionAverageGrade,
  receptionPositiveRateDisplay, receptionAverageGradeDisplay,
  setAttempts, setAssists, setErrors, setPlays,
  digs, controlledDigs, digMisses, digOpportunities, digOpportunityDigs, digUnknownOpportunities, digDisputed,
  digSuccessRate, digSuccessRateDisplay,
  blockSolos, blockAssists, blockTouches, blockDeflections, blockErrors, blockShares,
  blockSharesDisplay,
  pointsScored, pointsConceded,
  sideOutAttempts, sideOuts, sideOutRate, sideOutRateDisplay,
  breakPointAttempts, breakPoints, breakPointRate, breakPointRateDisplay,
  firstAttackReceptions, firstAttackKills, firstAttackNoAttack, firstAttackConversion,
  firstAttackConversionDisplay,
  transitionAttempts, transitionKills, transitionKillRate, transitionKillRateDisplay,
  transitionKillsAfterDig,
  concededOpponentKills, concededAces, concededScoringBlocks, concededOtherErrors,
  defensiveOpportunities, defensiveDigs, defensiveSuccessRate, defensiveSuccessRateDisplay,
  defensiveDisputed, defensiveUnassigned,
  unknownHitterKills, unreviewedRallies, unknownContacts,
  homeSetters, awaySetters,
  rallyIds,
  attackByPhase, attackByRotation, serveByType, receptionByGrade,
  setByRotation, setByPassGrade, blockByFrontRow, pointsByCause, pointsByRotation
}
```

Team skill totals include unknown player contacts. Team rates are recomputed from team counts. They are never an average of player rates.

Side out rate is receiving rallies won divided by scored rallies received, including opponent service errors. Break point rate is serving rallies won divided by scored rallies served.

First attack conversion is kills on the receiving team's first attack divided by receptions that led to that attack. `firstAttackNoAttack` counts receptions that produced no attack. Those receptions stay out of the conversion denominator.

Transition kill rate is transition kills divided by transition attack attempts. Phase comes from the contact `phase` field. `transition` marks a transition attempt. `transitionKillsAfterDig` counts those transition kills in rallies where this team also recorded a successful dig.

When a serve is followed by an opponent reception with a stored grade, that grade feeds `opponentReceptionGraded` and `opponentReceptionAverageGrade` on the serving team.

Points conceded split opponent kills, aces and scoring blocks from this team's other errors. Each confirmed rally contributes one terminal cause.

Defensive success is successful digs divided by reviewer assigned playable opportunities. Disputed and unassigned plays are reported separately.

`unknownHitterKills` counts team kills whose hitter is unknown. `unreviewedRallies` counts rallies in scope that are not confirmed. `unknownContacts` counts confirmed non replay contacts with a null player.

`attackByRotation`, `setByRotation` and `pointsByRotation` use that team's own pre rally rotation. The top level rotation filter still uses `rotationTeam`.

## Breakdown items

Each breakdown list holds flat objects with the grouping key, the counts, the rate when one applies, and `rallyIds`.

- `attackByPhase`: `phase`, `attempts`, `kills`, `errors`, `hittingPct`, `hittingPctDisplay`, `rallyIds`
- `attackByRotation`: `rotation`, `attempts`, `kills`, `errors`, `hittingPct`, `hittingPctDisplay`, `rallyIds`
- `serveByType`: `type`, `attempts`, `aces`, `errors`, `inPlay`, `rallyIds`
- `receptionByGrade`: `grade`, `attempts`, `rallyIds` (`grade` may be null for unknown)
- `setByRotation`: `rotation`, `attempts`, `assists`, `rallyIds`
- `setByPassGrade`: `grade`, `attempts`, `assists`, `kills`, `rallyIds`
- `blockByFrontRow`: `playerId`, `solos`, `assists`, `touches`, `opponentKills`, `opponentErrors`, `rallyIds`
- `pointsByCause`: `cause`, `scored`, `conceded`, `rallyIds`
- `pointsByRotation`: `rotation`, `scored`, `conceded`, `rallyIds`

Setter and hitter attack outcomes appear on player rows through `linkedId` on the set contact. A set with `linkedId` pointing at an attack counts toward that setter's distribution. Assist credit still requires `assist` true.

## Coverage and corrections

Zero attempts, an unknown hitter and an unreviewed attack are different. The team row exposes all three.

Correcting a player, outcome or grade and calling `match_stats` again rebuilds every total from the stored project. Changing a player leaves a verified team point intact. Changing a kill to an error updates both teams and the contributing rally IDs once.

## Fixture

`fixtures.full_match.full_match_project()` returns a fictional importable match. `fixtures.full_match_expected` holds independent scorebook totals. Tests reconcile set scores, team measures, verified player stats and all six reference rotations, then apply edits and check coverage and unknowns.
