import io
import json
import zipfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from scoring.match_stats import match_stats
from server.store import Store
from server.transfer import register_transfer_routes
from server.transfer_archive import ROOT_PREFIX, sha256_bytes, write_backup_zip
from server.vision_bridge import probe_timing, process_sample_dir


def make_store(path: Path) -> Store:
    return Store(path, sample_dir=process_sample_dir())


def make_client(store: Store, allowed: set[str] | None = None) -> TestClient:
    app = FastAPI()
    rights = {"export", "admin"} if allowed is None else allowed

    def resolve_store(request: Request):
        return store

    def require_access(request: Request, action: str):
        if action not in rights:
            raise HTTPException(status_code=403, detail="Forbidden")

    register_transfer_routes(app, resolve_store, require_access)
    return TestClient(app)


def _reviewed_fields(project: dict) -> list[tuple]:
    rows = []
    for set_obj in project["sets"]:
        for rally in set_obj["rallies"]:
            rows.append((rally["id"], rally["start"], rally["end"], rally["winner"]))
            for contact in rally["contacts"]:
                rows.append(
                    (
                        contact["id"],
                        contact["time"],
                        contact["skill"],
                        contact["outcome"],
                        contact["grade"],
                        contact["playerId"],
                        json.dumps(contact.get("origin"), sort_keys=True),
                        json.dumps(contact.get("end"), sort_keys=True),
                        contact.get("nextId"),
                    )
                )
    return rows


def test_roundtrip_restore_to_fresh_data_keeps_review_and_film(tmp_path):
    source = make_store(tmp_path / "club-a")
    source_client = make_client(source)
    project = source.get_project()
    project["sets"][0]["rallies"][0]["contacts"][1]["grade"] = "3"
    saved = source.put_project(project)
    backup = source_client.get("/api/backup", params={"includeMedia": "true"})
    assert backup.status_code == 200

    dest = make_store(tmp_path / "club-b")
    dest_client = make_client(dest)
    before = dest.get_project()
    restored = dest_client.post(
        "/api/restore",
        data={"revision": str(before["revision"])},
        files={"file": ("behind6-backup.zip", backup.content, "application/zip")},
    )
    assert restored.status_code == 200
    body = restored.json()
    assert body["revision"] == before["revision"] + 1
    assert body["name"] == saved["name"]
    assert _reviewed_fields(body) == _reviewed_fields(saved)
    assert body["sets"][0]["rallies"][0]["contacts"][1]["grade"] == "3"
    assert match_stats(body)["teams"] == match_stats(saved)["teams"]
    video_id = body["sets"][0]["videoId"]
    playback = dest.playback_path(video_id)
    source_path = dest.source_path(video_id)
    assert playback is not None and playback.is_file()
    assert source_path is not None and source_path.is_file()
    info = probe_timing(playback)
    assert info["duration"] >= 59
    history = dest.list_history()
    assert history
    assert dest.get_history(saved["revision"])["sets"][0]["rallies"][0]["contacts"][1]["grade"] == "3"


def test_restore_without_media_keeps_links_and_allows_relink(tmp_path):
    source = make_store(tmp_path / "source")
    zip_path = tmp_path / "nomedia.zip"
    write_backup_zip(zip_path, source, include_media=False)
    dest = make_store(tmp_path / "fresh")
    client = make_client(dest)
    current = dest.get_project()
    sample_video = current["sets"][0]["videoId"]
    with zip_path.open("rb") as handle:
        restored = client.post(
            "/api/restore",
            data={"revision": str(current["revision"])},
            files={"file": ("backup.zip", handle, "application/zip")},
        )
    assert restored.status_code == 200
    body = restored.json()
    video_id = body["sets"][0]["videoId"]
    source_video = source.get_project()["sets"][0]["videoId"]
    assert video_id == source_video
    dest_source = dest.source_path(video_id)
    if dest_source is not None and dest_source.is_file():
        assert video_id != sample_video
    else:
        playback = dest.playback_path(video_id)
        assert playback is None or not playback.is_file()
    body["sets"][0]["videoId"] = sample_video
    relinked = dest.put_project(body)
    assert dest.playback_path(relinked["sets"][0]["videoId"]).is_file()


