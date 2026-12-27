# Behind 6 video starter

This local prototype suggests rally clips and records where it saw the ball in each video frame. It uses your computer's CPU. It sends no footage to a service and needs no API key. The first run downloads Python dependencies through [uv](https://docs.astral.sh/uv/).

## Try a recording

Open a terminal in the starter directory. With uv installed, run the command below. Replace the video path with a local file. Pick a new output directory each time.

```sh
uv run --isolated --python 3.13 --with-requirements requirements.txt python analyze.py "/path/to/set.mp4" first-set
```

Start with a short, constant frame rate MP4 that includes a few rallies and the pauses between them. The original file stays in place. Allow room for the exported clips.

* Open the numbered MP4 files to review the suggested clips. The exporter adds 1.5 seconds on each side. It copies the video stream, so a clip may start at an earlier keyframe.
* Check manifest.json for frame ranges and planned cut times. The first frame is zero.
* Read ball.csv for timestamps and ball positions in image pixels. Empty positions mean the model missed the ball or it was out of view.

The default minimum is one second to keep short serves. The detector splits a rally after more than 1.5 seconds without a detection. Add `--gap 2.0` if it splits plays when players obscure the ball. Try a smaller gap if it joins separate points. It can mistake a ball tossed back to a server for live play.

## What to test with the team

Mark the first ten serves and point endings by hand. Count missed serves, extra clips, and clips with multiple points. Include a short ace and a long rally. Use this check before running a tournament.

The tool does not identify players or decide who scored. The included stats and court modules are separate building blocks. The command does not use them. Require a confirmed outcome for scoring. If the only tag is a serve and the serving team wins, the upstream stats code can infer an ace even after a long rally. The court transform works for positions on the floor. For a first shot chart, confirm the floor point below the contact and the landing point or next touch on video. Draw a line between them. Do not treat an airborne ball's pixel position as a floor location.

## Checks

```sh
uv run --isolated --python 3.13 --with-requirements requirements.txt python -m pytest -q
```

All 26 tests passed on Linux with Python 3.13. The upstream [sample recording](https://github.com/asigatchov/fast-volleyball-tracking-inference/blob/c3864156a4dfbd5af3f00f427ab0fc4bfe7af5b5/examples/gtu_20250316_002.mp4) produced one playable clip covering all 991 frames after padding. A separate test repeated a six-second excerpt with five seconds of black frames in between. It produced two playable clips. These checks do not measure accuracy on club recordings. Neither video is bundled.

## Sources and licenses

Keep the original copyright and license notices with the reused code and model.

* [Thomas Ackermann's clip_maker](https://github.com/ThomasAckermann/clip_maker/tree/e246619474da5931d334c8abe15ac9768ca2cf86) supplies the three Python modules under clip_maker and test_segmenter.py. See clip_maker/LICENSE. The exporter uses the FFmpeg binary supplied by imageio-ffmpeg. The command bypasses the upstream tracker's obsolete download and uses its heatmap decoder.
* [Liang Yu-Jia's volleyball-analysis](https://github.com/DL-Volleyball-Analysis/volleyball-analysis/tree/060b3b69c4c5896ebcdeff2de3bfd7bc825b35d5) supplies vball/court.py, vball/stats.py and test_stats.py. See vball/LICENSE. Its court uses the long axis for x and the short axis for y.
* [Alexander Sigatchov's fast-volleyball-tracking-inference](https://github.com/asigatchov/fast-volleyball-tracking-inference/tree/c3864156a4dfbd5af3f00f427ab0fc4bfe7af5b5) supplies models/VballNetFastV1_seq9_grayscale_233_h288_w512.onnx, included unchanged as fast.onnx. See fast.LICENSE. The local adapter processes nine grayscale frames at a time and reads one heatmap per frame.

The adapter in analyze.py and the checks in test_club.py are new. Both use the [project MIT license](../LICENSE).
