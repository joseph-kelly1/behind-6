import copy

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from fixtures.sample import sample_project
from server.store import Store
from server.transfer import register_transfer_routes
from server.validate import validate_project
from server.vision_bridge import process_sample_dir

CALIBRATION = {
    "id": "cal-1",
    "start": 0,
    "corners": [[50, 475], [910, 475], [700, 130], [260, 130]],
    "width": 960,
    "height": 540,
    "version": 2,
    "checks": [{"pixel": [155, 302], "court": {"x": 0, "y": 9}}],
    "error": {"pixels": 4.5, "metres": 0.2},
}
REFERENCE = [
    {"court": {"x": 0, "y": 6}, "pixel": [98.58, 759]},
    {"court": {"x": 9, "y": 6}, "pixel": [1836.55, 759]},
    {"court": {"x": 9, "y": 9}, "pixel": [1541.3, 667]},
    {"court": {"x": 0, "y": 9}, "pixel": [388.35, 667]},
]
SOURCE = {
    "pixel": [480, 300],
    "time": 2.2,
    "pointType": "takeoff",
    "from": "videoClick",
    "calibrationId": "cal-1",
    "calibrationVersion": 2,
    "review": "needsReview",
}


def _calibrated(project: dict) -> dict:
    project["sets"][0]["calibrations"] = [copy.deepcopy(CALIBRATION)]
    project["sets"][0]["rallies"][0]["contacts"][0]["originSource"] = dict(SOURCE)
    return project


def _saved(project: dict) -> tuple:
    set_obj = project["sets"][0]
    return set_obj["calibrations"], set_obj["rallies"][0]["contacts"][0]["originSource"]


@pytest.mark.parametrize(
    "change, message",
    [
        ({"corners": [[50, 475], [50, 475], [700, 130], [260, 130]]}, "different"),
        ({"corners": [[0, 0], [5, 5], [10, 10], [0, 10]]}, "line"),
        ({"corners": [[50, 475], [700, 130], [910, 475], [260, 130]]}, "go near left"),
        ({"corners": [[50, float("nan")], [910, 475], [700, 130], [260, 130]]}, "finite"),
        ({"start": -1}, "inside the film"),
        ({"start": 61}, "inside the film"),
        ({"start": float("inf")}, "inside the film"),
        ({"width": 0}, "width"),
        ({"version": 0}, "version"),
        ({"checks": [{"pixel": [1, 2]}]}, "check points"),
        ({"error": {"pixels": -1, "metres": 0}}, "error"),
    ],
)
def test_bad_calibrations_are_rejected(change, message):
    project = _calibrated(sample_project({"set-1": "vid_sample", "set-2": "vid_sample"}))
    project["sets"][0]["calibrations"][0].update(change)
    with pytest.raises(ValueError, match=message):
        validate_project(project)


def _from_lines(points: object, **extra: object) -> dict:
    project = _calibrated(sample_project({"set-1": "vid_sample", "set-2": "vid_sample"}))
    item = project["sets"][0]["calibrations"][0]
    del item["corners"]
    item.update({"points": points, "width": 1920, "height": 1080, **extra})
    return project


def test_reference_points_replace_corners_that_cannot_be_stored():
    validate_project(_from_lines(copy.deepcopy(REFERENCE)))
    off_screen = copy.deepcopy(CALIBRATION)
    off_screen["corners"] = [[-676, 1068], [2926, 1081], [1500, 640], [500, 650]]
    project = _calibrated(sample_project({"set-1": "vid_sample", "set-2": "vid_sample"}))
    project["sets"][0]["calibrations"] = [off_screen]
    validate_project(project)


@pytest.mark.parametrize(
    "points, extra, message",
    [
        (REFERENCE, {"corners": CALIBRATION["corners"]}, "not both"),
        (None, {}, "not both"),
        (REFERENCE[:3], {}, "four reference points"),
        ([*REFERENCE[:3], {"pixel": [1, 2]}], {}, "four reference points"),
        ([REFERENCE[1], REFERENCE[0], *REFERENCE[2:]], {}, "two sidelines"),
        ([{**point, "court": {"x": point["court"]["x"], "y": 7}} for point in REFERENCE], {}, "two sidelines"),
        ([*REFERENCE[:3], {**REFERENCE[3], "pixel": [98.58, 759]}], {}, "different"),
    ],
)
def test_bad_reference_points_are_rejected(points, extra, message):
    with pytest.raises(ValueError, match=message):
        validate_project(_from_lines(copy.deepcopy(points), **extra))


def test_duplicate_ids_and_bad_point_sources_are_rejected():
    project = _calibrated(sample_project({"set-1": "vid_sample", "set-2": "vid_sample"}))
    project["sets"][0]["calibrations"].append(dict(CALIBRATION, start=30))
    with pytest.raises(ValueError, match="Duplicate calibration id"):
        validate_project(project)
    project = _calibrated(sample_project({"set-1": "vid_sample", "set-2": "vid_sample"}))
    project["sets"][0]["rallies"][0]["contacts"][0]["originSource"]["from"] = "guess"
    with pytest.raises(ValueError, match="originSource"):
        validate_project(project)


def test_calibration_survives_save_reload_backup_and_restore(tmp_path):
    source = Store(tmp_path / "club-a", sample_dir=process_sample_dir())
    source.put_project(_calibrated(source.get_project()))
    reloaded = Store(tmp_path / "club-a", sample_dir=process_sample_dir())
    expected = _saved(_calibrated(reloaded.get_project()))
    assert _saved(reloaded.get_project()) == expected

    def client(store: Store) -> TestClient:
        app = FastAPI()
        register_transfer_routes(app, lambda request: store, lambda request, action: None)
        return TestClient(app)

    backup = client(reloaded).get("/api/backup")
    assert backup.status_code == 200
    dest = Store(tmp_path / "club-b", sample_dir=process_sample_dir())
    restored = client(dest).post(
        "/api/restore",
        data={"revision": str(dest.get_project()["revision"])},
        files={"file": ("backup.zip", backup.content, "application/zip")},
    )
    assert restored.status_code == 200, restored.text
    assert _saved(restored.json()) == expected
    assert _saved(dest.get_project()) == expected


def test_a_calibration_from_earlier_film_never_blocks_a_save():
    project = sample_project({"set-1": "vid_sample", "set-2": "vid_sample"})
    set_obj = project["sets"][0]
    set_obj["duration"] = 20
    set_obj["calibrations"] = [{**CALIBRATION, "start": 50, "earlierFilm": True}]
    validate_project(project)
    set_obj["calibrations"] = [{**CALIBRATION, "start": 50}]
    with pytest.raises(ValueError, match="inside the film"):
        validate_project(project)
    set_obj["calibrations"] = [{**CALIBRATION, "earlierFilm": "yes"}]
    with pytest.raises(ValueError, match="earlierFilm"):
        validate_project(project)
