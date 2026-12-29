# Sample film check

The local detector found a separate interval for each of the ten tagged rallies in the Harbor sample. Only one interval covered the entire tagged rally. Three started late and eight ended early. The largest difference was five frames at 30 frames per second.

The [rally benchmark](BENCHMARK.md) requires both endpoints. The unpadded result was 1 of 10, below the 98 percent pilot target. No intervals merged, split or duplicated a rally. No extra intervals appeared.

## Repeat the check

1. [Start an isolated sample](INSTALL.md#try-a-clean-sample). Leave Set 1 unchanged.
2. In Backup, choose "Export project JSON". Save it as `sample-project.json` in the trial folder.
3. In the terminal that holds the `trial` variable, stop the trial server and run the command below.

```sh
.venv/bin/python -m vision.rally_benchmark \
  --project "$trial/sample-project.json" --set-id set-1 \
  --film "$trial/sample/source.mp4" \
  --camera synthetic --venue fictional --padding-seconds 0.2
```

The top level of the report contains the original result. Compare it with `paddedComparison.adjustedMetrics`. Both runs use the same detections. The comparison adds time around the proposed clips without consulting the rally tags. It leaves the match and the detector settings alone.

## What the cuts missed

The table compares the unpadded source intervals with the tags in [the sample project](../fixtures/sample.py). The first rally started three frames late. The fifth rally ended five frames early.

| Rally | Frames missing at the start | Frames missing at the end |
| --- | ---: | ---: |
| 1 | 3 | 2 |
| 2 | 0 | 2 |
| 3 | 0 | 2 |
| 4 | 2 | 0 |
| 5 | 0 | 5 |
| 6 | 0 | 2 |
| 7 | 3 | 1 |
| 8 | 0 | 3 |
| 9 | 0 | 0 |
| 10 | 0 | 1 |

Adding 0.1 seconds at each end covered nine tagged rallies. Adding 0.2 seconds covered all ten. In the 0.2 second comparison, both the original and adjusted intervals had decoded frames within a quarter second of each boundary. No proposal split a rally. The app uses the original detection boundaries unless a reviewer sets "Cut padding (seconds)" in Review.

I also exported the ten adjusted intervals as one reel with no extra padding. The reel lasted 37.2 seconds. All 1,116 frames decoded in time order at 30 frames per second. This check caught a rounding error at the cut between the sixth and seventh rallies. The exporter now compares frame times and cut boundaries in the same integer time units.

The tags describe a generated animation. Before choosing another tracker, repeat the unpadded check on an independently labeled club match. Compare the same camera position and the same set. Check the visible serve and ending in each clip and record the time spent correcting the cuts.
