"""Export candidate rally clips and image-space ball detections from a local video."""
import argparse
import csv
import os
from itertools import islice
from pathlib import Path

# ONNX Runtime reports usage to Microsoft unless this is set before it loads.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"

import cv2
import numpy as np
import onnxruntime as ort

from clip_maker.extractor import extract_clips
from clip_maker.segmenter import detect_rallies
from clip_maker.tracker import _heatmap_to_detection


def grayscale_frames(video):
    while True:
        ok, frame = video.read()
        if not ok:
            return
        yield cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (512, 288))


def track(video):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    model = ort.InferenceSession(
        str(Path(__file__).with_name("fast.onnx")),
        sess_options=options, providers=["CPUExecutionProvider"],
    )
    width = int(video.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(video.get(cv2.CAP_PROP_FRAME_HEIGHT))
    frames = grayscale_frames(video)
    index = 0
    while batch := list(islice(frames, 9)):
        # FastV1 returns a heatmap for each frame. Drop any padding at the end.
        padded = batch + [batch[-1]] * (9 - len(batch))
        tensor = np.array([padded], dtype=np.float32) / 255.0
        heatmaps = model.run(None, {"input": tensor})[0][0]
        for heatmap in heatmaps[:len(batch)]:
            yield _heatmap_to_detection(heatmap, index, width, height, 0.5)
            index += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path, help="A new directory for this run")
    parser.add_argument("--minimum", type=float, default=1.0, help="Minimum rally length in seconds")
    parser.add_argument("--gap", type=float, default=1.5, help="Maximum gap in seconds within a rally")
    args = parser.parse_args()
    if not args.video.is_file() or args.output.exists():
        parser.error("Choose a local video file and a new output directory.")
    if not (args.minimum > 0 and args.gap > 0):
        parser.error("Use positive durations.")
    source = args.video.resolve()
    video = cv2.VideoCapture(str(source))
    try:
        fps = video.get(cv2.CAP_PROP_FPS)
        if not video.isOpened() or not fps > 0:
            parser.error("Could not read the video or its frame rate.")
        detections = list(track(video))
    finally:
        video.release()
    if not detections:
        parser.error("The video has no readable frames.")
    args.output.mkdir(parents=True)
    with (args.output / "ball.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["frame", "seconds", "x_px", "y_px", "confidence"])
        for i, ball in enumerate(detections):
            values = [ball.x, ball.y, ball.confidence] if ball else ["", "", ""]
            writer.writerow([i, i / fps, *values])
    rallies = detect_rallies(detections, fps, args.gap, args.minimum)
    clips = extract_clips(source, rallies, args.output.resolve(), fps,
                          video_duration_sec=len(detections) / fps)
    print(f"Read {len(detections)} frames. Exported {len(clips)} candidate clips to {args.output}.")


if __name__ == "__main__":
    main()
