from __future__ import annotations

from fractions import Fraction

import av
import numpy as np

from vision.observe import load_project_lineup, observe
from vision.tracking import normalize_fixture


def _project():
    return {
        "home": {"players": [{"id": "p1", "name": "Ari", "number": "7"}]},
        "away": {"players": [{"id": "p2", "name": "Bea", "number": "12"}]},
        "sets": [{"id": "s1", "homeLineup": ["p1"], "awayLineup": ["p2"]}],
    }


def _write_clip(path, variable_rate=False):
    with av.open(str(path), mode="w") as output:
        stream = output.add_stream("ffv1", rate=10)
        stream.codec_context.width = 160
        stream.codec_context.height = 120
        stream.codec_context.pix_fmt = "yuv420p"
        for index in range(24):
            image = np.zeros((120, 160, 3), dtype=np.uint8)
            x = 22 + index * 2
            image[30:105, x:x + 26] = (220, 220, 220)
            frame = av.VideoFrame.from_ndarray(image, format="bgr24")
            frame.pts = index + (index // 4 if variable_rate else 0)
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
        "2,91.2,20,40,0.9\n3,91.3,35,40,0.9\n4,91.4,20,40,0.9\n",
        encoding="utf-8",
    )
    fixture = observe(film, _project(), "s1", "home", ball_csv=ball)
    assert fixture["events"] == [{"id": "motion-3", "time": 0.3, "ball": [35.0, 40.0],
                                  "cue": "near_ball", "candidateSkill": None, "radius": 85}]
    normalize_fixture(fixture)


def test_empty_ball_rows_and_gaps_do_not_create_candidates(tmp_path):
    film = _write_clip(tmp_path / "moving-player.mkv", variable_rate=True)
    ball = tmp_path / "ball.csv"
    ball.write_text(
        "frame,seconds,x_px,y_px,confidence\n"
        "12,9.0,20,40,0.9\n13,9.1,,,\n14,9.2,35,40,0.9\n15,9.3,20,40,0.9\n"
        "99,9.9,10,90,0.9\n",
        encoding="utf-8",
    )
    fixture = observe(film, _project(), "s1", "home", ball_csv=ball)
    assert fixture["events"] == []
    source_times = [frame["time"] for frame in fixture["frames"]]
    assert source_times[4] - source_times[3] > source_times[3] - source_times[2]
    assert fixture["frames"][14]["time"] != 9.2


def test_low_reversal_with_moving_read_player_suggests_provisional_dig(tmp_path):
    from vision.tracking import analyze

    film = _write_clip(tmp_path / "moving-player.mkv")
    ball = tmp_path / "ball.csv"
    ball.write_text(
        "frame,seconds,x_px,y_px,confidence\n"
        "13,91.3,80,75,0.9\n14,91.4,80,100,0.9\n15,91.5,80,75,0.9\n",
        encoding="utf-8",
    )
    readings = tmp_path / "readings.csv"
    readings.write_text(
        "frame,x1,y1,x2,y2,jersey,confidence\n"
        "13,60,20,88,115,7,0.9\n14,60,20,88,115,7,0.9\n15,60,20,88,115,7,0.9\n",
        encoding="utf-8",
    )
    fixture = observe(film, _project(), "s1", "home", ball_csv=ball, jersey_csv=readings)
    result = analyze(fixture)
    assert fixture["events"][0]["candidateSkill"] == "dig"
    assert len(result["suggestions"]) == 1
    assert result["suggestions"][0]["eventId"] == "motion-14"
    assert result["suggestions"][0]["skill"] == "dig"
    assert result["suggestions"][0]["playerId"] == "p1"
    assert result["suggestions"][0]["time"] == fixture["frames"][14]["time"]
    assert result["suggestions"][0]["status"] == "provisional"


def test_supplied_jersey_reading_matches_detection_box(tmp_path):
    film = _write_clip(tmp_path / "moving-player.mkv")
    readings = tmp_path / "readings.csv"
    readings.write_text("frame,x1,y1,x2,y2,jersey,confidence\n13,20,30,65,110,7,0.8\n", encoding="utf-8")
    fixture = observe(film, _project(), "s1", "home", jersey_csv=readings, auto_jersey=True)
    # The synthetic foreground mask box overlaps the supplied crop, so its reading is retained.
    assert any(d.get("jersey") == "7" for frame in fixture["frames"] for d in frame["detections"])


def test_auto_jersey_cli_is_opt_in_and_exports_review_crops(tmp_path):
    import json
    from vision.observe import main

    film = _write_clip(tmp_path / "moving-player.mkv")
    project = tmp_path / "project.json"
    project.write_text(json.dumps(_project()), encoding="utf-8")
    output = tmp_path / "observations.json"
    crops = tmp_path / "crops"
    result = main(["--film", str(film), "--project", str(project), "--set-id", "s1", "--side", "home",
                   "--auto-jersey", "--jersey-crop-dir", str(crops), "--output", str(output)])
    assert result == 0
    fixture = json.loads(output.read_text(encoding="utf-8"))
    detections = [item for frame in fixture["frames"] for item in frame["detections"]]
    assert detections
    assert all(item["jersey"] is None and item["truthPlayerId"] is None for item in detections)
    assert list(crops.glob("*.png"))


def test_named_rally_selects_its_active_lineup_and_rejects_unknown_id():
    from vision.observe import load_project_lineup

    project = _project()
    for index in range(3, 9):
        project["home"]["players"].append({"id": f"p{index}", "name": f"Player {index}", "number": str(index)})
    set_obj = project["sets"][0]
    set_obj["homeLineup"] = ["p1", "p3", "p4", "p5", "p6", "p7"]
    set_obj["rallies"] = [{"id": "r1"}, {"id": "r2"}]
    set_obj["changes"] = [{"id": "sub1", "rallyId": "r2", "kind": "substitution",
                           "team": "home", "slot": 1, "playerId": "p8", "lineupVersion": 1}]
    players, lineup = load_project_lineup(project, "s1", "home", "r2")
    assert [item["id"] for item in players] == ["p8", "p3", "p4", "p5", "p6", "p7"]
    assert lineup[0] == {"id": "p8", "jersey": "8"}
    import pytest
    with pytest.raises(ValueError, match="unknown rally id"):
        load_project_lineup(project, "s1", "home", "r99")


def test_a_blank_number_is_no_jersey_for_the_lineup():
    project = {
        "home": {"players": [{"id": "p1", "name": "Sam", "number": ""}, {"id": "p2", "name": "Ari", "number": "  "},
                             {"id": "p3", "name": "Bo", "number": "4"}]},
        "sets": [{"id": "s1", "homeLineup": ["p1", "p2", "p3"]}],
    }
    _, lineup = load_project_lineup(project, "s1", "home")
    assert lineup == [{"id": "p1", "jersey": None}, {"id": "p2", "jersey": None}, {"id": "p3", "jersey": "4"}]
