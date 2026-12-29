import io
import json
import threading
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path

import av
import numpy as np
import pytest
from fastapi.testclient import TestClient

from server import footage, jobs, vision_bridge
from server.main import create_app
from server.store import Store
from server.vision_bridge import process_sample_dir

ORIGIN = {"Origin": "http://testserver"}


def make_client(path: Path) -> TestClient:
    app = create_app(Store(path, sample_dir=process_sample_dir()))
    app.state.jobs.autostart = False
    return TestClient(app)


@pytest.fixture
def client(tmp_path):
    return make_client(tmp_path / "data")


@pytest.fixture(autouse=True)
def fake_render(monkeypatch):
    def render(source, output, intervals, before, after, progress=None):
        Path(output).write_bytes(b"film")
        return {"clips": [{"rallyIds": [item["id"]]} for item in intervals], "rallyIds": []}

    monkeypatch.setattr(vision_bridge, "render", render)


def store_of(client) -> Store:
    return client.app.state.hub.local_store


def films(client) -> list:
    response = client.get("/api/footage")
    assert response.status_code == 200, response.text
    return response.json()["films"]


def sample_id(client) -> str:
    return client.get("/api/project").json()["sets"][0]["videoId"]


def short_clip() -> bytes:
    """One second of plain frames. Importing the full sample would take far longer."""
    buffer = io.BytesIO()
    with av.open(buffer, mode="w", format="mp4") as container:
        stream = container.add_stream("libx264", rate=10)
        stream.width, stream.height = 64, 64
        for _ in range(10):
            frame = av.VideoFrame.from_ndarray(np.zeros((64, 64, 3), dtype=np.uint8), format="bgr24")
            container.mux(stream.encode(frame))
        container.mux(stream.encode())
    return buffer.getvalue()


def import_film(client, name="Harbor v Cove.mp4") -> str:
    data = short_clip()
    response = client.post("/api/video", files={"file": (name, data, "video/mp4")}, headers=ORIGIN)
    assert response.status_code == 200, response.text
    return response.json()["videoId"]


def reel_body(client) -> dict:
    set_obj = client.get("/api/project").json()["sets"][0]
    return {"kind": "reel", "setId": set_obj["id"], "sources": [{"rallyId": set_obj["rallies"][0]["id"]}]}


def make_reel(client) -> str:
    job = client.post("/api/jobs", json=reel_body(client), headers=ORIGIN).json()
    assert client.app.state.jobs.run_once()
    return client.get(f"/api/jobs/{job['id']}").json()["result"]["reelId"]


def preview(client, video_id, scope="film") -> dict:
    response = client.get(f"/api/footage/{video_id}/deletion-preview", params={"scope": scope})
    assert response.status_code == 200, response.text
    return response.json()


def delete(client, video_id, scope="film", digest=None, repeat=None):
    digest = digest or preview(client, video_id, scope)["digest"]
    body = {"videoId": repeat or video_id, "scope": scope, "digest": digest}
    return client.request("DELETE", f"/api/footage/{video_id}", json=body, headers=ORIGIN)


def patch(client, video_id, **changes):
    return client.patch(f"/api/footage/{video_id}", json=changes, headers=ORIGIN)


def test_sample_and_import_defaults(client):
    sample = films(client)[0]
    assert sample["synthetic"] and sample["name"] == "Synthetic sample film"
    assert [sample["teamReview"], sample["modelImprovement"], sample["publicDemo"]] == [
        "allowed", "not_recorded", "not_recorded",
    ]
    assert [item["name"] for item in sample["sets"]] == ["Set 1", "Set 2"]
    assert sample["originalBytes"] > 0 and sample["playbackBytes"] > 0
    video_id = import_film(client)
    added = next(item for item in films(client) if item["videoId"] == video_id)
    assert added["name"] == "Harbor v Cove" and not added["synthetic"] and added["importedAt"]


def test_patch_checks_values_and_shows_overdue_without_deleting(client):
    video_id = sample_id(client)
    past = (date.today() - timedelta(days=3)).isoformat()
    response = patch(client, video_id, keepUntil=past, recordedOn="2026-03-01", consentNote="Coach Ana agreed",
                     publicDemo="not_allowed")
    assert response.status_code == 200, response.text
    item = films(client)[0]
    assert item["daysOverdue"] == 3 and item["consentNote"] == "Coach Ana agreed" and item["originalBytes"]
    assert patch(client, video_id, teamReview="yes").status_code == 400
    assert patch(client, video_id, keepUntil="soon").status_code == 400
    assert patch(client, video_id, imported="2020-01-01").status_code == 400
    assert patch(client, "vid_nothing", name="x").status_code == 404


