"""Write short local synthetic clips for the integration tests."""

from __future__ import annotations

import sys
from fractions import Fraction
from pathlib import Path

import av
import numpy as np


def _frame(index: int, seconds: float, width: int = 640, height: int = 360) -> np.ndarray:
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image[:] = (36, 92, 48)
    image[40:320, 60:580] = (48, 128, 196)
    marker = int(20 + (seconds % 4.0) / 4.0 * (width - 40))
    image[16:28, 20:marker] = (40, 200, 255)
    cx = 80 + (index * 11) % 460
    cy = 90 + int(30 * np.sin(index / 4.0))
    image[cy : cy + 14, cx : cx + 14] = (250, 250, 250)
    return image


def write_cfr(path: Path, seconds: float = 8.0, fps: int = 25) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame_count = int(round(seconds * fps))
    with av.open(str(path), mode="w", options={"movflags": "+faststart"}) as output:
        stream = output.add_stream("libx264", rate=fps)
        stream.width = 640
        stream.height = 360
        stream.pix_fmt = "yuv420p"
        stream.codec_context.options = {"crf": "23", "preset": "veryfast"}
        for index in range(frame_count):
            frame = av.VideoFrame.from_ndarray(_frame(index, index / fps), format="bgr24")
            frame.pts = index
            frame.time_base = Fraction(1, fps)
            for packet in stream.encode(frame):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)


def write_vfr(path: Path) -> list[float]:
    """Write a variable frame rate clip and return source presentation times."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Mix of short and long frame gaps so a nominal fps lookup would drift.
    durations = [0.04, 0.04, 0.08, 0.02, 0.10, 0.04, 0.06, 0.12]
    times: list[float] = []
    stamp = 0.0
    frames: list[tuple[float, float]] = []
    while stamp < 6.0:
        duration = durations[len(frames) % len(durations)]
        times.append(stamp)
        frames.append((stamp, duration))
        stamp += duration
    time_base = Fraction(1, 1000)
    with av.open(str(path), mode="w", options={"movflags": "+faststart"}) as output:
        stream = output.add_stream("libx264", rate=25)
        stream.width = 640
        stream.height = 360
        stream.pix_fmt = "yuv420p"
        stream.codec_context.time_base = time_base
        stream.time_base = time_base
        stream.codec_context.options = {"crf": "23", "preset": "veryfast"}
        for index, (pts, duration) in enumerate(frames):
            frame = av.VideoFrame.from_ndarray(_frame(index, pts), format="bgr24")
            frame.pts = int(round(pts / float(time_base)))
            frame.time_base = time_base
            frame.duration = int(round(duration / float(time_base)))
            for packet in stream.encode(frame):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    return times


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: make_synthetic.py cfr|vfr OUTPUT.mp4")
    kind = sys.argv[1]
    output = Path(sys.argv[2])
    if kind == "cfr":
        write_cfr(output)
        return
    if kind == "vfr":
        write_vfr(output)
        return
    raise SystemExit(f"unknown clip kind {kind}")


if __name__ == "__main__":
    main()
