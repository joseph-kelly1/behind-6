import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from fixtures.sample import sample_project
from server.main import create_app
from server.store import Store
from server.vision_bridge import process_sample_dir


def make_store(tmp_path: Path) -> Store:
    return Store(tmp_path / "data", sample_dir=process_sample_dir())


def test_history_lists_saves_newest_first_and_survives_restart(tmp_path):
    store = make_store(tmp_path)
    client = TestClient(create_app(store))
    first = client.get("/api/history").json()
    assert first["revisions"]
    assert first["revisions"][0]["revision"] == 1
    project = client.get("/api/project").json()
    project["name"] = "Edited history sample"
    saved = client.put("/api/project", json=project).json()
    listed = client.get("/api/history").json()["revisions"]
    assert [item["revision"] for item in listed] == [saved["revision"], 1]
    assert listed[0]["summary"]
    assert listed[0]["createdAt"]
    snapshot = client.get("/api/history/1").json()
    assert snapshot["revision"] == 1
    assert snapshot["name"] != "Edited history sample"
    current = client.get(f"/api/history/{saved['revision']}").json()
    assert current["name"] == "Edited history sample"
    missing = client.get("/api/history/99")
    assert missing.status_code == 404

    restarted = TestClient(create_app(make_store(tmp_path)))
    again = restarted.get("/api/history").json()["revisions"]
    assert [item["revision"] for item in again] == [saved["revision"], 1]
    restored_body = restarted.get("/api/history/1").json()
    latest = restarted.get("/api/project").json()
    restored_body["revision"] = latest["revision"]
    restored = restarted.put("/api/project", json=restored_body)
    assert restored.status_code == 200
    body = restored.json()
    assert body["revision"] == latest["revision"] + 1
    assert body["name"] == snapshot["name"]
    after = restarted.get("/api/history").json()["revisions"]
    assert after[0]["revision"] == body["revision"]


def test_stale_put_does_not_write_history(tmp_path):
    client = TestClient(create_app(make_store(tmp_path)))
    project = client.get("/api/project").json()
    project["name"] = "First save"
    assert client.put("/api/project", json=project).status_code == 200
    stale = client.put("/api/project", json=project)
    assert stale.status_code == 409
    revisions = [item["revision"] for item in client.get("/api/history").json()["revisions"]]
    assert revisions == [2, 1]


def test_existing_install_gains_history_without_losing_edits(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    project = sample_project({"set-1": "vid_keep", "set-2": "vid_keep"})
    project["revision"] = 4
    project["name"] = "Existing install"
    project["sets"][0]["rallies"][0]["contacts"][3]["outcome"] = "play"
    db = data / "app.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE project (id INTEGER PRIMARY KEY CHECK (id = 1), body TEXT NOT NULL)")
        conn.execute(
            """CREATE TABLE media (
                video_id TEXT PRIMARY KEY,
                source_name TEXT NOT NULL,
                playback_name TEXT NOT NULL,
                duration REAL NOT NULL,
                fps REAL NOT NULL,
                times TEXT NOT NULL
            )"""
        )
        conn.execute(
            "CREATE TABLE reels (reel_id TEXT PRIMARY KEY, video_name TEXT NOT NULL, manifest_name TEXT NOT NULL)"
        )
        conn.execute("INSERT INTO project (id, body) VALUES (1, ?)", (json.dumps(project),))
        conn.execute(
            "INSERT INTO media VALUES (?, ?, ?, ?, ?, ?)",
            ("vid_keep", "source.mp4", "playback.mp4", 1.0, 10.0, json.dumps([0.0])),
        )
    store = Store(data, sample_dir=process_sample_dir())
    loaded = store.get_project()
    assert loaded["revision"] == 4
    assert loaded["name"] == "Existing install"
    assert loaded["sets"][0]["rallies"][0]["contacts"][3]["outcome"] == "play"
    history = store.list_history()
    assert history[0]["revision"] == 4
    snapshot = store.get_history(4)
    assert snapshot["name"] == "Existing install"
