import json
from pathlib import Path

from fastapi.testclient import TestClient

from scoring.rotations import walk_set
from server.main import create_app
from server.store import Store
from server.vision_bridge import cached_sample, process_sample_dir


SAMPLE_WINDOWS = [
    (2.0, 5.4),
    (8.0, 11.4),
    (14.0, 17.4),
    (20.0, 23.4),
    (26.0, 29.4),
    (32.0, 35.4),
    (38.0, 41.4),
    (44.0, 47.4),
    (50.0, 53.4),
    (56.0, 59.4),
]


def make_client(tmp_path: Path) -> TestClient:
    store = Store(tmp_path / "data", sample_dir=process_sample_dir())
    return TestClient(create_app(store))


def test_clean_install_opens_sample(tmp_path):
    client = make_client(tmp_path)
    project = client.get("/api/project").json()
    assert project["version"] == 1
    assert project["revision"] == 1
    assert len(project["home"]["players"]) >= 6
    assert len(project["away"]["players"]) >= 6
    assert len(project["sets"]) == 2
    assert project["sets"][0]["near"] != project["sets"][1]["near"]
    assert project["sets"][0]["videoId"] == project["sets"][1]["videoId"]
    rallies = project["sets"][0]["rallies"]
    assert len(rallies) == 10
    for rally, window in zip(rallies, SAMPLE_WINDOWS):
        assert rally["start"] == window[0]
        assert rally["end"] == window[1]
        for contact in rally["contacts"]:
            assert window[0] <= contact["time"] <= window[1]
    skills = {contact["skill"] for rally in rallies for contact in rally["contacts"]}
    outcomes = {contact["outcome"] for rally in rallies for contact in rally["contacts"]}
    players = {contact["playerId"] for rally in rallies for contact in rally["contacts"]}
    assert "block" in skills
    assert "dig" in skills
    assert "error" in outcomes
    assert None in players
    linked = [
        contact
        for rally in rallies
        for contact in rally["contacts"]
        if contact["skill"] == "attack" and contact["nextId"]
    ]
    assert linked
    video_id = project["sets"][0]["videoId"]
    assert video_id
    playback = client.get(f"/api/video/{video_id}")
    assert playback.status_code == 200
    ranged = client.get(f"/api/video/{video_id}", headers={"Range": "bytes=0-15"})
    assert ranged.status_code == 206
    assert len(ranged.content) == 16
    timing = client.get(f"/api/video/{video_id}/timing")
    assert timing.status_code == 200
    body = timing.json()
    assert body["duration"] >= 59
    assert body["fps"] >= 25
    assert len(body["times"]) >= 60 * 25
    bad = client.get("/api/video/../etc/passwd")
    assert bad.status_code in (400, 404, 422)
    cors = client.get("/api/project")
    assert "access-control-allow-origin" not in {key.lower() for key in cors.headers}


def test_put_increments_revision_and_rejects_stale_or_invalid(tmp_path):
    client = make_client(tmp_path)
    project = client.get("/api/project").json()
    project["name"] = "Edited sample"
    saved = client.put("/api/project", json=project)
    assert saved.status_code == 200
    body = saved.json()
    assert body["revision"] == 2
    assert body["name"] == "Edited sample"
    stale = client.put("/api/project", json=project)
    assert stale.status_code == 409
    wiped = client.put("/api/project", json={"revision": 2, "name": "nope"})
    assert wiped.status_code == 400
    again = client.get("/api/project").json()
    assert again["revision"] == 2
    assert again["name"] == "Edited sample"
    assert len(again["sets"][0]["rallies"]) == 10


def test_edits_survive_restart(tmp_path):
    data = tmp_path / "data"
    client = TestClient(create_app(Store(data, sample_dir=process_sample_dir())))
    project = client.get("/api/project").json()
    project["sets"][0]["rallies"][0]["contacts"][3]["outcome"] = "play"
    saved = client.put("/api/project", json=project).json()
    restarted = TestClient(create_app(Store(data, sample_dir=process_sample_dir())))
    again = restarted.get("/api/project").json()
    assert again["revision"] == saved["revision"]
    assert again["sets"][0]["rallies"][0]["contacts"][3]["outcome"] == "play"


