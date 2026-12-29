import json
import shutil
import threading
import time
from collections import namedtuple
from pathlib import Path

import av
import pytest
from fastapi.testclient import TestClient

from server import imports, jobs, vision_bridge
from server.auth import COOKIE_NAME
from server.main import create_app
from server.store import Store
from server.vision_bridge import process_sample_dir

ORIGIN = {"Origin": "http://testserver"}
Usage = namedtuple("Usage", "total used free")


@pytest.fixture
def client(tmp_path):
    app = create_app(Store(tmp_path / "data", sample_dir=process_sample_dir()))
    app.state.jobs.autostart = False  # Tests run the worker themselves.
    return TestClient(app)


@pytest.fixture
def fake_render(monkeypatch):
    calls = []

    def render(source, output, intervals, before, after, progress=None):
        calls.append(intervals)
        Path(output).write_bytes(b"film")
        return {"clips": [{"rallyIds": [item["id"]]} for item in intervals], "rallyIds": []}

    monkeypatch.setattr(vision_bridge, "render", render)
    return calls


def project_of(client):
    return client.get("/api/project").json()


def save(client, project):
    response = client.put("/api/project", json=project, headers=ORIGIN)
    assert response.status_code == 200, response.text
    return response.json()


def reel_body(project, mode="rally", count=2, **extra):
    set_obj = project["sets"][0]
    rallies = [rally for rally in set_obj["rallies"] if rally["contacts"]][:count]
    if mode == "rally":
        sources = [{"rallyId": rally["id"]} for rally in rallies]
    else:
        sources = [{"rallyId": r["id"], "contactId": r["contacts"][0]["id"]} for r in rallies]
    return {"kind": "reel", "setId": set_obj["id"], "mode": mode, "sources": sources, **extra}


def queue(client, body=None):
    response = client.post("/api/jobs", json=body or reel_body(project_of(client)), headers=ORIGIN)
    assert response.status_code == 200, response.text
    return response.json()


def run(client):
    return client.app.state.jobs.run_once()


def job_of(client, job):
    return client.get(f"/api/jobs/{job['id']}").json()


def reels_of(client):
    return client.get("/api/reels").json()["reels"]


def test_real_reel_job_renders_contact_clips_and_names_the_sources(client):
    project = project_of(client)
    body = reel_body(project, mode="contact", before=0.5, after=0.5)
    job = queue(client, body)
    assert job["status"] == "queued"
    assert run(client)
    done = job_of(client, job)
    assert done["status"] == "done", done["error"]
    assert done["progress"] == 1
    manifest = client.get(done["result"]["manifestUrl"]).json()
    assert manifest["mode"] == "contact"
    assert manifest["duration"] == pytest.approx(2.0, abs=0.1)
    assert [clip["contactIds"] for clip in manifest["clips"]] == [[s["contactId"]] for s in body["sources"]]
    assert manifest["rallyIds"] == [s["rallyId"] for s in body["sources"]]
    assert client.get(done["result"]["url"]).status_code == 200
    reel = reels_of(client)[0]
    assert reel["outOfDate"] is False
    assert reel["projectRevision"] == project["revision"]


def test_duplicate_request_reuses_the_job(client, fake_render):
    first = queue(client)
    assert queue(client)["id"] == first["id"]
    run(client)
    again = queue(client)
    assert again["id"] == first["id"] and again["reused"] and again["status"] == "done"
    assert not run(client)
    assert len(fake_render) == 1
    other = queue(client, reel_body(project_of(client), before=3))
    assert other["id"] != first["id"]
    # A deleted reel is not handed out again.
    client.delete(f"/api/reels/{again['result']['reelId']}", headers=ORIGIN)
    assert queue(client)["id"] != first["id"]


