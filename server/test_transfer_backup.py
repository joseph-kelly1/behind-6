import io
import json
import zipfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from scoring.match_stats import match_stats
from server.store import Store
from server.transfer import register_transfer_routes
from server.transfer_archive import ROOT_PREFIX, read_backup_zip, write_backup_zip
from server.vision_bridge import process_sample_dir, probe_timing


def make_store(tmp_path: Path) -> Store:
    return Store(tmp_path / "data", sample_dir=process_sample_dir())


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


def test_backup_without_media_has_project_reports_and_checksums(tmp_path):
    store = make_store(tmp_path)
    client = make_client(store)
    response = client.get("/api/backup")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/zip")
    archive_path = tmp_path / "backup.zip"
    archive_path.write_bytes(response.content)
    parsed = read_backup_zip(archive_path)
    project = store.get_project()
    assert parsed["project"]["name"] == project["name"]
    assert parsed["project"]["sets"][0]["rallies"][0]["contacts"][0]["time"] == 2.2
    assert parsed["manifest"]["includeMedia"] is False
    assert parsed["manifest"]["version"] == 1
    assert "accounts" in parsed["manifest"]["excluded"]
    names = set(parsed["members"])
    assert "project.json" in names
    assert "reports/export.csv" in names
    assert not any(name.startswith("media/") for name in names)
    video_id = project["sets"][0]["videoId"]
    film = next(item for item in parsed["media"]["videos"] if item["videoId"] == video_id)
    assert film["sourcePresent"] is True
    assert film["sourceSha256"]
    dumped = json.dumps(parsed["project"]) + json.dumps(parsed["history"]) + json.dumps(parsed["manifest"])
    for secret in ("password", "behind6_session", "passwordHash"):
        assert secret not in dumped


def test_backup_with_media_includes_playable_original(tmp_path):
    store = make_store(tmp_path)
    zip_path = tmp_path / "with-media.zip"
    write_backup_zip(zip_path, store, include_media=True)
    parsed = read_backup_zip(zip_path)
    video_id = store.get_project()["sets"][0]["videoId"]
    source_name = store.get_media(video_id)["source_name"]
    member = f"media/{video_id}/{source_name}"
    assert member in parsed["members"]
    extracted = tmp_path / "source.mp4"
    with zipfile.ZipFile(zip_path) as archive:
        extracted.write_bytes(archive.read(ROOT_PREFIX + member))
    info = probe_timing(extracted)
    assert info["duration"] >= 59
    assert len(info["times"]) >= 60
    report = json.loads(zipfile.ZipFile(zip_path).read(ROOT_PREFIX + "reports/match.json"))
    assert report["stats"] == match_stats(store.get_project())


def test_backup_requires_admin(tmp_path):
    store = make_store(tmp_path)
    denied = make_client(store, allowed={"export"})
    response = denied.get("/api/backup", params={"includeMedia": "true"})
    assert response.status_code == 403


def test_corrupt_checksum_is_rejected(tmp_path):
    store = make_store(tmp_path)
    zip_path = tmp_path / "good.zip"
    write_backup_zip(zip_path, store, include_media=False)
    bad_path = tmp_path / "bad.zip"
    with zipfile.ZipFile(zip_path) as source, zipfile.ZipFile(bad_path, "w") as target:
        for info in source.infolist():
            data = source.read(info)
            if info.filename.endswith("project.json"):
                data = data.replace(b"Harbor", b"HarbXr", 1)
            target.writestr(info, data)
    try:
        read_backup_zip(bad_path)
        raised = False
    except Exception:
        raised = True
    assert raised
