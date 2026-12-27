# Local rally benchmark

Run `vision/rally_benchmark.py` offline to compare rally proposals with reviewed boundaries in one selected set. The command reports each selected set with its camera and venue labels. The recovery decision uses the 98 percent target from [IMPLEMENTATION.md](IMPLEMENTATION.md). It does not combine cameras or venues.

## Inputs

The project input is a Behind 6 project JSON export. Select a set with `--set-id`. Only rallies with `confirmed` set to `true` are labels. Every included rally needs a unique id and finite `start` and `end` values where `0 <= start < end`. Rallies with incomplete boundaries are rejected. Unconfirmed rallies are left out.

Without film, the proposal file is a JSON list of `{ "start": seconds, "end": seconds }` objects, or an object with an `intervals` list. Each interval must have finite nonnegative times with `start < end`. IDs are optional. The command assigns an ID when none is present.

With `--film`, the command prepares the original film to obtain source timestamps and calls `vision.media.suggest`. Pass `--proposal` to use a JSON proposal, CSV detections, or starter manifest. Leave out `--proposal` to run the local rally detector. The proposal file and the film are never uploaded.

## Run the fictional example

From the repository root, run:

```sh
.venv/bin/python vision/rally_benchmark.py \
  --project fixtures/benchmark/project.json \
  --set-id synthetic-set \
  --proposal fixtures/benchmark/proposals.json \
  --camera 'end line' \
  --venue 'fictional gym'
```

The fixture contains five reviewed rallies and six proposals. The measured result is one recovered rally out of five, or 20 percent, so the decision is `fail` against 98 percent. The output identifies one merged proposal, one split rally, one exact duplicate, three truncated labels, one extra proposal, and one label with no overlap. Its one short ace is not recovered.

The [sample detector check](SAMPLE-CHECK.md) records the measured result for the generated ten rally sample.

## Scoring rules

Intervals use half open boundaries. A proposal ending exactly when a rally starts, or starting exactly when a rally ends, does not overlap that rally. The command counts a rally as recovered only when exactly one proposal overlaps it, that proposal fully covers both labeled endpoints, and the proposal overlaps exactly one labeled rally. A long interval across multiple rallies, two fragments for one rally, duplicated proposals, or a partial interval cannot recover a rally.

The report counts each label once. `mergedProposalIds` lists proposals that overlap multiple labels. `splitRallyIds` lists labels that overlap multiple proposals. `duplicateProposalIds` lists later proposals with the exact same start and end as an earlier proposal. `truncatedRallyIds` lists overlapping labels without any one proposal that covers both endpoints. `missedRallyIds` includes every label that fails the recovery rule. `noOverlapRallyIds` narrows that list to labels with no proposal overlap. `extraProposalIds` lists proposals that overlap no label.

A short ace is a confirmed ace label with a duration of one second or less. The report gives the short ace count and the number recovered. Ace detection uses the rally `cause` value `ace` or a serve contact with outcome `ace`.

## Limits

The tool checks timestamps and interval relationships. It does not decode proposed intervals to prove they play, judge whether the reviewed labels are correct, or test whether a clip visibly includes the serve and ending. A complete interval is treated as an independently playable clip for this baseline. Review a sample in a media player before using the recovery result to guide a release.

Run one report for each camera position and venue. Synthetic fixtures demonstrate the calculation only. They do not measure tracker accuracy on club film. Keep private footage local and use independently reviewed sets for real measurements.
