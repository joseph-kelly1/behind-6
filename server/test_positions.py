"""Positions job, names, entries, access, backup and deletion. No model and no real film reading."""

import io
import json
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from server import positions
from server.main import create_app
from server.store import Store
from server.test_stage3 import login, setup_club
from server.vision_bridge import process_sample_dir
from vision import models, positions as vision_positions
from vision.placement import ZONES

ORIGIN = {"Origin": "http://testserver"}
CORNERS = [[50, 475], [910, 475], [700, 130], [260, 130]]
CALIBRATION = {"id": "cal1", "start": 0, "corners": CORNERS, "width": 960, "height": 540, "version": 1}
# The sample's first rally: home is near, serves and starts in rotation 1.
LINEUP = ["h1", "h2", "h3", "h4", "h5", "h6"]


def pixel(x, y):
    back = np.linalg.inv(vision_positions.floor_matrix({"corners": CORNERS}))
    out = back @ np.array([x, y, 1.0])
    return float(out[0] / out[2]), float(out[1] / out[2])


class FakePeople:
    """Six players in their zones. The server is off camera and h3 has no number to read."""

    made = 0
    hidden = {"h1"}
    extra: list = []

    def __init__(self):
        FakePeople.made += 1

    def places(self):
        found = [(player, ZONES[position][0], 9 - ZONES[position][1]) for position, player in enumerate(LINEUP, 1)]
        return [item for item in found if item[0] not in self.hidden] + list(self.extra)

    def find(self, image):
        found = []
        for _, x, y in self.places():
            u, v = pixel(x, y)
            found.append({"box": [u - 10, v - 60, u + 10, v], "score": 0.9})
        return found

    def read_number(self, image, box):
        numbers = {"h2": "4", "h4": "9", "h5": "11", "h6": "12"}
        for player, x, y in self.places():
            if abs(pixel(x, y)[0] - (box[0] + box[2]) / 2) < 1 and abs(pixel(x, y)[1] - box[3]) < 1:
                return {numbers[player]: 0.9} if player in numbers else {}
        return {}


class StillCamera:
    def __init__(self, reference):
        pass

    def to_reference(self, image):
        return np.eye(3)


def fake_frames(film, start, end):
    image = np.full((540, 960, 3), 90, np.uint8)
    seconds = start
    while seconds <= end:
        yield seconds, image
        seconds += 0.2


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    FakePeople.made, FakePeople.hidden, FakePeople.extra = 0, {"h1"}, []
    monkeypatch.setattr(positions, "People", FakePeople)
    monkeypatch.setattr(positions, "Camera", StillCamera)
    monkeypatch.setattr(positions, "frame_at", lambda film, seconds: None)
    monkeypatch.setattr(vision_positions, "_frames", fake_frames)
    monkeypatch.setattr(models, "installed", lambda: True)


def save(client, project):
    response = client.put("/api/project", json=project, headers=ORIGIN)
    assert response.status_code == 200, response.text
    return response.json()


def prepare(client, rallies=3, calibrations=(CALIBRATION,), switches=None):
    enabled = switches or {"playerTracking": True, "jerseyReading": True}
    assert client.patch("/api/tracking/settings", json={"enabled": enabled}, headers=ORIGIN).status_code == 200
    project = client.get("/api/project").json()
    set_obj = project["sets"][0]
    set_obj["rallies"] = set_obj["rallies"][:rallies]
    set_obj["calibrations"] = list(calibrations)
    project["home"]["players"][2]["number"] = ""
    return save(client, project)


def app_client(path):
    app = create_app(Store(path, sample_dir=process_sample_dir()))
    app.state.jobs.autostart = False  # Tests run the worker themselves.
    return TestClient(app)


@pytest.fixture
def client(tmp_path):
    client = app_client(tmp_path / "data")
    prepare(client)
    return client


def start(client, set_id="set-1"):
    return client.post("/api/jobs", json={"kind": "positions", "setId": set_id}, headers=ORIGIN)