def test_two_workers_racing_claim_one_job_once(client):
    queue(client)
    store = client.app.state.store
    barrier, claimed = threading.Barrier(8), []

    def race(index):
        barrier.wait()
        claimed.append(jobs.claim(store, f"worker-{index}"))

    threads = [threading.Thread(target=race, args=(index,)) for index in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len([item for item in claimed if item]) == 1


def test_expired_lease_is_resumed_and_partial_output_is_removed(client, fake_render):
    job = queue(client)
    store = client.app.state.store
    now = time.time()
    first = jobs.claim(store, "dead", now=now, lease=10)
    assert first["attempts"] == 1
    orphan = store.reel_dir / "reel_orphan"
    orphan.mkdir()
    (orphan / "reel.part.mp4").write_bytes(b"half")
    with jobs.database(store, write=True) as conn:
        conn.execute("UPDATE jobs SET work_reel_id = 'reel_orphan'")
    assert client.get("/api/reel/reel_orphan").status_code == 404
    assert jobs.claim(store, "other", now=now + 5) is None
    with jobs.database(store, write=True) as conn:
        conn.execute("UPDATE jobs SET lease_expires = ?", (time.time() - 1,))
    assert run(client)
    done = job_of(client, job)
    assert done["status"] == "done" and done["attempts"] == 2
    assert not orphan.exists()


def test_attempt_limit_fails_a_job_that_never_finishes(client):
    job = queue(client)
    store = client.app.state.store
    now = time.time()
    for attempt in range(jobs.MAX_ATTEMPTS):
        assert jobs.claim(store, "crashing", now=now + attempt * 100, lease=10)
    assert jobs.claim(store, "crashing", now=now + 1000) is None
    failed = job_of(client, job)
    assert failed["status"] == "failed" and "too many times" in failed["error"]
    assert queue(client)["id"] != job["id"]


def test_heartbeat_keeps_a_long_job_from_being_taken(client, monkeypatch):
    client.app.state.jobs.lease = 3
    store = client.app.state.store
    taken = []

    def expiry():
        with jobs.database(store) as conn:
            return conn.execute("SELECT lease_expires FROM jobs").fetchone()[0]

    def slow(source, output, intervals, before, after, progress=None):
        first = expiry()
        deadline = time.time() + 30
        while expiry() <= first and time.time() < deadline:
            time.sleep(0.05)
        # Past the first lease, the renewed job is still not up for grabs.
        taken.append(jobs.claim(store, "thief", now=first + 0.01))
        Path(output).write_bytes(b"film")
        return {"clips": []}

    monkeypatch.setattr(vision_bridge, "render", slow)
    job = queue(client)
    run(client)
    assert taken == [None]
    assert job_of(client, job)["status"] == "done"


def test_cancel_queued_and_running_jobs(client, monkeypatch):
    queued = queue(client)
    cancelled = client.post(f"/api/jobs/{queued['id']}/cancel", headers=ORIGIN).json()
    assert cancelled["status"] == "cancelled"
    assert not run(client)

    def render(source, output, intervals, before, after, progress=None):
        Path(output).write_bytes(b"half")
        client.post(f"/api/jobs/{running['id']}/cancel", headers=ORIGIN)
        time.sleep(0.3)
        progress(0.5)
        raise AssertionError("the job did not stop")

    monkeypatch.setattr(vision_bridge, "render", render)
    running = queue(client)
    run(client)
    assert job_of(client, running)["status"] == "cancelled"
    assert reels_of(client) == []
    assert list(client.app.state.store.reel_dir.iterdir()) == []


def test_clean_stop_gives_the_job_back_and_restart_finishes_it(client, monkeypatch):
    worker = client.app.state.jobs
    started = threading.Event()

    def endless(source, output, intervals, before, after, progress=None):
        started.set()
        while True:
            time.sleep(0.05)
            progress(0.1)

    monkeypatch.setattr(vision_bridge, "render", endless)
    worker.autostart = True
    job = queue(client)
    assert started.wait(30)
    worker.stop()
    worker.autostart = False
    stopped = job_of(client, job)
    assert stopped["status"] == "queued" and stopped["attempts"] == 0

    def quick(source, output, intervals, before, after, progress=None):
        Path(output).write_bytes(b"film")
        return {"clips": []}

    monkeypatch.setattr(vision_bridge, "render", quick)
    # A new app over the same data picks the job up when it starts.
    app = create_app(Store(client.app.state.store.data_dir, sample_dir=process_sample_dir()))
    with TestClient(app) as restarted:
        deadline = time.time() + 30
        while job_of(restarted, job)["status"] != "done" and time.time() < deadline:
            time.sleep(0.05)
        assert job_of(restarted, job)["status"] == "done"


def test_failed_render_reports_why_and_leaves_no_files(client, monkeypatch):
    def broken(source, output, intervals, before, after, progress=None):
        Path(output).write_bytes(b"half")
        raise ValueError("decoder gave up")

    monkeypatch.setattr(vision_bridge, "render", broken)
    job = queue(client)
    run(client)
    failed = job_of(client, job)
    assert failed["status"] == "failed" and "decoder gave up" in failed["error"]
    assert list(client.app.state.store.reel_dir.iterdir()) == []


@pytest.mark.parametrize("field", ["start", "winner", "playerId", "removed"])
def test_a_correction_to_a_source_marks_the_reel_out_of_date(client, fake_render, field):
    job = queue(client)
    run(client)
    project = project_of(client)
    rally = next(r for r in project["sets"][0]["rallies"] if r["id"] == job["request"]["sources"][0]["rallyId"])
    if field == "start":
        rally["start"] += 0.5
    elif field == "winner":
        rally["winner"] = "away" if rally["winner"] == "home" else "home"
    elif field == "playerId":
        rally["contacts"][0]["playerId"] = None if rally["contacts"][0]["playerId"] else "h1"
    else:
        project["sets"][0]["rallies"].remove(rally)
    save(client, project)
    reel = reels_of(client)[0]
    assert reel["outOfDate"] is True and reel["note"]


def test_unrelated_edits_leave_the_reel_current_and_rebuild_uses_new_times(client, fake_render):
    job = queue(client)
    run(client)
    project = project_of(client)
    project["name"] = "Renamed"
    project["sets"][0]["rallies"][-1]["end"] += 0.2
    project["sets"][0]["rallies"][0]["contacts"][0]["grade"] = "3"
    save(client, project)
    old = reels_of(client)[0]
    assert old["outOfDate"] is False
    # Rebuild renders again even though nothing changed.
    again = queue(client, {"kind": "reel", "rebuildOf": old["reelId"]})
    assert again["id"] != job["id"]
    run(client)
    project = project_of(client)
    project["sets"][0]["rallies"][0]["start"] += 0.5
    save(client, project)
    rebuilt = queue(client, {"kind": "reel", "rebuildOf": old["reelId"]})
    run(client)
    assert fake_render[-1][0]["start"] == project["sets"][0]["rallies"][0]["start"]
    newest = next(r for r in reels_of(client) if r["reelId"] == job_of(client, rebuilt)["result"]["reelId"])
    assert newest["outOfDate"] is False


def test_old_route_records_sources_and_older_reels_stay_listed(client, fake_render):
    project = project_of(client)
    set_obj = project["sets"][0]
    rally = set_obj["rallies"][0]
    response = client.post(
        "/api/reel",
        json={"videoId": set_obj["videoId"], "before": 2, "after": 1,
              "intervals": [{"id": rally["id"], "start": rally["start"], "end": rally["end"]}]},
    )
    assert set(response.json()) == {"url", "manifestUrl"}
    assert reels_of(client)[0]["outOfDate"] is False
    store = client.app.state.store
    with jobs.database(store, write=True) as conn:
        conn.execute("DELETE FROM reel_library")
    old = reels_of(client)[0]
    assert old["outOfDate"] is None and not old["canRebuild"] and "before the library" in old["note"]


def test_delete_removes_derived_files_and_keeps_the_film(client, fake_render):
    queue(client)
    run(client)
    store = client.app.state.store
    film = store.source_path(project_of(client)["sets"][0]["videoId"])
    reel_id = reels_of(client)[0]["reelId"]
    assert client.delete(f"/api/reels/{reel_id}", headers=ORIGIN).status_code == 200
    assert not (store.reel_dir / reel_id).exists()
    assert film.is_file()
    assert reels_of(client) == []
    assert client.get(f"/api/reel/{reel_id}").status_code == 404


def test_suggestions_job_runs_the_local_detector_once(client, monkeypatch):
    calls = []

    def suggest(source, times, duration, proposal=None, progress=None):
        calls.append(source)
        progress(0.5)
        return [{"start": 2.0, "end": 5.0}]

    monkeypatch.setattr(vision_bridge, "suggest", suggest)
    video_id = project_of(client)["sets"][0]["videoId"]
    body = {"kind": "suggestions", "videoId": video_id}
    job = queue(client, body)
    run(client)
    assert job_of(client, job)["result"] == {"intervals": [{"start": 2.0, "end": 5.0}]}
    assert queue(client, body)["id"] == job["id"]
    assert len(calls) == 1


def test_bad_requests_are_refused(client):
    project = project_of(client)
    for body, status in [
        ({"kind": "other"}, 400),
        (reel_body(project, before=60), 400),
        (reel_body(project, mode="contact", before=0, after=0), 400),
        ({**reel_body(project), "sources": []}, 400),
        ({**reel_body(project), "sources": [{"rallyId": "nope"}]}, 409),
        ({"kind": "reel", "rebuildOf": "reel_missing"}, 404),
    ]:
        response = client.post("/api/jobs", json=body, headers=ORIGIN)
        assert response.status_code == status, (body, response.text)


def setup_club(client):
    response = client.post(
        "/api/club/setup", json={"clubName": "Harbor", "name": "Alex", "password": "password1"}, headers=ORIGIN
    )
    assert response.status_code == 200, response.text
    return response.json()["club"]["id"]


def member(client, name, role, club_id):
    created = client.post(
        "/api/members", json={"name": name, "password": "password1", "role": role}, headers=ORIGIN
    )
    assert created.status_code == 200, created.text
    other = TestClient(client.app, headers=ORIGIN)
    login = other.post("/api/login", json={"clubId": club_id, "name": name, "password": "password1"})
    assert COOKIE_NAME in login.cookies
    return other, created.json()["id"]


def policy(client, **switches):
    assert client.patch("/api/policy", json=switches, headers=ORIGIN).status_code == 200


def test_player_access_is_checked_on_request_and_again_when_the_job_runs(client, fake_render):
    club_id = setup_club(client)
    player, _ = member(client, "Robin", "player", club_id)
    project = project_of(client)
    body = reel_body(project)
    assert player.post("/api/jobs", json=body).status_code == 403
    assert player.get("/api/jobs").status_code == 403
    assert player.get("/api/reels").status_code == 403
    coach_job = queue(client)
    assert player.get(f"/api/jobs/{coach_job['id']}").status_code == 403
    assert player.post(f"/api/jobs/{coach_job['id']}/cancel").status_code == 403
    run(client)

    policy(client, playerExport=True)
    video = {"kind": "suggestions", "videoId": project["sets"][0]["videoId"]}
    assert player.post("/api/jobs", json=video).status_code == 403
    coach_reel = reels_of(client)[0]["reelId"]
    assert player.delete(f"/api/reels/{coach_reel}").status_code == 403
    own = player.post("/api/jobs", json=reel_body(project, before=4)).json()
    policy(client, playerExport=False)
    run(client)
    refused = job_of(client, own)
    assert refused["status"] == "failed" and refused["error"] == "Export is not allowed."
    assert len(fake_render) == 1


def test_suggestion_switch_is_rechecked_by_the_worker(client, monkeypatch):
    setup_club(client)
    monkeypatch.setattr(vision_bridge, "suggest", lambda *args, **kwargs: pytest.fail("ran while off"))
    body = {"kind": "suggestions", "videoId": project_of(client)["sets"][0]["videoId"]}
    job = queue(client, body)
    policy(client, ballDetection=False)
    run(client)
    assert job_of(client, job)["status"] == "failed"
    assert client.post("/api/jobs", json=body, headers=ORIGIN).status_code == 403


def test_clubs_cannot_see_or_touch_each_others_jobs_and_reels(client, fake_render):
    setup_club(client)
    mine = queue(client)
    created = client.post(
        "/api/clubs", json={"clubName": "Ridge", "name": "Sam", "password": "password1"}, headers=ORIGIN
    )
    other = TestClient(client.app, headers=ORIGIN)
    other.post("/api/login", json={"clubId": created.json()["id"], "name": "Sam", "password": "password1"})
    theirs = queue(other)
    assert theirs["id"] != mine["id"]
    # One worker finds the jobs in every club store.
    assert run(client) and run(client) and not run(client)
    my_reel = reels_of(client)[0]["reelId"]
    assert [r["reelId"] for r in reels_of(other)] != [my_reel]
    assert [j["id"] for j in other.get("/api/jobs").json()["jobs"]] == [theirs["id"]]
    assert other.get(f"/api/jobs/{mine['id']}").status_code == 404
    assert other.post(f"/api/jobs/{mine['id']}/cancel").status_code == 404
    assert other.delete(f"/api/reels/{my_reel}").status_code == 404
    assert other.get(f"/api/reel/{my_reel}").status_code == 404
    assert other.post("/api/jobs", json={"kind": "reel", "rebuildOf": my_reel}).status_code == 404


def upload(client, data, name="clip.mp4"):
    return client.post("/api/video", files={"file": (name, data, "video/mp4")}, headers=ORIGIN)


def media_folders(client):
    return sorted(path.name for path in client.app.state.store.media_dir.iterdir())


def test_full_disk_refuses_an_import_before_writing(client, monkeypatch):
    before = media_folders(client)
    monkeypatch.setattr(imports.shutil, "disk_usage", lambda path: Usage(10, 9, 1))
    response = upload(client, b"x" * 1000)
    assert response.status_code == 507
    assert "free disk space" in response.json()["detail"]
    assert media_folders(client) == before


def test_full_disk_fails_a_reel_job(client, monkeypatch, fake_render):
    job = queue(client)
    monkeypatch.setattr(imports.shutil, "disk_usage", lambda path: Usage(10, 9, 1))
    run(client)
    assert "free disk space" in job_of(client, job)["error"]
    assert fake_render == []


def test_unreadable_and_failed_imports_leave_no_files(client, monkeypatch):
    before = media_folders(client)
    monkeypatch.setattr(vision_bridge, "prepare", lambda *args: pytest.fail("transcoded a bad film"))
    response = upload(client, b"not a film" * 100)
    assert response.status_code == 400 and "could not be decoded" in response.json()["detail"]
    assert media_folders(client) == before

    def half(source, playback):
        Path(playback).write_bytes(b"half")
        raise ValueError("transcode broke")

    monkeypatch.setattr(vision_bridge, "prepare", half)
    good = (process_sample_dir() / "source.mp4").read_bytes()
    assert upload(client, good).status_code == 400
    assert media_folders(client) == before


@pytest.mark.parametrize("field", ["kind", "mode"])
def test_a_job_field_that_is_not_text_is_refused_as_bad_input(client, field):
    body = reel_body(project_of(client))
    response = client.post("/api/jobs", json={**body, field: []})
    assert response.status_code == 400, response.text


def test_club_setup_moves_a_running_job_and_it_finishes_there(client, monkeypatch, tmp_path):
    started, moved = threading.Event(), threading.Event()

    def slow(source, output, intervals, before, after, progress=None):
        started.set()
        deadline = time.monotonic() + 5
        while not moved.is_set() and time.monotonic() < deadline:
            progress(0.5)
            time.sleep(0.02)
        assert Path(source).is_file()
        Path(output).write_bytes(b"film")
        return {"clips": [{"rallyIds": [item["id"]]} for item in intervals], "rallyIds": []}

    monkeypatch.setattr(vision_bridge, "render", slow)
    worker = client.app.state.jobs
    job = queue(client)
    worker.autostart = True
    worker.wake()
    assert started.wait(10)
    setup = client.post(
        "/api/club/setup", json={"clubName": "Harbor", "name": "Alex", "password": "password1"}, headers=ORIGIN
    )
    moved.set()
    assert setup.status_code == 200, setup.text
    worker.wake()
    deadline = time.monotonic() + 20
    while job_of(client, job)["status"] in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(0.05)
    finished = job_of(client, job)
    assert finished["status"] == "done", finished
    assert finished["attempts"] == 1
    assert client.get(finished["result"]["url"]).content == b"film"
    data = tmp_path / "data"
    assert not (data / "app.sqlite").exists()
    assert not (data / "reels").exists()
    assert len(list((data / "clubs").glob("*/reels/*"))) == 1