def test_playback_scope_keeps_the_original_and_rebuild_restores_it(client):
    video_id = sample_id(client)
    source = store_of(client).source_path(video_id)
    original = source.read_bytes()
    listed = preview(client, video_id, "playback")
    assert [item["path"] for item in listed["files"]] == [f"media/{video_id}/playback.mp4"]
    assert delete(client, video_id, "playback").status_code == 200
    assert source.read_bytes() == original
    gone = client.get(f"/api/video/{video_id}")
    assert gone.status_code == 404 and "rebuild" in gone.json()["detail"]
    assert films(client)[0]["missingPlayback"]
    rebuilt = client.post(f"/api/footage/{video_id}/rebuild-playback", headers=ORIGIN)
    assert rebuilt.status_code == 200, rebuilt.text
    assert client.get(f"/api/video/{video_id}").status_code == 200
    assert source.read_bytes() == original


def test_missing_original_blocks_playback_delete_and_jobs_say_relink(client):
    video_id = sample_id(client)
    store_of(client).source_path(video_id).unlink()
    assert delete(client, video_id, "playback").status_code == 409
    assert store_of(client).playback_path(video_id).is_file()
    for body in (reel_body(client), {"kind": "suggestions", "videoId": video_id}):
        response = client.post("/api/jobs", json=body, headers=ORIGIN)
        assert response.status_code == 404 and "Relink" in response.json()["detail"]
    rebuilt = client.post(f"/api/footage/{video_id}/rebuild-playback", headers=ORIGIN)
    assert rebuilt.status_code == 404 and "Relink" in rebuilt.json()["detail"]


def test_reel_deletion_never_touches_the_film(client):
    video_id = sample_id(client)
    reel_id = make_reel(client)
    direct = client.post("/api/reel", json={"videoId": video_id, "intervals": [{"id": "x", "start": 1, "end": 2}]},
                         headers=ORIGIN)
    assert direct.status_code == 200, direct.text
    other = import_film(client)
    folder = store_of(client).media_dir / video_id
    before = {path.name: path.read_bytes() for path in folder.iterdir()}
    assert preview(client, video_id, "reels")["reels"] == 2
    assert delete(client, video_id, "reels").status_code == 200
    assert client.get(f"/api/reel/{reel_id}").status_code == 404
    assert not list(store_of(client).reel_dir.iterdir())
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before
    assert store_of(client).source_path(other).is_file()


def test_film_scope_removes_everything_of_one_film_shared_by_two_sets(client):
    video_id = sample_id(client)
    other = import_film(client)
    make_reel(client)
    store = store_of(client)
    proposal = json.dumps({"intervals": [{"start": 1, "end": 2}]}).encode()
    response = client.post("/api/suggestions", data={"videoId": video_id},
                           files={"file": ("cuts.json", proposal, "application/json")}, headers=ORIGIN)
    assert response.status_code == 200, response.text
    stray = store.upload_dir / "prop_older.json"
    stray.write_text("{}")
    queued = client.post("/api/jobs", json={"kind": "suggestions", "videoId": video_id}, headers=ORIGIN).json()
    before = client.get("/api/project").json()
    listed = preview(client, video_id)
    assert [item["name"] for item in listed["sets"]] == ["Set 1", "Set 2"]
    assert listed["reels"] == 1 and [job["id"] for job in listed["jobs"]] == [queued["id"]]
    assert listed["bytes"] == sum(item["bytes"] for item in listed["files"])
    assert any("Backups" in line for line in listed["stays"])
    assert any("older uploaded" in line for line in listed["stays"])
    response = delete(client, video_id)
    assert response.status_code == 200, response.text
    assert not (store.media_dir / video_id).exists()
    assert not list(store.reel_dir.iterdir())
    assert list(store.upload_dir.iterdir()) == [stray]
    assert store.source_path(other).is_file() and store.playback_path(other).is_file()
    assert client.get(f"/api/jobs/{queued['id']}").json()["status"] == "cancelled"
    assert client.get("/api/project").json() == before
    gone = client.get(f"/api/video/{video_id}")
    assert gone.status_code == 404 and "Relink" in gone.json()["detail"]
    item = next(entry for entry in films(client) if entry["videoId"] == video_id)
    assert item["missingOriginal"] and [entry["name"] for entry in item["sets"]] == ["Set 1", "Set 2"]