def track(client):
    response = start(client)
    assert response.status_code == 200, response.text
    assert client.app.state.jobs.run_once()
    job = client.get(f"/api/jobs/{response.json()['id']}").json()
    assert job["status"] == "done", job
    return job["result"]


def listing(client):
    return client.get("/api/positions", params={"setId": "set-1"}).json()["rallies"]


def detail(client, rally_id="r1"):
    return client.get("/api/positions/rally", params={"setId": "set-1", "rallyId": rally_id}).json()


def player(rally, player_id):
    return next(item for item in rally["players"] if item["playerId"] == player_id)


def put(client, **entry):
    body = {"setId": "set-1", "rallyId": "r1", "kind": "name", **entry}
    return client.put("/api/positions/entries", json=body, headers=ORIGIN)


def test_the_job_tracks_only_what_changed_and_loads_the_models_once(client):
    assert track(client) == {"tracked": 3, "kept": 0, "skipped": []}
    assert FakePeople.made == 1
    assert track(client) == {"tracked": 0, "kept": 3, "skipped": []}
    assert FakePeople.made == 1
    project = client.get("/api/project").json()
    project["sets"][0]["rallies"][1]["end"] += 0.5
    save(client, project)
    assert [rally["status"] for rally in listing(client)] == ["ready", "outOfDate", "ready"]
    assert track(client)["tracked"] == 1
    project = client.get("/api/project").json()
    project["sets"][0]["calibrations"] = [{**CALIBRATION, "version": 2}]
    save(client, project)
    assert track(client)["tracked"] == 3


def test_rallies_before_the_first_calibration_are_skipped_and_listed(client):
    project = client.get("/api/project").json()
    project["sets"][0]["calibrations"] = [{**CALIBRATION, "start": 7}]
    save(client, project)
    result = track(client)
    assert result["tracked"] == 2
    assert [item["rallyId"] for item in result["skipped"]] == ["r1"]
    first = listing(client)[0]
    assert first["status"] == "skipped" and first["reason"] == positions.BEFORE_CALIBRATION and first["players"] == []


def test_plain_errors_before_the_job_starts(client, monkeypatch):
    assert start(client, "nope").status_code == 404
    monkeypatch.setattr(models, "installed", lambda: False)
    assert start(client).json()["detail"] == models.MISSING
    monkeypatch.setattr(models, "installed", lambda: True)
    project = client.get("/api/project").json()
    for change, message in (
        ({"calibrations": []}, positions.NO_CALIBRATION),
        ({"rallies": [], "changes": []}, "This set has no rallies. Cut rallies first."),
        ({"videoId": None}, "This set has no video. Import or relink film first."),
    ):
        body = json.loads(json.dumps(project))
        body["sets"][0].update(change)
        body["revision"] = client.get("/api/project").json()["revision"]
        save(client, body)
        response = start(client)
        assert response.status_code == 409 and response.json()["detail"] == message, response.text
    client.patch("/api/tracking/settings", json={"enabled": {"playerTracking": False}}, headers=ORIGIN)
    assert start(client).json()["detail"] == positions.OFF
    assert client.get("/api/jobs").json()["jobs"] == []


def test_a_cancelled_job_keeps_the_rallies_it_finished(client, monkeypatch):
    real = positions.track_rally
    calls = []

    def second_is_cancelled(film, begin, *args):
        calls.append(begin)
        if len(calls) == 2:
            job = client.get("/api/jobs").json()["jobs"][0]
            client.post(f"/api/jobs/{job['id']}/cancel", headers=ORIGIN)
            args[-1](0.5)
        return real(film, begin, *args)

    monkeypatch.setattr(positions, "track_rally", second_is_cancelled)
    # Progress is written at most four times a second, so the clock must move for the cancel to be seen.
    ticks = iter(range(10_000))
    monkeypatch.setattr("server.jobs.time.monotonic", lambda: float(next(ticks)))
    job = start(client).json()
    client.app.state.jobs.run_once()
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "cancelled"
    assert [rally["status"] for rally in listing(client)] == ["ready", "missing", "missing"]


