# Behind 6 implementation plan

Open-source volleyball film and statistics for indoor teams.

## The first match

An outside hitter asks, "Where did we keep giving up points in rotation four?" An officer selects the opponent's attacks, filters to our fourth rotation and chooses kills. The player selects a line on the court and sees the play, starting with the serve. A teammate spots a block touch, adds it and corrects the path. The report updates for everyone.

**First release.** One club can import a full match, cut dead time, confirm both teams' scoring plays, review all six skills for its own players and export film. A team can use the full workflow with external processing disabled. The club controls who can see footage.

**Working assumptions.** One fixed end-line camera records indoor sixes. A scorer knows the lineup and can check questionable plays. Opponent names and jersey numbers are optional. The initial application runs on a team computer. Other teams can run their own copy.

### What to prove first

1. An officer can import one set, mark rallies, record the two starting sides and enter the lineup. The final score matches the scorebook.
2. Players can find their attacks and digs, switch between scored and conceded points and watch the exact play behind any statistic.
3. A reviewer can correct a player, outcome or court position without editing a spreadsheet or rerunning a model.
4. An administrator can switch off every model and export the same verified stats and film without a provider account.

**Boundaries.** Leave out 3D reconstruction, exact jump height, live officiating, recruiting and social feeds. Keep individual feedback and conversational search for later. Build the court view, correction tools and exports before spending on model training.

**Start here.** Use the [video starter](../starter/README.md) to try local rally detection. Open [the interactive court example](court-demo.html) offline to test the filters and team controls with invented rallies. These are separate prototypes. The first development milestone connects the rally timeline to the court.

## Repositories for film and statistics

Start with three projects. The links below point to the revisions in the starter. "Reuse" means the starter already runs that component. "Adapt" means the files are included and still need to be connected to the app.