def test_changed_state_and_wrong_repeat_are_refused(client):
    video_id = sample_id(client)
    digest = preview(client, video_id)["digest"]
    assert delete(client, video_id, digest=digest, repeat="vid_other").status_code == 400
    make_reel(client)
    stale = delete(client, video_id, digest=digest)
    assert stale.status_code == 409 and "Nothing was deleted" in stale.json()["detail"]
    reels_digest = preview(client, video_id, "reels")["digest"]
    assert delete(client, video_id, "film", digest=reels_digest).status_code == 409
    assert store_of(client).source_path(video_id).is_file()


def test_path_escapes_are_refused_and_outside_files_stay(client, tmp_path):
    video_id = import_film(client)
    store = store_of(client)
    outside = tmp_path / "outside"
    outside.mkdir()
    keep = outside / "playback.mp4"
    keep.write_bytes(b"keep")
    with store.connect() as conn:
        conn.execute("UPDATE media SET playback_name = ? WHERE video_id = ?", ("../../../outside/playback.mp4", video_id))
    assert client.get(f"/api/footage/{video_id}/deletion-preview", params={"scope": "playback"}).status_code == 409
    for parts in (["media", ".."], ["media", "a/../.."], ["other", "x"], ["media"]):
        with pytest.raises(footage.Unsafe):
            footage._target(store, parts)
    # A film folder that links elsewhere is refused.
    folder = store.media_dir / video_id
    folder.rename(tmp_path / "moved")
    folder.symlink_to(outside, target_is_directory=True)
    assert client.get(f"/api/footage/{video_id}/deletion-preview").status_code == 409
    assert keep.read_bytes() == b"keep"
    # A link inside the folder is removed, and what it points at stays.
    folder.unlink()
    (tmp_path / "moved").rename(folder)
    (folder / "link").symlink_to(outside, target_is_directory=True)
    assert delete(client, video_id).status_code == 200
    assert keep.read_bytes() == b"keep" and not folder.exists()
    assert client.get("/api/footage/..%2F..%2Fx/deletion-preview").status_code in (400, 404)


def test_running_job_is_stopped_before_the_film_goes(client, monkeypatch):
    video_id = sample_id(client)
    started = threading.Event()

    def slow(source, output, intervals, before, after, progress=None):
        started.set()
        for _ in range(500):
            time.sleep(0.02)
            progress(0.1)
        raise AssertionError("never cancelled")

    monkeypatch.setattr(vision_bridge, "render", slow)
    job = client.post("/api/jobs", json=reel_body(client), headers=ORIGIN).json()
    worker = threading.Thread(target=client.app.state.jobs.run_once)
    worker.start()
    assert started.wait(10)
    response = delete(client, video_id)
    worker.join(10)
    assert response.status_code == 200, response.text
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "cancelled"
    assert not list(store_of(client).reel_dir.iterdir())
    assert not (store_of(client).media_dir / video_id).exists()


def test_a_job_that_will_not_stop_refuses_the_delete(client, monkeypatch):
    video_id = sample_id(client)
    client.post("/api/jobs", json=reel_body(client), headers=ORIGIN)
    assert jobs.claim(store_of(client), "someone else") is not None
    monkeypatch.setattr(footage, "CANCEL_WAIT", 0.3)
    response = delete(client, video_id)
    assert response.status_code == 409 and "Nothing was deleted" in response.json()["detail"]
    assert store_of(client).source_path(video_id).is_file()


def test_reel_render_that_finishes_after_deletion_leaves_nothing(client, monkeypatch):
    video_id = sample_id(client)
    store = store_of(client)

    def deleting(source, output, intervals, before, after, progress=None):
        Path(output).write_bytes(b"film")
        assert delete(client, video_id).status_code == 200
        return {"clips": [], "rallyIds": []}

    monkeypatch.setattr(vision_bridge, "render", deleting)
    with pytest.raises(FileNotFoundError):
        store.save_reel(video_id, [{"id": "a", "start": 1, "end": 2}], 0, 0)
    assert not list(store.reel_dir.iterdir())


