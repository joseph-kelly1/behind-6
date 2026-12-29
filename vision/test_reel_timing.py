from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from vision.media import render


def _write_clip(path: Path, *, variable: bool = False) -> tuple[Path, list[float]]:
    path.parent.mkdir(parents=True, exist_ok=True)
    rate = 25
    stamps = ([0, 40, 100, 140, 220, 260, 340, 500] if variable
              else [index / rate for index in range(300)])
    source_pts = [int(round(stamp * 90_000)) for stamp in stamps]
    with av.open(str(path), mode="w") as output:
        stream = output.add_stream("libx264", rate=rate)
        stream.codec_context.width = 320
        stream.codec_context.height = 240
        stream.codec_context.pix_fmt = "yuv420p"
        stream.codec_context.time_base = Fraction(1, 90_000)
        stream.time_base = Fraction(1, 90_000)
        for index, pts in enumerate(source_pts):
            image = np.full((240, 320, 3), (index * 17) % 255, dtype=np.uint8)
            frame = av.VideoFrame.from_ndarray(image, format="bgr24")
            frame.pts = pts
            frame.time_base = Fraction(1, 90_000)
            for packet in stream.encode(frame):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    return path, [pts / 90_000 for pts in source_pts]


def _decoded_pts(path: Path) -> list[int]:
    with av.open(str(path)) as container:
        return [frame.pts for frame in container.decode(video=0)]


def _expected_count(stamps: list[float], intervals: list[dict]) -> int:
    ticks = [int(round(stamp * 90_000)) for stamp in stamps]
    return sum(
        1
        for tick in ticks
        if any(int(round(item["start"] * 90_000)) <= tick < int(round(item["end"] * 90_000))
               for item in intervals)
    )


def test_render_keeps_all_frames_across_ten_normal_clip_joins(tmp_path):
    source, stamps = _write_clip(tmp_path / "source.mp4")
    intervals = [
        {"id": f"r{index}", "start": index + 0.1, "end": index + 0.9}
        for index in range(10)
    ]
    output = tmp_path / "ten-clips.mp4"
    manifest = render(source, output, intervals, 0.0, 0.0)
    pts = _decoded_pts(output)
    assert len(manifest["clips"]) == 10
    assert len(pts) == _expected_count(stamps, intervals)
    assert all(later > earlier for earlier, later in zip(pts, pts[1:]))


def test_render_vfr_boundaries_do_not_drop_or_duplicate_frames(tmp_path):
    source, stamps = _write_clip(tmp_path / "vfr.mp4", variable=True)
    intervals = [
        {"id": "r1", "start": 0.0, "end": 0.1},
        {"id": "r2", "start": 0.14, "end": 0.3},
        {"id": "r3", "start": 0.5, "end": 0.6},
    ]
    output = tmp_path / "vfr-reel.mp4"
    render(source, output, intervals, 0.0, 0.0)
    pts = _decoded_pts(output)
    assert len(pts) == _expected_count(stamps, intervals)
    assert all(later > earlier for earlier, later in zip(pts, pts[1:]))
