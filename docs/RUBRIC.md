# Scoring rubric for reviewers

This rubric tells a reviewer what to record for each skill and how the scorer counts it. The counting rules come from [scoring/match_stats.md](../scoring/match_stats.md) and [scoring/match_stats.py](../scoring/match_stats.py). If this page and the code disagree, the code counts, and the page needs an update.

The rubric version is `club-1`. The scorer uses that string when a project has no `rubricVersion`, which is `DEFAULT_RUBRIC` in `match_stats.py`. A project can store another nonempty string. The report shows that string, but the counting rules stay the same. Save the version with each match.

## Verified plays only

A contact counts when its rally is confirmed and the winner is `home` or `away`. A replay gives no credit. An unconfirmed rally stays out of every total. A reviewer must store each outcome. The scorer never infers an ace, an assist or a miss from the order of contacts. See [Shared row rules](../scoring/match_stats.md#shared-row-rules).

Store outcomes in lowercase. An empty outcome means the reviewer has not decided yet. See [Outcome conventions](../scoring/match_stats.md#outcome-conventions-for-the-ui).

## The six skills

| Skill | Record | Outcomes that count | Notes |
| --- | --- | --- | --- |
| Attack | Hitter, phase, outcome, `linkedId` to the set | `kill`, `error`, `play` | `play` means the attack stayed in play. |
| Serve | Server, `type`, outcome | `ace`, `error`, `play` | `play` means the serve was in. |
| Reception | Receiver, `grade` 0 to 3, outcome | `play`, `error` | Grade 0 also counts as a reception error. |
| Set | Setter, `assist`, outcome, `linkedId` to the attack | `play`, `error` | Assist credit uses `assist`, not the outcome. |
| Dig | Defender, `opportunity`, `controlled`, `disputed`, outcome | `dig`, `play`, `error`, `miss` | `error` and `miss` are reviewer assigned misses. |
| Block | `blockCredit` for each blocker, outcome | `kill`, `play`, `error` | Credit uses `blockCredit`. |

Source: [Outcome conventions](../scoring/match_stats.md#outcome-conventions-for-the-ui) and the optional contact fields list below it.

## Reception grades

Grades are 0, 1, 2 or 3. A grade can be a number or a digit string.

- 3 allows all attack options.
- 2 limits the offense.
- 1 forces an out of system play.
- 0 is a reception error.

Grades 2 and 3 are positive receptions. The positive rate and the average grade use only graded receptions. A reception with no grade counts as unknown and stays out of both. Source: [Outcome conventions](../scoring/match_stats.md#outcome-conventions-for-the-ui). The code reads the grade in `_grade` and `_count_reception`.

## Digs, receptions and free balls

- A dig is a contact with skill `dig`. A reception is a contact with skill `reception`. The scorer counts each skill in its own function. A dig never carries a grade and never adds to reception counts.
- A dig counts as a success when its outcome is `dig` or `play`, or when `controlled` is true. A dig with outcome `error` or `miss` is a dig miss. A reception with outcome `error` or grade 0 is a reception error. A dig error does not count as a reception error.
- The success rate divides successful digs on dig opportunities by the dig opportunities. A dig opportunity is a dig with `opportunity` true. A disputed dig stays out of both numbers. A successful dig with no assigned opportunity counts in digs and stays out of the rate. See [Player row](../scoring/match_stats.md#player-row).
- The scorer has no free ball skill. Neither the spec nor the code says whether a free ball is a reception, a dig or neither. The club must decide that and record the decision in a new rubric version. Until then, this rubric does not assign a free ball to either skill.

## Assists

An assist needs a set contact with `assist` set to true. A set with no flag earns no assist. The scorer does not infer an assist from the attack that follows. See [Shared row rules](../scoring/match_stats.md#shared-row-rules) and [Outcome conventions](../scoring/match_stats.md#outcome-conventions-for-the-ui).

Do not mark every set as an assist. The assist flag belongs to a set that the reviewer judges as an assist. The scorer does not decide that judgment for the reviewer. Setters also get per player counts from the set contact, and a set linked to an attack adds to the setter's distribution. See [Player row](../scoring/match_stats.md#player-row) and [Breakdown items](../scoring/match_stats.md#breakdown-items).

## Solo and assisted blocks

Record one `blockCredit` for each blocker who takes part in a block. The allowed values are `solo`, `assist`, `touch`, `deflection` and `error`.

- A `solo` block adds one to block solos and one whole block share.
- An `assist` adds one to block assists and half a block share.
- A `touch`, a `deflection` and an `error` add nothing to block shares. Each has its own count.

Source: [Block shares](../scoring/match_stats.md#player-row) and `_count_block` in `match_stats.py`.

The scorer does not define when a block is solo or assisted. It reads the value the reviewer stores. The club has not set that definition in the code or in the spec. Until the club writes its definition here, do not use block shares in an official report.

## Kills off the block

A block contact with outcome `kill` is a kill off the block. If that contact is the last contact in a rally, the rally cause is `block` when the rally has no stored `cause`. The team that lost the point gets one `concededScoringBlocks`, and the rally counts under `pointsByCause` as `block`. Source: `terminal_point` and `_score_rally` in `match_stats.py`, and [Outcome conventions](../scoring/match_stats.md#outcome-conventions-for-the-ui) for the optional `cause` field.

The blocking team's front row table counts opponent attack kills and errors in the same rally. That table does not check whether the attack came off the block. The block contact itself adds to the player only through `blockCredit`.

## Point causes

A rally can store one `cause`. The allowed values are `kill`, `ace`, `block`, `attackError`, `serveError`, `receptionError`, `blockError`, `otherError` and `unknown`. Without a stored cause, the scorer reads the end of the rally. It uses a contact only when the contact already stores an outcome. Otherwise the cause is `unknown`.

One point has one cause. At most one player concedes it. An ace, a kill or a scoring block concedes no player point. When a team makes two errors in a row, only the first counts. See [Terminal point](../scoring/match_stats.md#terminal-point).

## Unknowns and empty denominators

- A contact with no player counts toward the team and goes to a row with `playerId` null. That row appears only when the team has an unknown credited contact in the current filter. A confirmed kill with no hitter still counts for the team and adds to `unknownHitterKills`.
- A blank attack or serve outcome counts as unknown and stays out of the rates that need a decided outcome. Serve-in rate uses only serves with a stored outcome.
- A reception with no grade counts as unknown and stays out of the graded rates.
- A dig with `opportunity` unset does not count as an opportunity. Unassigned plays and unset opportunities are reported separately.
- A rally that is not confirmed adds to `unreviewedRallies`. The report sets `partial` to true when any rally in scope is unconfirmed.
- An empty denominator gives no rate. The stored value is `null`, and the display value is `null`. A zero never stands in for a missing denominator.
- Display rounds half up to three places. A hitting percentage drops the leading zero, so `.313` and `-.125`. Other rates keep it, so `0.625`.

## Known gaps

These gaps come from reading the code and the spec. They are open.

- The digs total includes disputed digs and digs with no assigned opportunity. The success rate leaves both out.
- The free ball skill and the solo or assisted block definitions are not set. See the sections above.
