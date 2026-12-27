import hashlib
import json
import shutil
import sqlite3
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from fixtures.sample import sample_project
from server.main import create_app
from server.sample_id import is_current_synthetic_sample, is_old_synthetic_sample
from server.store import Store
from server.vision_bridge import cached_sample, probe_timing

ROOT = Path(__file__).resolve().parent.parent
OLD_SAMPLE = Path("/tmp/behind6-data-hold-1554842/sample/source.mp4")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_old_sample(dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if OLD_SAMPLE.is_file() and is_old_synthetic_sample(OLD_SAMPLE):
        shutil.copy2(OLD_SAMPLE, dest)
        return
    old_mod = dest.parent / "old_media.py"
    old_mod.write_bytes(subprocess.check_output(["git", "show", "a036479^:vision/media.py"], cwd=ROOT))
    import importlib.util

    spec = importlib.util.spec_from_file_location("old_media", old_mod)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.make_sample(dest)


def _write_user_clip(dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(b"user-footage-not-synthetic")


def test_fingerprint_separates_old_and_current_sample(tmp_path):
    old = tmp_path / "old.mp4"
    _write_old_sample(old)
    current = Path(cached_sample()["source"])
    assert is_old_synthetic_sample(old)
    assert not is_current_synthetic_sample(old)
    assert is_current_synthetic_sample(current)
    assert not is_old_synthetic_sample(current)


def test_existing_install_refreshes_old_sample_and_keeps_edits(tmp_path):
    data = tmp_path / "data"
    sample_dir = data / "sample"
    media_dir = data / "media"
    video_id = "vid_oldsynthetic01"
    user_id = "vid_userfootage0001"
    old_source = media_dir / video_id / "source.mp4"
    _write_old_sample(old_source)
    shutil.copy2(old_source, old_source.with_name("playback.mp4"))
    sample_dir.mkdir(parents=True)
    shutil.copy2(old_source, sample_dir / "source.mp4")
    shutil.copy2(old_source, sample_dir / "playback.mp4")
    info = probe_timing(old_source)
    (sample_dir / "info.json").write_text(json.dumps(info))
    user_source = media_dir / user_id / "source.mp4"
    _write_user_clip(user_source)
    shutil.copy2(user_source, user_source.with_name("playback.mp4"))
    user_hash = _sha256(user_source)

    project = sample_project({"set-1": video_id, "set-2": video_id})
    project["revision"] = 4
    project["name"] = "Edited sample install"
    project["sets"][0]["rallies"][0]["contacts"][3]["outcome"] = "play"
    db = data / "app.sqlite"
    data.mkdir(parents=True, exist_ok=True)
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
        times = json.dumps(info["times"])
        conn.execute(
            "INSERT INTO media VALUES (?, ?, ?, ?, ?, ?)",
            (video_id, "source.mp4", "playback.mp4", info["duration"], info["fps"], times),
        )
        conn.execute(
            "INSERT INTO media VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, "source.mp4", "playback.mp4", 1.0, 10.0, json.dumps([0.0])),
        )

    store = Store(data)
    client = TestClient(create_app(store))
    loaded = client.get("/api/project").json()
    assert loaded["revision"] == 4
    assert loaded["name"] == "Edited sample install"
    assert loaded["sets"][0]["videoId"] == video_id
    assert loaded["sets"][1]["videoId"] == video_id
    assert loaded["sets"][0]["rallies"][0]["contacts"][3]["outcome"] == "play"
    assert not is_old_synthetic_sample(store.source_path(video_id))
    assert is_current_synthetic_sample(store.source_path(video_id))
    assert _sha256(user_source) == user_hash
    detected = client.post("/api/suggestions", data={"videoId": video_id})
    assert detected.status_code == 200
    intervals = detected.json()["intervals"]
    assert len(intervals) == 10
    for earlier, later in zip(intervals, intervals[1:]):
        assert later["start"] > earlier["end"]
