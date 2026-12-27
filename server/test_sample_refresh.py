import hashlib
import json
import shutil
import sqlite3
import tempfile
from fractions import Fraction
from types import SimpleNamespace
from pathlib import Path

import av
import numpy as np
from fastapi.testclient import TestClient

from fixtures.sample import sample_project
from server.main import create_app
from server import sample_id
from server.sample_id import is_current_synthetic_sample, is_old_synthetic_sample
from server.store import Store
from server.vision_bridge import cached_sample, probe_timing

def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


_OLD_SAMPLE_DIR = tempfile.TemporaryDirectory(prefix="behind6-legacy-test-")
_OLD_SAMPLE = Path(_OLD_SAMPLE_DIR.name) / "old.mp4"


def _write_old_sample(dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if _OLD_SAMPLE.is_file():
        shutil.copy2(_OLD_SAMPLE, dest)
        return
    image = np.full((540, 960, 3), 96, dtype=np.uint8)
    image[58:88, 40:200] = 255
    image[26:38, 50:200] = 0
    with av.open(str(_OLD_SAMPLE), "w") as container:
        stream = container.add_stream("libx264", rate=30)
        stream.cctx.options = {"preset": "ultrafast", "crf": "35", "tune": "stillimage"}
        stream.cctx.width = 960
        stream.cctx.height = 540
        stream.cctx.pix_fmt = "yuv420p"
        frame = av.VideoFrame.from_ndarray(image, format="bgr24")
        frame.time_base = Fraction(1, 30)
        for pts in range(1800):
            frame.pts = pts
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    shutil.copy2(_OLD_SAMPLE, dest)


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


def test_sample_detection_decodes_one_frame_only_for_bounded_metadata(tmp_path, monkeypatch):
    known = tmp_path / "known.mp4"
    unrelated = tmp_path / "unrelated.mp4"
    unknown = tmp_path / "unknown.mp4"
    long = tmp_path / "long.mp4"
    for path in (known, unrelated, unknown, long):
        path.touch()
    decode_calls = []
    frame_array = np.zeros((540, 960, 3), dtype=np.uint8)
    frame_array[58:88, 40:200] = 255

    class Container:
        def __init__(self, width, height, frames):
            self.streams = SimpleNamespace(video=[SimpleNamespace(
                codec_context=SimpleNamespace(width=width, height=height), frames=frames
            )])

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def decode(self, video):
            decode_calls.append(video)
            return iter([SimpleNamespace(to_ndarray=lambda format: frame_array)])

    metadata = {
        str(known): (960, 540, 1800),
        str(unrelated): (1920, 1080, 1800),
        str(unknown): (960, 540, 0),
        str(long): (960, 540, 2500),
    }
    monkeypatch.setattr(sample_id.av, "open", lambda path: Container(*metadata[path]))

    assert is_old_synthetic_sample(known)
    assert len(decode_calls) == 1
    assert not is_old_synthetic_sample(unrelated)
    assert not is_old_synthetic_sample(unknown)
    assert not is_old_synthetic_sample(long)
    assert len(decode_calls) == 1


def test_sample_detection_rechecks_replaced_file_at_same_path(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    source.touch()
    decode_calls = []
    old_frame = np.zeros((540, 960, 3), dtype=np.uint8)
    old_frame[58:88, 40:200] = 255
    new_frame = np.zeros((540, 960, 3), dtype=np.uint8)
    current = [old_frame]

    class Container:
        streams = SimpleNamespace(video=[SimpleNamespace(
            codec_context=SimpleNamespace(width=960, height=540), frames=1800
        )])

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def decode(self, video):
            decode_calls.append(video)
            return iter([SimpleNamespace(to_ndarray=lambda format: current[0])])

    monkeypatch.setattr(sample_id.av, "open", lambda _path: Container())
    assert is_old_synthetic_sample(source)
    current[0] = new_frame
    assert not is_old_synthetic_sample(source)
    assert len(decode_calls) == 2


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
