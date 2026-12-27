from __future__ import annotations

from fractions import Fraction

import av
import numpy as np

from vision.observe import observe
from vision.tracking import normalize_fixture


def _project():
    return {
        "home": {"players": [{"id": "p1", "name": "Ari", "number": "7"}]},
        "away": {"players": [{"id": "p2", "name": "Bea", "number": "12"}]},
        "sets": [{"id": "s1", "homeLineup": ["p1"], "awayLineup": ["p2"]}],
    }


def _write_clip(path):
    with av.open(str(path), mode="w") as output:
        stream = output.add_stream("ffv1", rate=10)
        stream.codec_context.width = 160
        stream.codec_context.height = 120
        stream.codec_context.pix_fmt = "yuv420p"
        for index in range(24):
            image = np.zeros((120, 160, 3), dtype=np.uint8)
            x = 22 + (index // 3) * 3
            image[30:105, x:x + 26] = (220, 220, 220)
            frame = av.VideoFrame.from_ndarray(image, format="bgr24")
            frame.pts = index
            frame.time_base = Fraction(1, 10)
            for packet in stream.encode(frame):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    return path


def test_observe_synthetic_clip_produces_importable_pixel_observations(tmp_path):
    film = _write_clip(tmp_path / "moving-player.mkv")
    fixture = observe(film, _project(), "s1", "home")
    clean = normalize_fixture(fixture)
    assert clean["lineup"] == [{"id": "p1", "jersey": "7"}]
    assert len(clean["frames"]) == 24
    assert clean["frames"][-1]["time"] == 2.3
    assert any(frame["detections"] for frame in clean["frames"])
    assert all(len(item["box"]) == 4 for frame in clean["frames"] for item in frame["detections"])
    assert clean["events"] == []


def test_ball_reversal_is_only_an_unknown_motion_candidate(tmp_path):
    film = _write_clip(tmp_path / "moving-player.mkv")
    ball = tmp_path / "ball.csv"
    ball.write_text(
        "frame,seconds,x_px,y_px,confidence\n"
        "2,0.2,20,40,0.9\n3,0.3,35,40,0.9\n4,0.4,20,40,0.9\n",
        encoding="utf-8",
    )
    fixture = observe(film, _project(), "s1", "home", ball_csv=ball)
    assert fixture["events"] == [{"id": "motion-3", "time": 0.3, "ball": [35.0, 40.0],
                                  "cue": "near_ball", "candidateSkill": None, "radius": 85}]
    normalize_fixture(fixture)


def test_supplied_jersey_reading_matches_detection_box(tmp_path):
    film = _write_clip(tmp_path / "moving-player.mkv")
    readings = tmp_path / "readings.csv"
    readings.write_text("frame,x1,y1,x2,y2,jersey,confidence\n13,20,30,65,110,7,0.8\n", encoding="utf-8")
    fixture = observe(film, _project(), "s1", "home", jersey_csv=readings)
    # The synthetic foreground mask box overlaps the supplied crop, so its reading is retained.
    assert any(d.get("jersey") == "7" for frame in fixture["frames"] for d in frame["detections"])
