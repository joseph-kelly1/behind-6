"""SQLite persistence for the project, media records and reels."""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from fixtures.sample import sample_project
from server.ids import new_id
from server.sample_id import is_old_synthetic_sample
from server import vision_bridge
from server.validate import validate_project

VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
CHUNK = 1024 * 1024


class Store:
    def __init__(self, data_dir: Path, sample_dir: Path | None = None, seed_sample: bool = True):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.media_dir = self.data_dir / "media"
        self.reel_dir = self.data_dir / "reels"
        self.upload_dir = self.data_dir / "uploads"
        self.sample_dir = Path(sample_dir) if sample_dir is not None else self.data_dir / "sample"
        self.media_dir.mkdir(exist_ok=True)
        self.reel_dir.mkdir(exist_ok=True)
        self.upload_dir.mkdir(exist_ok=True)
        self.sample_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "app.sqlite"
        self.seed_sample = seed_sample
        self._lock = threading.Lock()
        self._init_db()
        if self.seed_sample:
            self.ensure_sample()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self.connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS project (id INTEGER PRIMARY KEY CHECK (id = 1), body TEXT NOT NULL)"
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS media (
                    video_id TEXT PRIMARY KEY,
                    source_name TEXT NOT NULL,
                    playback_name TEXT NOT NULL,
                    duration REAL NOT NULL,
                    fps REAL NOT NULL,
                    times TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS reels (
                    reel_id TEXT PRIMARY KEY,
                    video_name TEXT NOT NULL,
                    manifest_name TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS history (
                    revision INTEGER PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    body TEXT NOT NULL
                )"""
            )
        self._backfill_history()

    def get_project(self) -> dict:
        with self.connect() as conn:
            row = conn.execute("SELECT body FROM project WHERE id = 1").fetchone()
        if row is None:
            self.ensure_sample()
            return self.get_project()
        return json.loads(row["body"])

    def put_project(self, incoming: dict, also=None) -> dict:
        """Save a new revision. `also(conn, saved)` writes in the same transaction."""
        validate_project(incoming)
        revision = incoming["revision"]
        self.ensure_sample()
        with self._lock:
            conn = self.connect()
            try:
                conn.isolation_level = None
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute("SELECT body FROM project WHERE id = 1").fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    raise RuntimeError("Project is missing")
                current = json.loads(row["body"])
                if revision != current["revision"]:
                    conn.execute("ROLLBACK")
                    raise ConflictError(current["revision"])
                saved = dict(incoming)
                saved["revision"] = current["revision"] + 1
                saved["version"] = 1
                conn.execute(
                    "UPDATE project SET body = ? WHERE id = 1",
                    (json.dumps(saved),),
                )
                self._insert_history(conn, saved)
                if also is not None:
                    also(conn, saved)
                conn.execute("COMMIT")
                return saved
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()

    def list_history(self) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT revision, created_at, summary FROM history ORDER BY revision DESC"
            ).fetchall()
        return [
            {
                "revision": row["revision"],
                "createdAt": row["created_at"],
                "summary": row["summary"],
            }
            for row in rows
        ]

    def get_history(self, revision: int) -> dict | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT body FROM history WHERE revision = ?",
                (revision,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row["body"])

    def _backfill_history(self) -> None:
        with self.connect() as conn:
            row = conn.execute("SELECT body FROM project WHERE id = 1").fetchone()
            if row is None:
                return
            project = json.loads(row["body"])
            revision = project.get("revision")
            if not isinstance(revision, int):
                return
            existing = conn.execute(
                "SELECT revision FROM history WHERE revision = ?",
                (revision,),
            ).fetchone()
            if existing is None:
                self._insert_history(conn, project)

    def _insert_history(self, conn: sqlite3.Connection, project: dict) -> None:
        created = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        name = project.get("name") if isinstance(project.get("name"), str) else "project"
        summary = f"Saved {name}"
        conn.execute(
            """INSERT OR REPLACE INTO history (revision, created_at, summary, body)
               VALUES (?, ?, ?, ?)""",
            (project["revision"], created, summary, json.dumps(project)),
        )

    def ensure_sample(self) -> None:
        with self._lock:
            with self.connect() as conn:
                row = conn.execute("SELECT body FROM project WHERE id = 1").fetchone()
            if row is not None:
                self._refresh_old_sample_media(json.loads(row["body"]))
                self._backfill_history()
                return
            video_id = self._create_sample_video()
            project = sample_project({"set-1": video_id, "set-2": video_id})
            media = self.get_media(video_id)
            for set_obj in project["sets"]:
                if media:
                    set_obj["duration"] = media["duration"]
                    set_obj["fps"] = media["fps"]
            with self.connect() as conn:
                conn.execute(
                    "INSERT INTO project (id, body) VALUES (1, ?)",
                    (json.dumps(project),),
                )
                self._insert_history(conn, project)

    def _refresh_old_sample_media(self, project: dict) -> None:
        """Replace unmodified old synthetic sample files. Keep IDs and project edits."""
        video_ids = []
        for set_obj in project.get("sets") or []:
            video_id = set_obj.get("videoId")
            if isinstance(video_id, str) and video_id not in video_ids:
                video_ids.append(video_id)
        stale_ids = []
        for video_id in video_ids:
            source = self.source_path(video_id)
            if source is not None and is_old_synthetic_sample(source):
                stale_ids.append(video_id)
        cache_source = self.sample_dir / "source.mp4"
        cache_stale = is_old_synthetic_sample(cache_source)
        if not stale_ids and not cache_stale:
            return
        cached = vision_bridge.cached_sample(self.sample_dir)
        for video_id in stale_ids:
            source = self.source_path(video_id)
            playback = self.playback_path(video_id)
            media = self.get_media(video_id)
            if source is None or playback is None or media is None:
                continue
            source.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cached["source"], source)
            shutil.copy2(cached["playback"], playback)
            self._save_media(video_id, source.name, playback.name, cached["info"])

    def _create_sample_video(self) -> str:
        video_id = new_id("vid")
        folder = self.media_dir / video_id
        folder.mkdir(parents=True, exist_ok=True)
        source = folder / "source.mp4"
        playback = folder / "playback.mp4"
        info = vision_bridge.copy_cached_sample(source, playback, self.sample_dir)
        self._save_media(video_id, source.name, playback.name, info)
        return video_id

    def prepare_import_paths(self, filename: str) -> tuple[str, Path, Path]:
        video_id = new_id("vid")
        folder = self.media_dir / video_id
        folder.mkdir(parents=True, exist_ok=True)
        suffix = Path(filename or "upload.mp4").suffix.lower() or ".mp4"
        if suffix not in VIDEO_SUFFIXES:
            suffix = ".mp4"
        source = folder / f"source{suffix}"
        playback = folder / "playback.mp4"
        return video_id, source, playback

    def finish_import(self, video_id: str, source: Path, playback: Path) -> dict:
        if not source.is_file() or source.stat().st_size == 0:
            raise ValueError("Video file is empty")
        info = vision_bridge.prepare(source, playback)
        self._save_media(video_id, source.name, playback.name, info)
        return {
            "videoId": video_id,
            "duration": info["duration"],
            "fps": info["fps"],
            "times": info["times"],
        }

    def _save_media(self, video_id: str, source_name: str, playback_name: str, info: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO media
                   (video_id, source_name, playback_name, duration, fps, times)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    video_id,
                    source_name,
                    playback_name,
                    float(info["duration"]),
                    float(info["fps"]),
                    json.dumps(list(info["times"])),
                ),
            )

    def get_media(self, video_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM media WHERE video_id = ?", (video_id,)).fetchone()
        if row is None:
            return None
        return {
            "videoId": row["video_id"],
            "source_name": row["source_name"],
            "playback_name": row["playback_name"],
            "duration": row["duration"],
            "fps": row["fps"],
            "times": json.loads(row["times"]),
        }

    def source_path(self, video_id: str) -> Path | None:
        media = self.get_media(video_id)
        if not media:
            return None
        path = (self.media_dir / video_id / media["source_name"]).resolve()
        if self.media_dir.resolve() not in path.parents:
            return None
        return path

    def playback_path(self, video_id: str) -> Path | None:
        media = self.get_media(video_id)
        if not media:
            return None
        path = (self.media_dir / video_id / media["playback_name"]).resolve()
        if self.media_dir.resolve() not in path.parents:
            return None
        return path

    def proposal_path(self, filename: str) -> Path:
        suffix = Path(filename or "proposal.json").suffix.lower()
        if suffix not in {".json", ".csv"}:
            raise ValueError("Proposal must be manifest.json or ball.csv")
        return self.upload_dir / f"{new_id('prop')}{suffix}"

    def save_reel(self, video_id: str, intervals: list[dict], before: float, after: float) -> dict:
        source = self.source_path(video_id)
        if source is None or not source.is_file():
            from server.footage import missing_message

            raise FileNotFoundError(missing_message(self, video_id))
        reel_id = new_id("reel")
        folder = self.reel_dir / reel_id
        folder.mkdir(parents=True, exist_ok=True)
        output = folder / "reel.mp4"
        manifest = vision_bridge.render(source, output, intervals, before, after)
        manifest["videoId"] = video_id
        manifest_path = folder / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2))
        with self.connect() as conn:
            # The film may have been deleted while this reel rendered.
            added = conn.execute(
                """INSERT INTO reels (reel_id, video_name, manifest_name)
                   SELECT ?, ?, ? WHERE EXISTS (SELECT 1 FROM media WHERE video_id = ?)""",
                (reel_id, output.name, manifest_path.name, video_id),
            ).rowcount
        if not added:
            shutil.rmtree(folder, ignore_errors=True)
            raise FileNotFoundError("The film was deleted while the reel rendered")
        return {
            "reelId": reel_id,
            "url": f"/api/reel/{reel_id}",
            "manifestUrl": f"/api/reel/{reel_id}/manifest",
        }

    def reel_file(self, reel_id: str, manifest: bool = False) -> Path | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM reels WHERE reel_id = ?", (reel_id,)).fetchone()
        if row is None:
            return None
        name = row["manifest_name"] if manifest else row["video_name"]
        path = (self.reel_dir / reel_id / name).resolve()
        if self.reel_dir.resolve() not in path.parents:
            return None
        return path


class ConflictError(Exception):
    def __init__(self, revision: int):
        super().__init__("stale revision")
        self.revision = revision
