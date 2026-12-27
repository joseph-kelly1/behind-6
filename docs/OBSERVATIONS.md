# Local observation experiment

`vision.observe` extracts provisional player boxes from a short video and writes the JSON shape accepted by `vision.tracking.normalize_fixture`. It uses PyAV to decode source frames and preserve their presentation times. OpenCV's MOG2 foreground model finds moving regions in a fixed-camera image. It does not identify people.

Run it from the repository root:

```sh
.venv/bin/python -m vision.observe \
  --film short-clip.mp4 \
  --project project.json \
  --set-id set-1 \
  --side home \
  --output observations.json
```

The selected set's `homeLineup` or `awayLineup` supplies `lineup`. The matching team player records supply `players`. `frames` contains one entry per decoded frame. Times are seconds from the beginning of the clip, using each frame's presentation timestamp. Detection boxes and ball points use source image pixels as `[x1, y1, x2, y2]` and `[x, y]`. There is no camera calibration, so these values are not court coordinates or metres.

The foreground model skips detections in its first 12 frames while it learns the scene. Later it emits sufficiently large, upright moving regions. These regions can include parts of a player or combine multiple objects. It can miss a player who stays still. Camera movement, zoom, lighting changes, other moving objects and busy backgrounds can create bad boxes. Review every output before importing it.

## Supplied jersey readings

There is no jersey OCR in this experiment. To attach locally reviewed or independently produced readings to detected boxes, pass `--jersey-csv readings.csv`. The CSV must have these columns:

```csv
frame,x1,y1,x2,y2,jersey,confidence
18,320,140,365,280,7,0.8
```

`frame` is the zero based decoded frame index. Coordinates are pixels in that frame. The reading attaches to the detection with at least 0.3 intersection over union. Confidence is between zero and one and is reduced when overlap is weak. Readings that do not overlap a detection are ignored. `jersey` should match the selected lineup number. The tracking importer performs its normal lineup constrained voting.

## Optional ball cues

Pass `--ball-csv ball.csv` to carry starter ball samples into the fixture. The CSV uses the starter columns:

```csv
frame,seconds,x_px,y_px,confidence
18,1.8,320,140,0.9
```

Rows use source clip frame indices and source seconds. Samples with confidence below 0.35 do not generate a candidate. A horizontal direction reversal across three consecutive accepted samples emits an event with cue `near_ball` and `candidateSkill: null`. This is only a motion cue. It does not claim that contact occurred or infer a volleyball skill. Other motion patterns produce no event. No project contacts or contact labels are read. The fixture's `labels` list is always empty.

The resulting JSON can be sent to the existing tracking evaluate route or opened by the Tracking panel import. The route's tracker links nearby boxes from consecutive frames. Its box distances remain pixels. It has no court calibration and does not save evaluation results.

## Limits

This is a CPU only experiment with no added packages or external services. It is meant for short clips from a stable, wide view. The detector uses foreground motion rather than a trained person model. It does not provide persistent identities, reliable player segmentation, jersey OCR, camera compensation, ball detection or contact detection. Provisional event candidates stay separate from ground truth. Inspect boxes, readings and cues before using them.