def test_stale_restore_and_corrupt_archive_leave_project(tmp_path):
    store = make_store(tmp_path / "data")
    client = make_client(store)
    original = store.get_project()
    zip_path = tmp_path / "good.zip"
    write_backup_zip(zip_path, store, include_media=False)
    stale = client.post(
        "/api/restore",
        data={"revision": "0"},
        files={"file": ("backup.zip", zip_path.read_bytes(), "application/zip")},
    )
    assert stale.status_code == 409
    assert stale.json()["revision"] == original["revision"]
    assert store.get_project()["revision"] == original["revision"]

    bad_path = tmp_path / "bad.zip"
    with zipfile.ZipFile(zip_path) as source, zipfile.ZipFile(bad_path, "w") as target:
        for info in source.infolist():
            data = source.read(info)
            if info.filename.endswith("project.json"):
                data = b"{not json"
            target.writestr(info, data)
    broken = client.post(
        "/api/restore",
        data={"revision": str(original["revision"])},
        files={"file": ("backup.zip", bad_path.read_bytes(), "application/zip")},
    )
    assert broken.status_code == 400
    again = store.get_project()
    assert again["revision"] == original["revision"]
    assert again["name"] == original["name"]
    assert again["sets"][0]["rallies"][0]["id"] == "r1"


def test_unsafe_zip_paths_are_rejected(tmp_path):
    store = make_store(tmp_path / "data")
    client = make_client(store)
    original = store.get_project()
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as archive:
        archive.writestr("../escape.txt", "nope")
        archive.writestr(ROOT_PREFIX + "manifest.json", "{}")
    response = client.post(
        "/api/restore",
        data={"revision": str(original["revision"])},
        files={"file": ("evil.zip", evil.read_bytes(), "application/zip")},
    )
    assert response.status_code == 400
    assert store.get_project()["name"] == original["name"]
    assert not (tmp_path / "escape.txt").exists()


def test_restore_requires_admin_and_does_not_copy_foreign_film(tmp_path):
    club_a = make_store(tmp_path / "a")
    club_b = make_store(tmp_path / "b")
    zip_path = tmp_path / "a.zip"
    write_backup_zip(zip_path, club_a, include_media=False)
    denied = make_client(club_b, allowed={"export"})
    blocked = denied.post(
        "/api/restore",
        data={"revision": str(club_b.get_project()["revision"])},
        files={"file": ("a.zip", zip_path.read_bytes(), "application/zip")},
    )
    assert blocked.status_code == 403

    a_video = club_a.get_project()["sets"][0]["videoId"]
    b_video = club_b.get_project()["sets"][0]["videoId"]
    b_source = club_b.source_path(b_video)
    stolen = club_b.media_dir / a_video
    stolen.mkdir(parents=True, exist_ok=True)
    copied = stolen / "source.mp4"
    copied.write_bytes(b_source.read_bytes() + b"club-b-only")
    playback = stolen / "playback.mp4"
    playback.write_bytes(club_b.playback_path(b_video).read_bytes() + b"club-b-only")
    media = club_b.get_media(b_video)
    club_b._save_media(a_video, "source.mp4", "playback.mp4", media)

    client = make_client(club_b)
    current = club_b.get_project()
    restored = client.post(
        "/api/restore",
        data={"revision": str(current["revision"])},
        files={"file": ("a.zip", zip_path.read_bytes(), "application/zip")},
    )
    assert restored.status_code == 200
    restored_id = restored.json()["sets"][0]["videoId"]
    restored_source = club_b.source_path(restored_id)
    if restored_source is not None and restored_source.is_file():
        a_source = club_a.source_path(a_video)
        assert restored_source.read_bytes() == a_source.read_bytes()
    else:
        assert restored_id != b_video


def _stamp_history(store: Store, revision: int, created_at: str) -> None:
    with store.connect() as conn:
        conn.execute(
            "UPDATE history SET created_at = ? WHERE revision = ?",
            (created_at, revision),
        )


def _history_map(store: Store) -> dict[int, dict]:
    return {row["revision"]: row for row in store.list_history()}