@pytest.mark.parametrize("scope", ["playback", "reels", "film"])
def test_interrupted_delete_finishes_after_a_restart(tmp_path, monkeypatch, scope):
    client = make_client(tmp_path / "data")
    video_id = sample_id(client)
    make_reel(client)
    real = footage._remove

    def fail(path):
        raise OSError("disk went away")

    monkeypatch.setattr(footage, "_remove", fail)
    broken = delete(client, video_id, scope)
    assert broken.status_code == 500 and "finish" in broken.json()["detail"]
    monkeypatch.setattr(footage, "_remove", real)

    again = make_client(tmp_path / "data")
    item = next(entry for entry in films(again) if entry["videoId"] == video_id)
    assert item["deletionPending"] == scope
    other_scope = "reels" if scope != "reels" else "film"
    assert again.get(f"/api/footage/{video_id}/deletion-preview", params={"scope": other_scope}).status_code == 409
    if scope == "playback":
        assert again.post(f"/api/footage/{video_id}/rebuild-playback", headers=ORIGIN).status_code == 409
    listed = preview(again, video_id, scope)
    assert listed["resuming"] and listed["files"]
    assert delete(again, video_id, scope).status_code == 200
    assert all(entry["deletionPending"] is None for entry in films(again))
    store = store_of(again)
    if scope == "playback":
        assert store.source_path(video_id).is_file() and not store.playback_path(video_id).exists()
    else:
        assert not list(store.reel_dir.iterdir())
    assert (store.media_dir / video_id).exists() == (scope != "film")


def setup_club(tmp_path):
    admin = make_client(tmp_path / "root")
    session = admin.post("/api/club/setup", json={"clubName": "Harbor", "name": "Alex", "password": "password1"},
                         headers=ORIGIN).json()
    club_id = session["club"]["id"]
    people = {}
    for role, name in (("coach", "Casey"), ("player", "Pat")):
        made = admin.post("/api/members", json={"name": name, "password": "password1", "role": role}, headers=ORIGIN)
        assert made.status_code == 200, made.text
        people[role] = TestClient(admin.app)
        login = people[role].post("/api/login", json={"clubId": club_id, "name": name, "password": "password1"},
                                  headers=ORIGIN)
        assert login.status_code == 200, login.text
    return admin, people["coach"], people["player"]


def test_roles_and_team_review(tmp_path):
    admin, coach, player = setup_club(tmp_path)
    video_id = sample_id(admin)
    patch_policy = admin.patch("/api/policy", json={"playerExport": True}, headers=ORIGIN)
    assert patch_policy.status_code == 200
    made = admin.post("/api/reel", json={"videoId": video_id, "intervals": [{"id": "x", "start": 1, "end": 2}]},
                      headers=ORIGIN).json()
    assert patch(admin, video_id, consentNote="Parents of Sam agreed").status_code == 200
    assert "consentNote" in films(coach)[0] and "consentNote" not in films(player)[0]
    assert player.get(f"/api/video/{video_id}").status_code == 200
    assert player.get(made["url"]).status_code == 200
    for person in (coach, player):
        assert patch(person, video_id, name="x").status_code == 403
        assert person.get(f"/api/footage/{video_id}/deletion-preview").status_code == 403
        assert delete(person, video_id, digest="x").status_code == 403
        assert person.post(f"/api/footage/{video_id}/rebuild-playback", headers=ORIGIN).status_code == 403
    assert player.post(f"/api/footage/{video_id}/carry-restriction", json={"from": video_id},
                       headers=ORIGIN).status_code == 403
    assert TestClient(admin.app).get("/api/footage").status_code == 401
    for value in ("not_allowed", "not_recorded"):
        assert patch(admin, video_id, teamReview=value).status_code == 200
        for url in (f"/api/video/{video_id}", made["url"], made["manifestUrl"]):
            refused = player.get(url)
            assert refused.status_code == 403 and "not allowed" in refused.json()["detail"]
            assert coach.get(url).status_code == 200
            assert admin.get(url).status_code == 200
        assert player.post("/api/jobs", json=reel_body(admin), headers=ORIGIN).status_code == 403
        assert player.post("/api/reel", json={"videoId": video_id, "intervals": []}, headers=ORIGIN).status_code == 403


def test_clubs_cannot_see_or_delete_each_others_film(tmp_path):
    admin, _coach, _player = setup_club(tmp_path)
    video_id = sample_id(admin)
    made = admin.post("/api/clubs", json={"clubName": "Cove", "name": "Riley", "password": "password1"},
                      headers=ORIGIN).json()
    rival = TestClient(admin.app)
    assert rival.post("/api/login", json={"clubId": made["id"], "name": "Riley", "password": "password1"},
                      headers=ORIGIN).status_code == 200
    assert video_id not in [item["videoId"] for item in films(rival)]
    assert rival.get(f"/api/footage/{video_id}/deletion-preview").status_code == 404
    assert patch(rival, video_id, name="x").status_code == 404
    assert delete(rival, video_id, digest="x").status_code == 404
    assert admin.get(f"/api/video/{video_id}").status_code == 200