| Feature | Repository and component | Integration work |
| --- | --- | --- |
| Ball detection | Reuse [Fast Volleyball Tracking](https://github.com/asigatchov/fast-volleyball-tracking-inference/tree/c3864156a4dfbd5af3f00f427ab0fc4bfe7af5b5/models) and [Clip Maker's tracker.py](https://github.com/ThomasAckermann/clip_maker/blob/e246619474da5931d334c8abe15ac9768ca2cf86/clip_maker/tracker.py). | Run VballNetFastV1 locally. Decode nine frames per batch. Save pixel positions, confidence and missing detections by source time. |
| Rally boundaries | Reuse [Clip Maker's segmenter.py](https://github.com/ThomasAckermann/clip_maker/blob/e246619474da5931d334c8abe15ac9768ca2cf86/clip_maker/segmenter.py). | Turn detection gaps into suggested cuts. Add a timeline for missed serves, merged points and manual corrections. |
| Rally clips and condensed film | Reuse [Clip Maker's extractor.py](https://github.com/ThomasAckermann/clip_maker/blob/e246619474da5931d334c8abe15ac9768ca2cf86/clip_maker/extractor.py) for previews. | Use FFmpeg to render reviewed ranges from the original. Build the playlist, combine overlaps and link each clip to its rallies. |
| Court calibration | Adapt [Volleyball Analysis's court.py](https://github.com/DL-Volleyball-Analysis/volleyball-analysis/blob/060b3b69c4c5896ebcdeff2de3bfd7bc825b35d5/src/vball/court.py). | Convert floor pixels to metres. Translate the axes once at import. Let a reviewer check projected court lines. |
| Shot charts | Build in the app with the court coordinates above. | Draw editable paths for both teams. Link every path to film. Keep deflections and missing endpoints visible. |
| Attack and serve stats | Adapt [Volleyball Analysis's stats.py](https://github.com/DL-Volleyball-Analysis/volleyball-analysis/blob/060b3b69c4c5896ebcdeff2de3bfd7bc825b35d5/src/vball/stats.py). | Reuse the counters for attempts, kills, errors and aces. Require confirmed outcomes. Group by player, team, set and match. |
| Reception, setting, digs and blocks | Build in the app's scoring module. | Add grades, assists, dig opportunities, block shares and linked contacts. Test the totals against a scorer's sheet. |

**One play, one record.** When a reviewer confirms a rally, give it a stable ID. Link the contacts, score, locations and clips to that ID. A blocker correction should update the path and both teams' reports without running ball detection again.

## Repositories for club features

Use [Volley Hub](https://github.com/mezzomondo/volley-hub/tree/0ff2acac77416f8ff34dffbe66c94cad3a199e17) as a design reference. Its worker and database show how a club can organize clips and match records. The starter contains no Volley Hub code. Keep the pilot on SQLite with a single local worker.

| Feature | Source or reference | What we will build |
| --- | --- | --- |
| Video import and playback | Build with FFmpeg and ffprobe. | Index source timestamps. Generate playback copies and synchronize seeking across split recordings. |
| Jobs and clip library | Study [Volley Hub's worker.py](https://github.com/mezzomondo/volley-hub/blob/0ff2acac77416f8ff34dffbe66c94cad3a199e17/api/volleyhub/worker.py). | Queue local work, resume interrupted jobs and mark old exports when a reviewer changes a play. |
| Team access and rosters | Study [Volley Hub's schema](https://github.com/mezzomondo/volley-hub/blob/0ff2acac77416f8ff34dffbe66c94cad3a199e17/db/schema.sql). | Match jersey numbers to player IDs per match. Enforce team roles and private access to film and reports. |
| Scoring and rotations | Build in the app. | Track the six serving slots, substitutions, libero changes, side switches and point causes. Recalculate after edits. |
| Player and season reports | Build in the app. | Use the same reviewed contacts for player totals, scoring and conceding maps, saved filters and highlight reels. |
| Player and jersey suggestions | Evaluate Volleyball Analysis's [players.py](https://github.com/DL-Volleyball-Analysis/volleyball-analysis/blob/060b3b69c4c5896ebcdeff2de3bfd7bc825b35d5/src/vball/players.py) and [jersey.py](https://github.com/DL-Volleyball-Analysis/volleyball-analysis/blob/060b3b69c4c5896ebcdeff2de3bfd7bc825b35d5/src/vball/jersey.py) in stage 4. | Compare suggested numbers with the active six. Keep manual assignment and unknown players available. |
| Skill suggestions | Evaluate Volleyball Analysis's [actions.py](https://github.com/DL-Volleyball-Analysis/volleyball-analysis/blob/060b3b69c4c5896ebcdeff2de3bfd7bc825b35d5/src/vball/actions.py) in stage 4. | Test each skill separately. Send proposed contacts to review before awarding credit. |
| Optional paid analysis | Build in the app. | Give administrators separate switches, team keys, data permissions, spending caps and receipts. |
| Backup and handoff | Build in the app. | Export events, reports and media references. Test a restore on another officer's computer. |

**Evaluation only.** The starter includes no player, jersey or action models. Check each model's terms, hardware needs and review time on a held-out match before deciding whether to include it.

## First test on club film

Follow the [starter instructions](../starter/README.md). Run analyze.py on a short, constant frame rate recording from behind the end line. After the first dependency download, the model runs on the CPU without a provider key. Budget $0 in external API charges for this test.

### What works today

| Check | Result and limit |
| --- | --- |
| Automated tests | All 26 passed on Linux with Python 3.13. They cover rally grouping, scoring behavior and a court coordinate round trip. |
| [Upstream sample](https://github.com/asigatchov/fast-volleyball-tracking-inference/blob/c3864156a4dfbd5af3f00f427ab0fc4bfe7af5b5/examples/gtu_20250316_002.mp4) | The starter processed 991 frames in a 33-second recording. The single playable clip covered the entire recording after padding. |
| Controlled split | Two copies of a six-second play separated by five seconds of black frames produced two playable clips. A ball still visible between points could keep two real rallies together. |

The command writes ball.csv, manifest.json and numbered MP4 clips. It does not assign players, score rallies or draw court paths. The club still needs to measure accuracy on uninterrupted film.

### Run the first set

1. Mark the first ten serves and endings by hand. Include a short ace, a long exchange and a ball returned to the next server. Time the manual work.
2. Run the starter with its one-second minimum and 1.5-second gap. The original three-second minimum drops a two-second test play. Keep these settings separate from clip padding.
3. Compare each candidate with the marked plays. Log missed points, extra clips, split or merged rallies and cut-off serves or endings. Time the corrections separately from processing.
4. Repeat on a full set. Save the settings, elapsed time, computer specifications and results. Freeze the settings before testing a different match.

**Decision.** Keep suggestions available for the pilot if they save review time and meet the rally target. Otherwise, use the manual timeline and review the failure cases. A reviewer must be able to recover every point from the original video.

## Delivery sequence

The [status by stage](STATUS.md) lists what each stage has built, the check that covers it and what is still open.

The estimates assume one developer working 10 focused hours a week. Each stage ends with a usable result. Hours include testing and review, but exclude waiting for footage and open-ended model research.

| Stage | Hours | Work and release check |
| --- | --- | --- |
| 0. Baseline | 8 to 12 | Run the starter on approved club film. Score a set by hand, time both workflows and agree on the rubric. Save another match for evaluation. |
| 1. One set | 24 to 36 | Import proposed cuts into an editable timeline. Confirm winners, tag attacks and digs, draw both teams' paths and export a reviewed reel. Repeat with detection off. |
| 2. Match stats | 32 to 48 | Adapt attack and serve totals. Add the other four skills, lineups, substitutions, side changes, score checks, reports and edit history. Reconcile a full match. |
| 3. Club pilot | 24 to 36 | Add bulk review, team permissions, feature switches, exports, backup and restore. Have a second officer process a match without developer help. |
| 4. Tracking | 45 to 75 | Test player tracking, jersey readings and skill suggestions. Compare alternative ball trackers only if the baseline misses the target. |
| 5. Provider tools | 16 to 28 | Add opt-in external checks, separate permissions, budgets and usage receipts. Test with a simulated provider before spending money. |
| 6. Season release | 20 to 30 | Add tournament imports, season reports, a sample project and installation docs. Run the handoff drill on a clean computer. |

**Planning range.** Stages 0 through 3 take about 88 to 132 hours, or 9 to 14 weeks. All stages total 169 to 265 hours, or 17 to 27 weeks. If time runs short, keep the assisted club pilot and defer model work. These are estimates for a pilot, with no promise of fully automatic scoring.

**Estimates.** Keep the original time ranges until the first set shows how much correction work the starter saves. The manual editor can ship even if the model struggles with the team's camera.

## First development backlog

Work in this order. Each ticket should include a fixture and an automated check. Use fictional player names and scores throughout development.

| Ticket | Build | Acceptance check |
| --- | --- | --- |
| 01 | Create a sample team, two rosters and two sets with the teams on opposite ends. | A clean install opens the sample without signup or network access. |
| 02 | Import video, source timestamps and starter detections. Generate a playback copy. | A variable frame rate video seeks to the same contact in both copies. A frame index maps to the source time. |
| 03 | Import suggested intervals. Add keyboard controls for play, frame step, cuts, winner and undo. | Split a merged rally, restore a missing one and rerun without losing edits. Repeat with models off. |
| 04 | Record the first server, six rotation slots, side and score at the start of play. | A side-out rotates once. A replay leaves the score and serve order unchanged. |
| 05 | Connect court.py to the path editor. Record a hitter, outcome, origin and dig. | All four corners map correctly. Selecting a path opens its rally. Moving the dig moves the attack endpoint. |
| 06 | Adapt stats.py for confirmed tags. Add digs and points conceded. | A lone serve tag cannot earn an inferred ace. A corrected kill updates both teams and the clip list once. |
| 07 | Save a named filter and render its matching clips. | Two matching attacks in one rally produce one full rally in the reel. |
| 08 | Complete a set review and export the source events. | Reimport into a blank project. Scores, timestamps, grades and locations match. |

**First demo.** Import a set and open the suggested rallies on a clickable timeline. Review ten points with an out ball, block touch, dig, long exchange and unknown player. Time one correction and a player reel export. Finish the set and check the score.

**Delay until after the demo.** Multi-machine scheduling, a provider account, hosting and custom model training have no dependencies in tickets 01 through 08.

## The court is the main report

Draw a regulation court with the net, sidelines, end lines and attack lines. Each path starts at the hit and ends at the next contact, the floor or an observed fault. Use a hollow circle for the start and an arrow for the end. Give deflections a visible bend. The default view has no zone boxes.

<!-- court -->

### Reading the court

- Keep our team on the same side across sets. Switch to the camera's orientation when correcting a location. Switching sides in a deciding set must not reverse earlier rallies.
- Start with our attacks and their attacks. Add serves, receptions, sets, digs and full rallies. In a full rally, number contacts and highlight the segment matching the film time.
- Filter by season, tournament, opponent, set, lineup, rotation, hitter, pass grade, phase and outcome. Combine filters and show counts for the current selection.
- Select a path to play a short clip with a full-rally option. If paths overlap, show a list of matching plays. Provide the same actions in a keyboard-accessible event list.
- Show counts and rates separately. A high-volume area can have many kills and a low conversion rate. Let a reviewer draw an area and see the numerator, denominator and number of missing locations.

**Example.** A location includes 6 opponent kills on 24 mapped attacks ending there. Label that 25% of mapped attacks, with 4 other attacks unmapped across the filter. A dig contact is an observed endpoint. It does not establish where the ball would have landed.

## Coordinates and correction

### One map per camera position

Use metres on a 9 by 18 court. In the original camera orientation, the near left corner is (0, 0), the far right is (9, 18) and the net crosses y = 9. Keep positions outside the lines for serves and errors. Save each team's end with the rally. Rotate both coordinates for the opposite view using (9 - x, 18 - y).

**Coordinate conversion.** In court.py, x runs along the 18 m length. Set its origin at the same near left corner, with positive x pointing away from the camera and positive y to the right. Swap the axes once at the app boundary. The module's net point (9, 4.5) becomes (4.5, 9) in the app. Keep team orientation separate.

1. Have a reviewer identify at least four known floor intersections, spread across the image. Fit a perspective transform with OpenCV. Use additional visible line intersections to check alignment.
2. Overlay the projected lines on video. Save the calibration and start time. If the camera moves, start a new interval. Flag old estimates affected by recalibration for review.
3. Use the transform only for points on the floor. At an airborne hit, propose the last grounded takeoff position or a reviewer estimate. Preserve the actual pixel location of the ball separately. A player's floor position is an approximation of contact location.
4. Preserve original video pixels, time, point type, coordinate source, calibration version and review status. The reviewer can click or drag either endpoint, undo changes or mark it unknown.

### Events that need special treatment

- An attack that clips the block and goes out can earn a kill. Keep the block contact, out landing and scoring decision separate. Filter such plays separately from clean floor kills.
- A stuff block can return to the attacker's side. Draw both segments. Credit the block and record the attacking error once.
- Keep net faults, rotation faults and unlocated points in the score. Never assign invented coordinates. Show approximate paths with dashed lines and an estimate label.
- A single dig can end an opponent attack and begin the pass to the setter. Reference the same contact for both segments so a correction cannot leave a gap.

**Check.** Test both camera ends, a mid-set side change, movement of the tripod, an off-court serve, a missing endpoint and a deflection. Switching orientations twice must recover the original coordinates.

## Scoring and player statistics

Use the [NCAA volleyball statistics manual](https://s3.amazonaws.com/fs.ncaa.org/Docs/stats/Stats_Manuals/Volleyball.pdf) as a reference for standard scoring. Keep club grades and interpretation rules in a versioned rubric. Save the rubric used for each match. Label custom measures in every report.

**Guard against incomplete tags.** The upstream outcomes function can award an ace when the only tag is a serve and the serving team wins a long rally. Link contacts to confirmed rally IDs. Pass explicit outcomes to the counters. Keep inferred results in the review queue and exclude them from verified totals.

| Skill | Record during review | Calculate from reviewed plays |
| --- | --- | --- |
| Attack | Hitter, attempt, type, phase, kill, error or continued play, including block outcome | Attempts, kills, errors, kill rate and hitting percentage by hitter and phase |
| Serve | Server, type, origin, endpoint, ace, error or in play | Serve-in rate, aces, errors, run length and opponent reception grade when available |
| Reception | Receiver, reception grade, error, target and first attack | Volume, grade distribution, positive rate, average grade and side-out rate after reception |
| Set | Setter, target, tempo, attack link, assist credit and fault | Distribution by rotation and pass grade, assists and attack outcomes by setter and hitter |
| Defense | Defender, opponent attack, playable opportunity, dig, control grade or missed ball | Digs, controlled digs, reviewed dig rate and transition kills after digs |
| Block | Participating blockers, credited solo or assisted block, touch, deflection and error | Solo blocks, block assists, touches and opponent results by front row |

**Core calculations.** Count a scored attack as a kill, an attack error or an attempt that stayed in play. Hitting percentage equals kills minus errors divided by attempts, with subtraction first. For 14 kills, 4 errors and 32 attempts, display .313 using half-up rounding. Keep full precision internally.

**Club reception scale.** Grade 3 allows all attack options, 2 limits the offense, 1 forces an out-of-system play and 0 records a reception error. Positive rate is the share of graded receptions at 2 or 3. Keep unknowns outside the denominator.

**Review rules.** Distinguish a dig from a reception and a free ball. Do not award an assist for every set. Record a defensive miss only after a reviewer assigns responsibility. Display missing opportunities as unknown and empty denominators as unavailable.

## Rotations, scoring and coverage

### Drive the lineup from the score

- Start each set with six serving-order slots, the initial server, team ends and designated setter positions. Support one or two setters. Use slots for rotation and separate on-court identities for substitutions and libero replacements.
- Record ordinary substitutions, libero replacements and returns as dated changes before the affected rally. Keep a slot's serving order when its occupant changes. Handle local competition rules through configuration.
- Store the pre-rally rotation for both sides when known. A receiving team that wins a rally gains service and advances one rotation. A serving team that wins keeps its order. Replays leave both unchanged. Track sanctions and manual score adjustments separately.
- If a rally winner changes, replay subsequent lineup and score changes until the next confirmed checkpoint. Flag conflicts. Keep prior edits available and show which reports need review.

### Team measures

| Measure | Calculation |
| --- | --- |
| Side-out rate | Receiving rallies won divided by scored rallies received, including opponent service errors. |
| First attack conversion | Kills on the receiving team's first attack divided by receptions that led to that attack. Also show how many receptions produced no attack. |
| Break-point rate | Serving rallies won divided by scored rallies served. |
| Transition kill rate | Transition kills divided by transition attack attempts. Mark which phase produced each attempt. |
| Points conceded | Split opponent kills, aces and scoring blocks from our other errors. Use one terminal point cause, even when several players receive statistical credit. |
| Defensive success | Successful digs divided by reviewer-assigned playable opportunities. Report disputed and unassigned plays separately. |

**Check.** At 12 to 12 our team receives in rotation four and wins. Attribute that rally to rotation four. The next serve starts at 13 to 12 in rotation five. A replay, libero return or substitution must not advance it to rotation six.

**Totals.** Show attempts beside rates and label partial sets. Zero attacks, an unknown hitter and an unreviewed attack mean different things. Count a confirmed team kill even if the hitter remains unknown.

## Video and review workflow

### Import once

Keep the original file read-only in team storage. Record the source identifier, duration, orientation, audio tracks and presentation timestamps with ffprobe. Estimate free space before making a 720p playback copy and thumbnails. Decode a short preview to catch unsupported formats before a tournament batch starts.

Use source presentation time for every contact and edit. The starter divides frame numbers by the nominal frame rate. For variable frame rate film, look up each original frame's presentation time before grouping detections. Preserve that mapping across playback copies, pauses and file splits.

### Process in the background

1. Start with Clip Maker's unpadded start and end frames. Map the inclusive end frame to the start of the following frame or the end of the recording. Compare motion and serve cues if ball visibility alone merges points. Keep cuts editable.
2. Show a strip of all rallies with start, end, winner and verification status. Let reviewers insert, split, merge and trim intervals. Keep the original film available around every cut.
3. Ask for uncertain decisions in short loops. Offer likely players from the current six, an opponent option, unknown and undo. Show disagreements first. Include a way to find completely missed contacts.
4. Publish only confirmed totals by default. Keep provisional suggestions visible in review mode. Mark a set complete after a score check and an explicit reviewer action.

### Export

Generate chronological condensed matches, player reels and coaching playlists from saved event filters. Start with two seconds before the serve and one second after the whistle or final play. Make handles editable. Merge overlaps, avoid duplicate rallies and offer an individual contact clip mode.

The starter copies streams with 1.5 seconds of padding on each side. A preview can start on an earlier keyframe. For final reels, use FFmpeg to decode and cut at the reviewed times. Preserve audio, optional overlays and a manifest of source events. Rebuild only affected exports.

**Check.** Seek to a late contact in a long phone recording. A full-quality export should match the tagged frame within one source frame on a controlled fixture. Review very short aces and long rallies for cuts. Reopening a saved filter after a correction must use current data.

## Application architecture

Start with one self-hosted application and a separate worker on the same computer. The web app remains responsive while the worker decodes film. A single laptop can run manual review without a graphics card.

| Component | Responsibility |
| --- | --- |
| React and TypeScript | Video controls, timeline, SVG court, report filters, admin settings and keyboard review. Keep one selected event across all views. |
| Python and FastAPI | Validate requests, enforce team permissions, apply scoring rules and serve authenticated video with range requests. |
| SQLite and migrations | Store metadata, edits, reports, settings and the job queue. Use short transactions and a single job dispatcher. Move to PostgreSQL when write contention warrants it. |
| Local file storage | Separate each team's originals, playback copies, thumbnails and exports. Use stable file IDs. Keep provider secrets outside project backups. |
| Worker process | Use FFmpeg, OpenCV and optional model adapters. Claim jobs with expiring leases, save progress by interval and resume after interruption. |
| Containers | Ship a CPU installation first and an optional GPU profile. Detect available memory and run a test clip before selecting a model. |

### Project layout

- **web/** contains the film player, court components, reports and team controls.
- **server/** contains the API, migrations, authentication and job scheduler.
- **scoring/** contains pure scoring functions, validators and fixture tests.
- **vision/** contains local models, input preparation and benchmark tools.
- **third_party/** stores the pinned modules, model, original licenses and a list of local changes. Keep integration code in vision/ and scoring/.
- **providers/** contains optional external adapters and usage accounting.
- **fixtures/** contains synthetic match events and redistributable sample media.

### Failure behavior

Use input ID, interval, model and configuration version to identify completed work. Repeated jobs must not duplicate rallies. Store model proposals separately from verified edits. Stop on missing source files or low disk space, preserve manual work and offer a relink action. Deleting a playback copy must never delete the original.

## Data model and API

### Store the observations

| Records | Important fields |
| --- | --- |
| Team, membership, player | Team ID, role, player ID and roster history. Resolve jersey numbers by match. |
| Match, set, recording | Opponent, date, rules, source times, side changes, start and end offsets and calibration intervals. |
| Lineup change, rally | Slots, active players, reason, effective rally, serving side, score before play, winner, terminal cause and replay status. |
| Contact, credit | Event ID, time, team, player or unknown, skill, outcome, grade, phase, related attempt, participants and reviewer. |
| Point, path | Video pixels, floor estimate, coordinate source, start and end references, deflections and confidence where measured. |
| Proposal, revision | Model version, proposed values, decision, editor, timestamp, previous values and current revision. |
| Job, policy, usage | Scope, progress, feature, policy version, authorized cost, reserved amount, actual charge and retry state. |

### First endpoints

- **POST /matches** creates a match for an authorized team. Attach recordings and starting lineups before processing.
- **POST /matches/{id}/jobs** queues named steps and returns a job ID. Poll for progress. Reject disabled features on the server.
- **PATCH /events/{id}** accepts a revision number and changes. Return a conflict if another reviewer saved a newer revision. Show both versions.
- **GET /matches/{id}/report** accepts team, rotation, outcome, phase and player filters. Return totals, coverage and contributing IDs with a revision.
- **POST /exports** accepts a filter, revision, clip mode and padding. Return the job ID and retain the generated event manifest.
- **PATCH /teams/{id}/policy** requires an administrator. Never return the provider secret in a response.

**One correction path.** Save each accepted edit and revision together, invalidate affected reports and recompute from the first changed rally. Mark older reels out of date. Changing a player affects personal statistics but leaves a verified team point intact. Test this by comparing an incremental update with a full rebuild.

## Team controls and spending

On the team page, give administrators an Analysis settings tab. Display the effective policy before processing. Settings apply per team, including when two teams use the same server.

### Permissions

- An **admin** manages membership, ownership transfer, footage retention, provider keys, budget caps, feature switches and permission to start paid jobs.
- A **coach** can upload, correct and approve plays, manage lineups and export authorized film. Paid processing requires an explicit grant.
- A **player** can view permitted film, save playlists and suggest corrections. Administrators choose whether players may upload or export.

### Independent switches

| Group | Initial behavior |
| --- | --- |
| Manual tools | Always available. Tag plays, draw paths, calculate stats, edit film and export without a key. |
| Local automation | Switch ball detection, rally suggestions, player tracking, path estimates, jersey readings and skill suggestions separately. If ball detection is off, disable automatic cuts that depend on it. Keep manual cuts and paths available. |
| External requests | Off by default. Require a team key, provider, model and spending limits. Never switch from local to paid processing automatically. |
| Data permissions | Allow aggregate statistics, cropped images and short clips independently. Exclude names by default. Never send raw full matches in the first release. |
| Optional tools | Enable summaries, ambiguous action review and jersey review separately. Enabling summaries cannot enable video access. |

### Enforce the cap before sending

Use an operating-system credential store or a server-managed secret reference. Check membership, policy, data type and provider again when a worker runs. Estimate a conservative maximum using input size and a bounded output. Refuse requests with unknown pricing or no reliable bound.

Reserve the maximum against match, tournament and monthly limits in one transaction. Deduct actual usage and release the balance. Keep unresolved charges reserved after timeouts. Check retries separately. Disabling a feature cancels unsent requests. A provider may have already accepted an in-flight request.

**Budget test.** A team opts into a $0.50 match limit. Two workers request $0.30 each. Only one can reserve funds. The other waits or queues a manual review. Keep the default allowance at $0 until an administrator sets limits.

## Local automation and evaluation

### Experiment before training

Use one match for development, a different match for validation and a third untouched match for the final check when available. Split by match or venue. Adjacent clips from one rally must stay together. Label a few difficult plays independently with two teammates and resolve disagreements before scoring.

1. Use VballNetFastV1 and Clip Maker as the baseline. Count each labeled rally once. Require a separate playable interval with the serve and ending intact. Report merged and split clips, short aces and false starts from nearby courts.
2. Compare changes against that baseline on the same film. Measure CPU time first. Test player tracking and jersey suggestions separately so a missed identity cannot hide a good cut.
3. Combine jersey readings across multiple frames, lineup constraints and tracking history. Allow unknown identities. Reset after a substitution or persistent obstruction. Avoid face recognition.
4. Propose contacts from changes in ball direction, proximity and short action sequences. Handle tips, block touches, overpasses and setter dumps. Never infer an assist or kill solely from contact order.
5. Compare each stage against the same hand-scored matches. Test an external model only on ambiguous clips with permission. Track how often it changes the correct decision and how much review time it saves.

### Proposed pilot targets

| Measure | Threshold to test |
| --- | --- |
| Rally editing | Recover at least 98% of labeled rallies. Report extra clips and truncated serves or endings separately. |
| Player and skill suggestions | Aim for 90% precision among offered suggestions per skill. Report coverage and missed events to prevent hiding difficult plays. |
| Floor endpoints | Aim for median error under 0.75 m on independently marked, visible floor contacts. Report the 90th percentile and missing share. |
| Review effort | Beat manual scoring time on the same tasks. Test a longer-term target of 10 minutes per match for a limited box score. |
| Spending | Finish with no external requests in local mode. Report actual charges and avoided calls during a paid test. |

These are development targets. Keep manual review available when a model misses them. Publish results separately for each camera position and skill.

## Source versions and updates

The starter README records the original files. The links below pin each repository to the version reviewed for this plan. Only the first three contribute files to the starter.

| Project and revision | Files and notices to keep |
| --- | --- |
| [asigatchov/fast-volleyball-tracking-inference](https://github.com/asigatchov/fast-volleyball-tracking-inference/tree/c3864156a4dfbd5af3f00f427ab0fc4bfe7af5b5) at c3864156 | The starter bundles VballNetFastV1 as fast.onnx. Preserve fast.LICENSE. The [MIT license](https://github.com/asigatchov/fast-volleyball-tracking-inference/blob/c3864156a4dfbd5af3f00f427ab0fc4bfe7af5b5/LICENSE) explicitly covers the ONNX weights. |
| [ThomasAckermann/clip_maker](https://github.com/ThomasAckermann/clip_maker/tree/e246619474da5931d334c8abe15ac9768ca2cf86) at e2466194 | Keep tracker.py, segmenter.py, extractor.py, the segmenter tests and [clip_maker/LICENSE](https://github.com/ThomasAckermann/clip_maker/blob/e246619474da5931d334c8abe15ac9768ca2cf86/LICENSE). The starter calls the FFmpeg binary supplied by imageio-ffmpeg. |
| [DL-Volleyball-Analysis/volleyball-analysis](https://github.com/DL-Volleyball-Analysis/volleyball-analysis/tree/060b3b69c4c5896ebcdeff2de3bfd7bc825b35d5) at 060b3b69 | Keep court.py, stats.py, the stats tests and [vball/LICENSE](https://github.com/DL-Volleyball-Analysis/volleyball-analysis/blob/060b3b69c4c5896ebcdeff2de3bfd7bc825b35d5/LICENSE). Review any additional models separately. |
| [mezzomondo/volley-hub](https://github.com/mezzomondo/volley-hub/tree/0ff2acac77416f8ff34dffbe66c94cad3a199e17) at 0ff2acac | Design reference only. If the team later copies code, record those files and retain the [original notice](https://github.com/mezzomondo/volley-hub/blob/0ff2acac77416f8ff34dffbe66c94cad3a199e17/LICENSE). |

### Keep the starter reproducible

1. Keep the model local. Clip Maker's original download URL returned a 404 during testing. The starter's analyze.py reads the bundled weights and processes all nine output frames. Test a final batch with fewer than nine frames.
2. Record the full commit, upstream path, local path, license, model checksum and any edits in a third-party inventory. Keep each MIT copyright and license notice with the reused files. Check the terms for dependencies, sample footage and training data separately.
3. Update one component at a time. Rerun the starter tests and video checks. Compare proposed cuts, confirmed totals and review time on the same club set. Retain the last working version if a change loses edits or breaks offline use.

## Pilot, maintenance and release

### Club acceptance test

Run one tournament import, including several files and a change of court ends. Have a second officer complete the review without the developer present. Ask a hitter and a defender to independently find three examples each. Record time spent importing, tagging, correcting and exporting.

- Reconcile every set score against the scorebook. Check that disputed calls remain visible and that no player receives credit for an unknown contact.
- Compare a scorer's sheet against exported totals for each skill. Select a statistic and confirm its contributing clips and court paths. Repeat after an edit.
- Test a whole match offline. Disable individual models, remove the provider key and block network access. Confirm that manual functions still work.
- Try to access another team's film, reports, exports and jobs as a player. Confirm denial. Test concurrent edits, ownership transfer and revoked access.
- Interrupt a worker, restart the computer and restore a backup into an empty installation. Verify event counts, video links, permissions and export consistency.

### Data ownership and release

Keep match footage private by default. Record who can use footage for team review, model improvement and public demos separately. Store only approved samples in the public repository. Treat jersey crops and player labels as team data. Make deletion cover derived clips, thumbnails and training copies under team control.

Use a versioned JSON bundle for lossless event exchange, CSV files for reports and MP4 files for edited film. Provide a backup manifest, checksums, an optional originals archive and instructions for relinking media. Incoming officers should rotate provider credentials and restore one match before outgoing officers lose access.

**Release checklist.** Keep the [MIT license](../LICENSE) and third-party notices in each release. Include an offline sample, setup guide, scoring rubric, benchmark report, upgrade steps and a short officer handoff guide.

### Reference decisions

Use [FIVB court geometry](https://www.fivb.com/wp-content/uploads/2025/01/FIVB-Volleyball_Rules2025_2028-EN.pdf) for drawing. Use the club's competition rules for substitutions and scoring settings. The [single-camera volleyball study](https://arxiv.org/abs/2609.28049) motivates measuring player attribution separately from action detection. None of these sources establishes accuracy on the club's own film.