def test_report_uses_pre_rally_scores_and_verified_stats(tmp_path):
    client = make_client(tmp_path)
    project = client.get("/api/project").json()
    report = client.get("/api/report", params={"setId": "set-1"}).json()
    walked = walk_set(project["sets"][0])
    assert report["rows"][0]["homeScore"] == 0
    assert report["rows"][0]["awayScore"] == 0
    assert report["rows"][0]["server"] == "home"
    assert report["homeScore"] == walked["homeScore"]
    assert report["awayScore"] == walked["awayScore"]
    assert report["homePointsConceded"] == walked["awayScore"]
    assert report["awayPointsConceded"] == walked["homeScore"]
    replay_row = next(row for row in report["rows"] if row["rallyId"] == "r8")
    next_row = next(row for row in report["rows"] if row["rallyId"] == "r9")
    assert replay_row["homeScore"] == next_row["homeScore"]
    assert replay_row["awayScore"] == next_row["awayScore"]
    assert replay_row["homeRotation"] == next_row["homeRotation"]
    home_server = next(row for row in report["stats"] if row["playerId"] == "h1")
    assert home_server["aces"] == 1
    assert home_server["errors"] == 0
    unknown = next(row for row in report["stats"] if row["team"] == "home" and row["playerId"] is None)
    assert unknown["team"] == "home"
    assert unknown["playerId"] is None
    replay_server = next(row for row in report["stats"] if row["playerId"] == "h2")
    assert replay_server["aces"] == 0


def test_import_video_suggestions_reel_and_restore(tmp_path):
    client = make_client(tmp_path)
    sample = cached_sample()["source"]
    with Path(sample).open("rb") as handle:
        imported = client.post("/api/video", files={"file": ("clip.mp4", handle, "video/mp4")})
    assert imported.status_code == 200
    info = imported.json()
    assert info["videoId"]
    assert info["duration"] > 0
    assert info["times"]
    timing = client.get(f"/api/video/{info['videoId']}/timing").json()
    assert timing["times"] == info["times"]
    manifest = tmp_path / "proposal.json"
    manifest.write_text(json.dumps({"intervals": [{"start": 2.0, "end": 5.4}, {"start": 8.0, "end": 11.4}]}))
    with manifest.open("rb") as handle:
        suggested = client.post(
            "/api/suggestions",
            data={"videoId": info["videoId"]},
            files={"file": ("manifest.json", handle, "application/json")},
        )
    assert suggested.status_code == 200
    intervals = suggested.json()["intervals"]
    assert intervals[0]["start"] == 2.0
    detected = client.post("/api/suggestions", data={"videoId": info["videoId"]})
    assert detected.status_code == 200
    assert "intervals" in detected.json()
    reel = client.post(
        "/api/reel",
        json={
            "videoId": info["videoId"],
            "intervals": [
                {"id": "r1", "start": 2.0, "end": 5.4},
                {"id": "r1b", "start": 2.5, "end": 5.4},
            ],
            "before": 0.5,
            "after": 0.5,
        },
    )
    assert reel.status_code == 200
    urls = reel.json()
    video = client.get(urls["url"])
    manifest_file = client.get(urls["manifestUrl"])
    assert video.status_code == 200
    assert manifest_file.status_code == 200
    project = client.get("/api/project").json()
    exported = json.loads(json.dumps(project))
    blank = make_client(tmp_path / "blank")
    current = blank.get("/api/project").json()
    exported["revision"] = current["revision"]
    restored = blank.put("/api/project", json=exported)
    assert restored.status_code == 200
    again = blank.get("/api/project").json()
    assert again["sets"][0]["rallies"][2]["contacts"][4]["skill"] == "dig"
    assert again["sets"][0]["rallies"][0]["contacts"][3]["end"]["y"] == -0.6


def test_calibrate_maps_corners(tmp_path):
    client = make_client(tmp_path)
    response = client.post(
        "/api/calibrate",
        json={
            "corners": [[50, 475], [910, 475], [700, 130], [260, 130]],
            "point": [50, 475],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert abs(body["x"] - 0.0) < 0.05
    assert abs(body["y"] - 0.0) < 0.05


def test_malformed_reel_requests_return_400(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "data", sample_dir=process_sample_dir())), raise_server_exceptions=False)
    video_id = client.get("/api/project").json()["sets"][0]["videoId"]
    for body in ([], "reel", {"videoId": video_id, "intervals": [], "before": [1]}, {"videoId": video_id, "after": "soon"}):
        assert client.post("/api/reel", json=body).status_code == 400, body