def test_restore_keeps_imported_history_times_and_destination_history(tmp_path):
    source = make_store(tmp_path / "source")
    _stamp_history(source, 1, "2026-01-01T00:00:00Z")
    project = source.get_project()
    project["name"] = "Source edit one"
    source.put_project(project)
    _stamp_history(source, 2, "2026-01-02T00:00:00Z")
    source_history = source.list_history()
    zip_path = tmp_path / "history.zip"
    write_backup_zip(zip_path, source, include_media=False)

    dest = make_store(tmp_path / "dest")
    _stamp_history(dest, 1, "2026-02-01T00:00:00Z")
    dest_project = dest.get_project()
    dest_project["name"] = "Dest edit one"
    dest.put_project(dest_project)
    _stamp_history(dest, 2, "2026-02-02T00:00:00Z")
    dest_before = dest.list_history()
    dest_names = {
        row["revision"]: dest.get_history(row["revision"])["name"] for row in dest_before
    }

    client = make_client(dest)
    current = dest.get_project()
    restored = client.post(
        "/api/restore",
        data={"revision": str(current["revision"])},
        files={"file": ("history.zip", zip_path.read_bytes(), "application/zip")},
    )
    assert restored.status_code == 200, restored.text
    body = restored.json()
    assert body["revision"] == current["revision"] + 1
    assert body["name"] == "Source edit one"

    after = dest.list_history()
    revisions = [row["revision"] for row in after]
    assert revisions == sorted(revisions, reverse=True)
    assert after[0]["revision"] == body["revision"]
    restore_row = next(row for row in after if row["revision"] == body["revision"])
    assert restore_row["createdAt"] not in {
        "2026-01-01T00:00:00Z",
        "2026-01-02T00:00:00Z",
        "2026-02-01T00:00:00Z",
        "2026-02-02T00:00:00Z",
    }
    assert dest.get_history(body["revision"])["name"] == "Source edit one"

    after_map = _history_map(dest)
    for row in dest_before:
        kept = after_map[row["revision"]]
        assert kept["createdAt"] == row["createdAt"]
        assert kept["summary"] == row["summary"]
        assert dest.get_history(row["revision"])["name"] == dest_names[row["revision"]]

    imported_times = {row["createdAt"] for row in after}
    for row in source_history:
        assert row["createdAt"] in imported_times
    imported_summaries = {row["summary"] for row in after}
    for row in source_history:
        assert row["summary"] in imported_summaries


def test_restore_accepts_older_zip_without_history_timestamps(tmp_path):
    source = make_store(tmp_path / "source")
    zip_path = tmp_path / "current.zip"
    write_backup_zip(zip_path, source, include_media=False)
    older = tmp_path / "older.zip"
    with zipfile.ZipFile(zip_path) as incoming, zipfile.ZipFile(older, "w") as outgoing:
        history = json.loads(incoming.read(ROOT_PREFIX + "history.json"))
        for row in history["revisions"]:
            row.pop("createdAt", None)
            row.pop("summary", None)
        history_bytes = json.dumps(history, indent=2, ensure_ascii=True).encode("utf-8")
        manifest = json.loads(incoming.read(ROOT_PREFIX + "manifest.json"))
        for info in incoming.infolist():
            data = incoming.read(info)
            name = info.filename
            if name.endswith("history.json"):
                data = history_bytes
            if name.endswith("manifest.json"):
                continue
            outgoing.writestr(info, data)
            relative = name[len(ROOT_PREFIX) :] if name.startswith(ROOT_PREFIX) else name
            manifest["checksums"][relative] = sha256_bytes(data)
        outgoing.writestr(ROOT_PREFIX + "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=True))

    dest = make_store(tmp_path / "dest")
    client = make_client(dest)
    current = dest.get_project()
    restored = client.post(
        "/api/restore",
        data={"revision": str(current["revision"])},
        files={"file": ("older.zip", older.read_bytes(), "application/zip")},
    )
    assert restored.status_code == 200, restored.text
    body = restored.json()
    history = dest.list_history()
    revisions = [row["revision"] for row in history]
    assert revisions == sorted(revisions, reverse=True)
    restore_row = next(row for row in history if row["revision"] == body["revision"])
    assert restore_row["createdAt"]
    assert dest.get_history(body["revision"])["name"] == body["name"]
    assert dest.get_history(1) is not None