def test_names_come_from_numbers_the_rotation_and_the_usual_place(client):
    track(client)
    rally = listing(client)[0]
    assert (rally["status"], rally["team"], rally["serving"], rally["serve"]) == ("ready", "home", True, 2.2)
    assert [item["position"] for item in rally["players"]] == [1, 2, 3, 4, 5, 6]
    assert player(rally, "h2")["source"] == "number"
    assert player(rally, "h3")["source"] == "rotation" and player(rally, "h3")["clear"]
    server = player(rally, "h1")
    assert (server["source"], server["at"], server["anchor"]) == ("expected", None, None)
    assert server["usual"] == {"x": 7.5, "y": 2.0}
    assert "path" not in server
    third = player(detail(client), "h3")
    assert third["at"] == {"x": 4.5, "y": 7.0} and len(third["path"][0]) == 7


def test_a_lineup_edit_takes_effect_without_reading_film(client, monkeypatch):
    track(client)
    monkeypatch.setattr(positions, "track_rally", None)
    project = client.get("/api/project").json()
    lineup = project["sets"][0]["homeLineup"]
    lineup[2], project["sets"][0]["homeLineup"] = "h7", lineup
    save(client, project)
    assert player(listing(client)[0], "h7")["source"] == "rotation"
    assert listing(client)[0]["status"] == "ready"


def test_jersey_votes_are_ignored_when_jersey_reading_is_off(client):
    track(client)
    client.patch("/api/tracking/settings", json={"enabled": {"jerseyReading": False}}, headers=ORIGIN)
    assert {item["source"] for item in listing(client)[0]["players"]} == {"rotation", "expected"}


def test_manual_names_and_spots_are_saved_replaced_and_removed(client):
    FakePeople.extra = [("official", 9.6, 8.5)]
    track(client)
    rally = listing(client)[0]
    official = rally["others"][0]
    assert official["notPlayer"] is False and official["entryIds"] == []
    third = player(rally, "h3")["anchor"]

    first = put(client, **third, playerId="h2").json()
    assert first["createdBy"] == "local reviewer" and first["createdAt"]
    assert player(listing(client)[0], "h2")["source"] == "entered"
    second = put(client, **third, playerId="h3").json()
    assert player(listing(client)[0], "h3")["entryIds"] == [second["id"]]
    assert len(positions.saved_entries(client.app.state.store, "set-1")) == 1

    assert put(client, **official["anchor"], playerId=None).status_code == 200
    assert listing(client)[0]["others"][0]["notPlayer"] is True

    assert put(client, kind="spot", playerId="h1", x=8, y=-1).status_code == 200
    spot = put(client, kind="spot", playerId="h1", x=7, y=-2).json()
    server = player(listing(client)[0], "h1")
    assert (server["source"], server["at"], server["entryIds"]) == ("entered", {"x": 7.0, "y": -2.0}, [spot["id"]])
    assert len(positions.saved_entries(client.app.state.store, "set-1")) == 3

    assert client.delete(f"/api/positions/entries/{spot['id']}", headers=ORIGIN).status_code == 200
    assert player(listing(client)[0], "h1")["source"] == "expected"
    assert client.delete(f"/api/positions/entries/{spot['id']}", headers=ORIGIN).status_code == 404


def test_bad_entries_are_refused_with_400(client):
    track(client)
    anchor = player(listing(client)[0], "h3")["anchor"]
    good = {**anchor, "playerId": "h3"}
    for field, value in (
        ("setId", ["set-1"]), ("rallyId", {}), ("kind", ["name"]), ("kind", "other"),
        ("playerId", []), ("playerId", "a1"), ("playerId", "nobody"),
        ("x", "1"), ("x", True), ("x", -3.1), ("x", 12.1), ("y", -5.1), ("y", 23.1), ("y", 10**400),
        ("time", None), ("time", -1), ("time", 500),
    ):
        response = put(client, **{**good, field: value})
        assert response.status_code == 400, (field, value, response.text)
    for raw in (b"{", b"[]", b'{"setId": "set-1", "rallyId": "r1", "kind": "spot", "playerId": "h1", "x": NaN, "y": 1}'):
        assert client.put("/api/positions/entries", content=raw, headers=ORIGIN).status_code == 400
    assert put(client, kind="spot", playerId=None, x=1, y=1).status_code == 400
    assert put(client, **good, rallyId="r99").status_code == 404
    assert client.get("/api/positions", params={"setId": "nope"}).status_code == 404