def test_relink_keeps_a_team_review_restriction_and_never_grants(client):
    old = sample_id(client)
    patch(client, old, teamReview="not_allowed", publicDemo="allowed")
    new = import_film(client)
    url = f"/api/footage/{new}/carry-restriction"
    assert client.post(url, json={"from": old}, headers=ORIGIN).status_code == 200
    item = next(entry for entry in films(client) if entry["videoId"] == new)
    assert item["teamReview"] == "not_allowed" and item["publicDemo"] == "not_recorded"


def test_old_database_gets_records_and_an_old_reel_is_left_alone(tmp_path):
    client = make_client(tmp_path / "data")
    video_id = sample_id(client)
    store = store_of(client)
    folder = store.reel_dir / "reel_old"
    folder.mkdir()
    (folder / "reel.mp4").write_bytes(b"old")
    (folder / "manifest.json").write_text("{}")
    with store.connect() as conn:
        conn.execute("INSERT INTO reels VALUES ('reel_old', 'reel.mp4', 'manifest.json')")
        for table in ("footage", "footage_uploads", "footage_deletions", "jobs", "reel_library"):
            conn.execute(f"DROP TABLE IF EXISTS {table}")
    again = make_client(tmp_path / "data")
    assert films(again)[0]["synthetic"]
    listed = preview(again, video_id)
    assert any("earlier reels" in line for line in listed["stays"])
    assert delete(again, video_id).status_code == 200
    assert (folder / "reel.mp4").is_file()


def backup(client) -> bytes:
    response = client.get("/api/backup", params={"includeMedia": "true"})
    assert response.status_code == 200
    return response.content


def restore(client, content: bytes):
    revision = client.get("/api/project").json()["revision"]
    return client.post("/api/restore", data={"revision": str(revision)},
                       files={"file": ("b.zip", content, "application/zip")}, headers=ORIGIN)


def rewrite(content: bytes, change) -> bytes:
    """Rewrite a backup with footage.json removed or replaced."""
    import hashlib

    source = zipfile.ZipFile(io.BytesIO(content))
    names = {name: source.read(name) for name in source.namelist()}
    manifest = json.loads(names["behind6-backup/manifest.json"])
    change(names, manifest)
    if "behind6-backup/footage.json" in names:
        manifest["checksums"]["footage.json"] = hashlib.sha256(names["behind6-backup/footage.json"]).hexdigest()
    names["behind6-backup/manifest.json"] = json.dumps(manifest).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for name, data in names.items():
            target.writestr(name, data)
    return out.getvalue()


def test_backup_round_trip_old_backup_and_bad_record(tmp_path):
    source = make_client(tmp_path / "source")
    patch(source, sample_id(source), name="League final", consentNote="Ana agreed", publicDemo="allowed",
          keepUntil="2027-01-01", teamReview="not_allowed")
    content = backup(source)
    dest = make_client(tmp_path / "dest")
    assert restore(dest, content).status_code == 200
    video_id = sample_id(dest)
    item = next(entry for entry in films(dest) if entry["videoId"] == video_id)
    assert (item["name"], item["consentNote"], item["publicDemo"], item["keepUntil"], item["teamReview"]) == (
        "League final", "Ana agreed", "allowed", "2027-01-01", "not_allowed",
    )

    def drop(names, manifest):
        del names["behind6-backup/footage.json"]
        del manifest["checksums"]["footage.json"]

    old = make_client(tmp_path / "old")
    assert restore(old, rewrite(content, drop)).status_code == 200
    assert films(old)

    def spoil(names, manifest):
        names["behind6-backup/footage.json"] = json.dumps({"films": [{"video_id": "x"}]}).encode()

    bad = make_client(tmp_path / "bad")
    before = bad.get("/api/project").json()
    assert restore(bad, rewrite(content, spoil)).status_code == 400
    assert bad.get("/api/project").json() == before


def test_restore_does_not_lift_a_later_refusal(client):
    video_id = sample_id(client)
    films(client)
    content = backup(client)
    patch(client, video_id, teamReview="not_allowed")
    assert restore(client, content).status_code == 200
    assert all(item["teamReview"] == "not_allowed" for item in films(client) if item["sets"])
