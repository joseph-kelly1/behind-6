"""Reel jobs and library reels of a match that a restore replaces."""

import threading

from fastapi.testclient import TestClient

from server import vision_bridge
from server.main import create_app
from server.store import Store
from server.test_jobs import fake_render, job_of, project_of, queue, reel_body  # noqa: F401
from server.transfer_archive import write_backup_zip
from server.vision_bridge import process_sample_dir


def make(path):
    store = Store(path, sample_dir=process_sample_dir())
    client = TestClient(create_app(store))
    client.app.state.jobs.autostart = False
    return store, client


def other_match(tmp_path, include_media):
    """A backup of another match, with its own film and its own set and rally ids."""
    store, _ = make(tmp_path / "other")
    project = store.get_project()
    for set_obj in project["sets"]:
        set_obj["id"] = "other-" + set_obj["id"]
        set_obj.pop("changes", None)
        for rally in set_obj["rallies"]:
            rally["id"] = "other-" + rally["id"]
    store.put_project(project)
    path = tmp_path / "other.zip"
    write_backup_zip(path, store, include_media=include_media)
    return path


def restore(client, path):
    with path.open("rb") as handle:
        response = client.post(
            "/api/restore",
            data={"revision": str(project_of(client)["revision"])},
            files={"file": ("backup.zip", handle, "application/zip")},
        )
    assert response.status_code == 200, response.text


def check_old_reel(client, job):
    finished = job_of(client, job)
    assert finished["status"] == "done", finished
    reel = client.get("/api/reels").json()["reels"][0]
    assert reel["reelId"] == finished["result"]["reelId"]
    assert reel["outOfDate"] is True and "removed" in reel["note"]
    assert client.get(reel["url"]).content == b"film"
    rebuild = client.post("/api/jobs", json={"kind": "reel", "rebuildOf": reel["reelId"]})
    assert rebuild.status_code == 409
    assert "removed" in rebuild.json()["detail"]


def test_a_queued_reel_of_the_old_match_renders_and_reads_out_of_date(tmp_path, fake_render):
    _, client = make(tmp_path / "data")
    job = queue(client)
    restore(client, other_match(tmp_path, include_media=True))
    assert client.app.state.jobs.run_once()
    check_old_reel(client, job)


def test_a_reel_running_during_a_restore_finishes_and_reads_out_of_date(tmp_path, monkeypatch):
    _, client = make(tmp_path / "data")
    started, restored = threading.Event(), threading.Event()

    def slow(source, output, intervals, before, after, progress=None):
        started.set()
        assert restored.wait(30)
        output.write_bytes(b"film")
        return {"clips": [{"rallyIds": [item["id"]]} for item in intervals], "rallyIds": []}

    monkeypatch.setattr(vision_bridge, "render", slow)
    job = queue(client)
    runner = threading.Thread(target=client.app.state.jobs.run_once)
    runner.start()
    assert started.wait(10)
    restore(client, other_match(tmp_path, include_media=False))
    restored.set()
    runner.join(30)
    check_old_reel(client, job)