def test_only_coaches_and_admins_can_use_positions(tmp_path):
    admin = app_client(tmp_path / "data")
    club_id = setup_club(admin)["club"]["id"]
    prepare(admin)
    admin.post("/api/members", json={"name": "Sam", "password": "password4", "role": "player"}, headers=ORIGIN)
    member = login(admin, club_id, "Sam", "password4")
    assert start(member).status_code == 403
    assert member.get("/api/positions", params={"setId": "set-1"}).status_code == 403
    assert member.get("/api/positions/rally", params={"setId": "set-1", "rallyId": "r1"}).status_code == 403
    assert put(member, kind="spot", playerId="h1", x=1, y=1).status_code == 403
    assert member.delete("/api/positions/entries/pos_1", headers=ORIGIN).status_code == 403
    track(admin)
    assert put(admin, kind="spot", playerId="h1", x=1, y=1).json()["createdBy"] == "Alex"
    assert TestClient(admin.app).get("/api/positions", params={"setId": "set-1"}).status_code == 401


def restore(client, content):
    return client.post(
        "/api/restore",
        data={"revision": str(client.get("/api/project").json()["revision"])},
        files={"file": ("backup.zip", content, "application/zip")},
        headers=ORIGIN,
    )


def test_backups_carry_tracks_and_entries_and_older_backups_still_restore(client, tmp_path):
    track(client)
    assert put(client, kind="spot", playerId="h1", x=7, y=-2).status_code == 200
    before = listing(client)
    backup = client.get("/api/backup", params={"includeMedia": "true"}).content

    other = app_client(tmp_path / "other")
    other.patch("/api/tracking/settings", json={"enabled": {"playerTracking": True, "jerseyReading": True}})
    response = restore(other, backup)
    assert response.status_code == 200, response.text
    assert listing(other) == before

    # An older backup has no positions.json, so what is here stays.
    backup = client.get("/api/backup").content
    old = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(backup)) as source, zipfile.ZipFile(old, "w") as target:
        for name in source.namelist():
            if name.endswith("positions.json"):
                continue
            data = source.read(name)
            if name.endswith("manifest.json"):
                manifest = json.loads(data)
                del manifest["checksums"]["positions.json"]
                data = json.dumps(manifest).encode()
            target.writestr(name, data)
    assert restore(client, old.getvalue()).status_code == 200
    assert listing(client) == before


def test_bad_position_rows_in_a_backup_are_refused():
    row = {"set_id": "s", "rally_id": "r", "video_id": "v", "input_key": "k", "created_at": "now",
           "body": '{"tracks": [{"id": 1, "samples": [[1]], "votes": {}, "clothes": []}]}'}
    for payload in ({}, {"position_tracks": [row], "position_entries": []},
                    {"position_tracks": [{**row, "body": "{}"}], "position_entries": []}):
        with pytest.raises(ValueError):
            positions.checked_positions(payload)


def test_deleting_the_film_deletes_its_tracks_and_entries(client):
    track(client)
    assert put(client, kind="spot", playerId="h1", x=7, y=-2).status_code == 200
    video_id = client.get("/api/project").json()["sets"][0]["videoId"]
    url = f"/api/footage/{video_id}/deletion-preview"
    assert client.get(url, params={"scope": "reels"}).json()["trackedRallies"] == 0
    planned = client.get(url).json()
    assert (planned["trackedRallies"], planned["positionEntries"]) == (3, 1)
    body = {"videoId": video_id, "scope": "film", "digest": planned["digest"]}
    assert client.request("DELETE", f"/api/footage/{video_id}", json=body, headers=ORIGIN).status_code == 200
    store = client.app.state.store
    assert positions.saved_tracks(store, "set-1") == {} and positions.saved_entries(store, "set-1") == []
    assert [rally["status"] for rally in listing(client)] == ["missing"] * 3
