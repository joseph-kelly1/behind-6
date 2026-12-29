"""Background jobs for reels, rally suggestions and player positions, and the export library.

See server/jobs.md for the contract.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import logging
import shutil
import sqlite3
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from server import vision_bridge
from server.ids import is_safe_id, new_id
from server.imports import require_space
from server.policy import allow_suggestions, can_export, can_review

log = logging.getLogger(__name__)

LEASE_SECONDS = 30.0
MAX_ATTEMPTS = 3
PAUSE_WAIT = 30.0
POLL_SECONDS = 1.0
LIST_LIMIT = 50
MAX_SOURCES = 500
# Queued or running jobs one club member can have. Local mode has no members and no limit.
MAX_WAITING = 5
MAX_PADDING = 10.0
MIN_CONTACT_CLIP = 0.5
DEFAULT_PADDING = {"rally": (2.0, 1.0), "contact": (1.0, 1.0)}
# Changing the local detector must change this, so old results are not reused.
DETECTOR = {"model": "fast.onnx", "threshold": 0.5, "gap": 1.5, "minimum": 1.0}
LEGACY_NOTE = (
    "Made before the library recorded its source rallies, so it cannot be checked. "
    "You can download or delete it."
)
UNKNOWN_SOURCE_NOTE = "This reel does not name rallies in the saved project, so it cannot be checked."

# One job runs at a time in this process, whichever app or club asked for it.
_RUN_LOCK = threading.Lock()


class Stopped(Exception):
    """The job must stop now. reason is cancelled, shutdown or lost."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@contextmanager
def database(store, write: bool = False):
    """Open the store's database. A moved or deleted database is never recreated."""
    conn = sqlite3.connect(f"{store.db_path.resolve().as_uri()}?mode=rw", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.isolation_level = None
    try:
        _ensure_tables(conn)
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        if write:
            conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def _ensure_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS jobs (
            job_id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            input_key TEXT NOT NULL,
            params TEXT NOT NULL,
            status TEXT NOT NULL,
            progress REAL NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            result TEXT,
            cancel_requested INTEGER NOT NULL DEFAULT 0,
            lease_owner TEXT,
            lease_expires REAL,
            work_reel_id TEXT,
            created_by TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS jobs_key ON jobs (input_key)")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS reel_library (
            reel_id TEXT PRIMARY KEY,
            body TEXT NOT NULL
        )"""
    )


# Source rallies and their digest


def _set_of(project: dict, set_id: str) -> dict | None:
    return next((item for item in project.get("sets") or [] if item.get("id") == set_id), None)


def _rounded(value) -> float:
    return round(float(value), 3)


def _resolve_source(project: dict, source: dict, video_id: str) -> tuple[dict, dict | None] | None:
    """Return the rally and contact a source id names now, or None if it is gone."""
    set_obj = _set_of(project, source["setId"])
    if set_obj is None or set_obj.get("videoId") != video_id:
        return None
    rally = next((item for item in set_obj.get("rallies") or [] if item.get("id") == source["rallyId"]), None)
    if rally is None:
        return None
    if "contactId" not in source:
        return rally, None
    contact = next((item for item in rally.get("contacts") or [] if item.get("id") == source["contactId"]), None)
    return None if contact is None else (rally, contact)


def _depends_on(rally: dict, contact: dict | None, bounds: tuple[float, float] | None = None) -> dict:
    """The fields of a source that a reel depends on."""
    fields = ("id", "team", "playerId", "skill", "outcome")
    row = {"winner": rally.get("winner"), "confirmed": rally.get("confirmed")}
    if contact is None:
        start, end = bounds or (rally["start"], rally["end"])
        row["start"], row["end"] = _rounded(start), _rounded(end)
        row["contacts"] = [{key: item.get(key) for key in fields} for item in rally.get("contacts") or []]
    else:
        row["contact"] = {key: contact.get(key) for key in fields}
        row["contact"]["time"] = _rounded(contact["time"])
    return row


def _digest(rows: list) -> str:
    text = json.dumps(rows, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def _current_digest(project: dict, video_id: str, sources: list) -> str | None:
    rows = []
    for source in sources:
        found = _resolve_source(project, source, video_id)
        if found is None:
            return None
        rows.append(_depends_on(*found))
    return _digest(rows)


def record_reel(store, reel_id: str, video_id: str, intervals: list, before: float, after: float,
                member_id: str | None = None) -> None:
    """Add a reel made by the synchronous route to the library."""
    project = store.get_project()
    sources, rows = [], []
    for item in intervals:
        match = next(
            (
                (set_obj, rally)
                for set_obj in project.get("sets") or []
                if set_obj.get("videoId") == video_id
                for rally in set_obj.get("rallies") or []
                if rally.get("id") == item.get("id")
            ),
            None,
        )
        if match is None:
            sources, rows = [], []
            break
        set_obj, rally = match
        sources.append({"setId": set_obj["id"], "rallyId": rally["id"]})
        # The clip was cut at the submitted times. Unsaved or older times show as out of date.
        rows.append(_depends_on(rally, None, (item["start"], item["end"])))
    entry = {
        "name": "Player reel",
        "videoId": video_id,
        "projectRevision": project.get("revision"),
        "mode": "rally",
        "before": before,
        "after": after,
        "sources": sources,
        "digest": _digest(rows) if sources else None,
        "createdAt": _now_iso(),
        "createdBy": member_id,
    }
    with database(store, write=True) as conn:
        _save_entry(conn, reel_id, entry)


def _save_entry(conn: sqlite3.Connection, reel_id: str, entry: dict) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO reel_library (reel_id, body) VALUES (?, ?)",
        (reel_id, json.dumps(entry)),
    )


# Requests


def _padding(body: dict, key: str, fallback: float) -> float:
    value = body.get(key, fallback)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        raise HTTPException(status_code=400, detail=f"{key} must be a number of seconds")
    if not 0 <= value <= MAX_PADDING:
        raise HTTPException(status_code=400, detail=f"{key} must be from 0 to {MAX_PADDING:g} seconds")
    return float(value)


def _parse_sources(value, mode: str) -> list[dict]:
    if not isinstance(value, list) or not value:
        raise HTTPException(status_code=400, detail="Choose at least one rally or contact")
    if len(value) > MAX_SOURCES:
        raise HTTPException(status_code=400, detail=f"A reel can use at most {MAX_SOURCES} sources")
    keys = ("rallyId", "contactId") if mode == "contact" else ("rallyId",)
    sources = []
    for item in value:
        if not isinstance(item, dict) or not all(isinstance(item.get(key), str) and item[key] for key in keys):
            raise HTTPException(status_code=400, detail=f"Each source needs {' and '.join(keys)}")
        sources.append({key: item[key] for key in keys})
    return sources


def _reel_params(store, body: dict) -> tuple[dict, str]:
    """Build a reel job from the saved project, using the current source times."""
    project = store.get_project()
    rebuild_of = body.get("rebuildOf")
    skipped = 0
    if rebuild_of is not None:
        if not isinstance(rebuild_of, str) or not is_safe_id(rebuild_of):
            raise HTTPException(status_code=400, detail="Invalid reel id")
        entry = _library_entry(store, rebuild_of)
        if entry is None:
            raise HTTPException(status_code=404, detail="Unknown reel")
        if not entry["sources"]:
            raise HTTPException(status_code=409, detail="This reel has no recorded source rallies to rebuild from")
        set_ids = {source["setId"] for source in entry["sources"]}
        videos = {(_set_of(project, set_id) or {}).get("videoId") for set_id in set_ids} - {None}
        # A relinked set rebuilds from its new film.
        video_id = videos.pop() if len(videos) == 1 else entry["videoId"]
        mode, before, after = entry["mode"], entry["before"], entry["after"]
        sources = [item for item in entry["sources"] if _resolve_source(project, item, video_id)]
        skipped = len(entry["sources"]) - len(sources)
        if not sources:
            raise HTTPException(status_code=409, detail="Every source rally of this reel was removed")
        name = entry["name"]
    else:
        mode = body.get("mode", "rally")
        if not isinstance(mode, str) or mode not in DEFAULT_PADDING:
            raise HTTPException(status_code=400, detail="mode must be rally or contact")
        set_obj = _set_of(project, body.get("setId"))
        if set_obj is None:
            raise HTTPException(status_code=404, detail="Unknown set")
        video_id = set_obj.get("videoId")
        if not video_id:
            raise HTTPException(status_code=409, detail="This set has no video. Import or relink film first.")
        before = _padding(body, "before", DEFAULT_PADDING[mode][0])
        after = _padding(body, "after", DEFAULT_PADDING[mode][1])
        sources = [{"setId": set_obj["id"], **item} for item in _parse_sources(body.get("sources"), mode)]
        name = body.get("name")
        if name is not None and (not isinstance(name, str) or name.encode(errors="ignore").decode() != name):
            raise HTTPException(status_code=400, detail="name must be text")
        noun = "rally" if mode == "rally" else "contact"
        plural = "rallies" if mode == "rally" else "contacts"
        name = (name or "").strip()[:80] or f"{len(sources)} {noun if len(sources) == 1 else plural}"
    if mode == "contact" and before + after < MIN_CONTACT_CLIP:
        raise HTTPException(status_code=400, detail=f"A contact clip needs at least {MIN_CONTACT_CLIP} seconds")
    source_path = store.source_path(video_id)
    if source_path is None or not source_path.is_file():
        raise HTTPException(status_code=404, detail="The film for this reel is missing. Relink it and try again.")
    intervals, rows = [], []
    for source in sources:
        found = _resolve_source(project, source, video_id)
        if found is None:
            raise HTTPException(status_code=409, detail="A chosen rally or contact is not in the saved project")
        rally, contact = found
        start, end = (rally["start"], rally["end"]) if contact is None else (contact["time"], contact["time"])
        intervals.append({"start": _rounded(start), "end": _rounded(end)})
        rows.append(_depends_on(rally, contact))
    params = {
        "name": name,
        "videoId": video_id,
        "mode": mode,
        "before": before,
        "after": after,
        "sources": sources,
        "intervals": intervals,
        "digest": _digest(rows),
        "projectRevision": project.get("revision"),
        "skipped": skipped,
    }
    key = _digest(["reel", video_id, mode, before, after, sources, intervals, params["digest"]])
    return params, key


def _suggestion_params(store, body: dict) -> tuple[dict, str]:
    video_id = body.get("videoId")
    if not isinstance(video_id, str) or not is_safe_id(video_id):
        raise HTTPException(status_code=400, detail="Invalid video id")
    media = store.get_media(video_id)
    source = store.source_path(video_id)
    if media is None or source is None or not source.is_file():
        from server.footage import missing_message

        raise HTTPException(status_code=404, detail=missing_message(store, video_id))
    params = {"videoId": video_id, "detector": DETECTOR}
    key = _digest(["suggestions", video_id, source.stat().st_size, media["duration"], DETECTOR])
    return params, key


# Queue


def enqueue(store, kind: str, params: dict, key: str, member_id: str | None, fresh: bool = False) -> tuple[str, bool]:
    """Return (job id, reused). A live job, or a finished one unless fresh, is reused."""
    now = time.time()
    with database(store, write=True) as conn:
        rows = conn.execute(
            """SELECT job_id, status, result FROM jobs
               WHERE input_key = ? AND cancel_requested = 0 AND status IN ('queued', 'running', 'done')
               ORDER BY created_at DESC""",
            (key,),
        ).fetchall()
        for row in rows:
            if row["status"] != "done":
                return row["job_id"], True
            if fresh:
                continue
            if kind != "reel" or _reel_exists(store, conn, json.loads(row["result"])["reelId"]):
                return row["job_id"], True
        if member_id is not None:
            waiting = conn.execute(
                """SELECT COUNT(*) FROM jobs
                   WHERE created_by = ? AND cancel_requested = 0 AND status IN ('queued', 'running')""",
                (member_id,),
            ).fetchone()[0]
            if waiting >= MAX_WAITING:
                raise HTTPException(
                    status_code=429,
                    detail=f"You already have {MAX_WAITING} jobs waiting. Wait for one to finish or cancel one.",
                )
        job_id = new_id("job")
        conn.execute(
            """INSERT INTO jobs (job_id, kind, input_key, params, status, created_by, created_at, updated_at)
               VALUES (?, ?, ?, ?, 'queued', ?, ?, ?)""",
            (job_id, kind, key, json.dumps(params), member_id, now, now),
        )
    return job_id, False


def claim(store, owner: str, now: float | None = None, lease: float = LEASE_SECONDS) -> dict | None:
    """Take the oldest job that is queued or whose lease has expired."""
    now = time.time() if now is None else now
    with database(store, write=True) as conn:
        expired = "status = 'running' AND lease_expires < ?"
        conn.execute(
            f"""UPDATE jobs SET status = 'cancelled', lease_owner = NULL, updated_at = ?
                WHERE {expired} AND cancel_requested = 1""",
            (now, now),
        )
        conn.execute(
            f"""UPDATE jobs SET status = 'failed', lease_owner = NULL, updated_at = ?,
                    error = 'The job stopped before finishing too many times. Start it again.'
                WHERE {expired} AND attempts >= ?""",
            (now, now, MAX_ATTEMPTS),
        )
        row = conn.execute(
            f"""SELECT * FROM jobs WHERE status = 'queued' OR ({expired})
                ORDER BY created_at, job_id LIMIT 1""",
            (now,),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            """UPDATE jobs SET status = 'running', lease_owner = ?, lease_expires = ?,
                   attempts = attempts + 1, progress = 0, error = NULL, updated_at = ?
               WHERE job_id = ?""",
            (owner, now + lease, now, row["job_id"]),
        )
        return dict(conn.execute("SELECT * FROM jobs WHERE job_id = ?", (row["job_id"],)).fetchone())


def _oldest_waiting(store, now: float) -> float | None:
    with database(store) as conn:
        row = conn.execute(
            """SELECT MIN(created_at) AS oldest FROM jobs
               WHERE status = 'queued' OR (status = 'running' AND lease_expires < ?)""",
            (now,),
        ).fetchone()
    return row["oldest"]


class Worker:
    """Run this app's jobs, one at a time, for the local store and every club store."""

    def __init__(self, hub, lease: float = LEASE_SECONDS):
        self.hub = hub
        self.lease = lease
        self.owner = new_id("worker")
        self.autostart = True
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._pause = threading.Event()
        self._guard = threading.Lock()

    def start(self) -> None:
        with self._guard:
            if not self.autostart or (self._thread is not None and self._thread.is_alive()):
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="behind6-jobs", daemon=True)
            self._thread.start()
            atexit.register(self.stop)

    def wake(self) -> None:
        self.start()
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._guard:
            thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=30)
            atexit.unregister(self.stop)

    @contextmanager
    def paused(self):
        """Hold all jobs while the caller moves data. A running job goes back in the queue first."""
        self._pause.set()
        try:
            if not _RUN_LOCK.acquire(timeout=PAUSE_WAIT):
                raise RuntimeError("A background job is still running. Try again in a moment.")
            try:
                yield
            finally:
                _RUN_LOCK.release()
        finally:
            self._pause.clear()
            self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                ran = self.run_once()
            except Exception:
                log.exception("Background job worker failed")
                ran = False
            if not ran:
                self._wake.wait(POLL_SECONDS)
                self._wake.clear()

    def _targets(self) -> list[tuple[str | None, object]]:
        """Stores with a database, as (club id, store). Local mode has no club id."""
        if self.hub.mode() != "club":
            store = self.hub.local_store
            return [(None, store)] if store.db_path.is_file() else []
        return [
            (club["id"], self.hub.store_for_club(club["id"]))
            for club in self.hub.auth.list_clubs()
            if (self.hub.club_dir(club["id"]) / "app.sqlite").is_file()
        ]

    def run_once(self) -> bool:
        """Claim and run one job. Return False when nothing is waiting."""
        with _RUN_LOCK:
            if self._pause.is_set():
                return False
            now = time.time()
            waiting = []
            for index, (club_id, store) in enumerate(self._targets()):
                oldest = _oldest_waiting(store, now)
                if oldest is not None:
                    waiting.append((oldest, index, club_id, store))
            for _, _, club_id, store in sorted(waiting, key=lambda item: item[:2]):
                job = claim(store, self.owner, lease=self.lease)
                if job is not None:
                    self._run(club_id, store, job)
                    return True
        return False

    def _allowed(self, club_id: str | None, job: dict) -> str | None:
        """Check role and policy again. Return why the job may not run, or None."""
        if club_id is None:
            return None
        policy = self.hub.auth.get_policy_row(club_id)
        if policy is None:
            return "The club policy is missing."
        role = None
        if job["created_by"] is not None:
            member = self.hub.auth.get_member(job["created_by"])
            if member is None or member["revoked"] or member["clubId"] != club_id:
                return "The member who started this job no longer has access."
            role = member["role"]
        if job["kind"] == "reel":
            if role is not None and not can_export(role, policy):
                return "Export is not allowed."
        elif job["kind"] == "positions":
            if role is not None and not can_review(role):
                return "Coach or admin required."
        elif (role is not None and not can_review(role)) or not allow_suggestions(policy, has_file=False):
            return "Rally suggestions are disabled."
        return None

    def _run(self, club_id: str | None, store, job: dict) -> None:
        job_id = job["job_id"]
        finished = threading.Event()
        lost = threading.Event()
        last_check = [0.0]

        def heartbeat() -> None:
            while not finished.wait(self.lease / 3):
                try:
                    with database(store, write=True) as conn:
                        kept = conn.execute(
                            """UPDATE jobs SET lease_expires = ?
                               WHERE job_id = ? AND lease_owner = ? AND status = 'running'""",
                            (time.time() + self.lease, job_id, self.owner),
                        ).rowcount
                except sqlite3.Error:
                    log.exception("Could not renew the lease of %s", job_id)
                    continue
                if not kept:
                    lost.set()
                    return

        def progress(fraction: float) -> None:
            if self._stop.is_set() or self._pause.is_set():
                raise Stopped("shutdown")
            if lost.is_set():
                raise Stopped("lost")
            if time.monotonic() - last_check[0] < 0.25:
                return
            last_check[0] = time.monotonic()
            with database(store, write=True) as conn:
                row = conn.execute(
                    "SELECT cancel_requested, lease_owner FROM jobs WHERE job_id = ?", (job_id,)
                ).fetchone()
                if row is None or row["lease_owner"] != self.owner:
                    raise Stopped("lost")
                if row["cancel_requested"]:
                    raise Stopped("cancelled")
                conn.execute(
                    "UPDATE jobs SET progress = ?, updated_at = ? WHERE job_id = ?",
                    (round(fraction, 3), time.time(), job_id),
                )

        beat = threading.Thread(target=heartbeat, name="behind6-lease", daemon=True)
        beat.start()
        try:
            refusal = self._allowed(club_id, job)
            if refusal:
                self._end(store, job_id, "failed", refusal)
                return
            progress(0.0)
            params = json.loads(job["params"])
            if job["kind"] == "reel":
                self._render(store, job, params, progress)
            elif job["kind"] == "positions":
                self._track(store, job, params, progress)
            else:
                self._suggest(store, job, params, progress)
        except Stopped as exc:
            if exc.reason == "cancelled":
                self._end(store, job_id, "cancelled", None)
            elif exc.reason == "shutdown":
                self._release(store, job_id)
        except HTTPException as exc:
            self._end(store, job_id, "failed", str(exc.detail))
        except Exception as exc:
            log.exception("Job %s failed", job_id)
            what = {"reel": "render the reel", "positions": "track the players"}.get(job["kind"], "suggest rallies")
            self._end(store, job_id, "failed", f"Could not {what}: {exc}")
        finally:
            finished.set()
            beat.join()

    def _end(self, store, job_id: str, status: str, error: str | None) -> None:
        with database(store, write=True) as conn:
            conn.execute(
                """UPDATE jobs SET status = ?, error = ?, lease_owner = NULL, updated_at = ?
                   WHERE job_id = ? AND lease_owner = ?""",
                (status, error, time.time(), job_id, self.owner),
            )

    def _release(self, store, job_id: str) -> None:
        """Give the job back on shutdown. A clean stop does not use up an attempt."""
        with database(store, write=True) as conn:
            conn.execute(
                """UPDATE jobs SET status = 'queued', lease_owner = NULL, progress = 0,
                       attempts = attempts - 1, updated_at = ?
                   WHERE job_id = ? AND lease_owner = ?""",
                (time.time(), job_id, self.owner),
            )

    def _finish(self, conn: sqlite3.Connection, job_id: str, result: dict) -> None:
        done = conn.execute(
            """UPDATE jobs SET status = 'done', progress = 1, result = ?, lease_owner = NULL, updated_at = ?
               WHERE job_id = ? AND lease_owner = ? AND cancel_requested = 0""",
            (json.dumps(result), time.time(), job_id, self.owner),
        ).rowcount
        if not done:
            row = conn.execute("SELECT cancel_requested FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            raise Stopped("cancelled" if row and row["cancel_requested"] else "lost")

    def _suggest(self, store, job: dict, params: dict, progress) -> None:
        media = store.get_media(params["videoId"])
        source = store.source_path(params["videoId"])
        if media is None or source is None or not source.is_file():
            raise HTTPException(status_code=404, detail="The film is missing. Relink it and try again.")
        found = vision_bridge.suggest(source, media["times"], media["duration"], None, progress)
        intervals = [{"start": float(item["start"]), "end": float(item["end"])} for item in found or []]
        with database(store, write=True) as conn:
            self._finish(conn, job["job_id"], {"intervals": intervals})

    def _track(self, store, job: dict, params: dict, progress) -> None:
        from server.positions import run_job

        result = run_job(store, params, progress)
        with database(store, write=True) as conn:
            self._finish(conn, job["job_id"], result)

    def _render(self, store, job: dict, params: dict, progress) -> None:
        source = store.source_path(params["videoId"])
        if source is None or not source.is_file():
            raise HTTPException(status_code=404, detail="The film for this reel is missing. Relink it and try again.")
        require_space(store.reel_dir, source.stat().st_size)
        reel_id = new_id("reel")
        with database(store, write=True) as conn:
            # An interrupted attempt leaves a folder that no reel row names.
            previous = job["work_reel_id"]
            if previous and not _reel_exists(store, conn, previous):
                shutil.rmtree(store.reel_dir / previous, ignore_errors=True)
            conn.execute("UPDATE jobs SET work_reel_id = ? WHERE job_id = ?", (reel_id, job["job_id"]))
        folder = store.reel_dir / reel_id
        folder.mkdir(parents=True)
        saved = False
        try:
            partial = folder / "reel.part.mp4"
            intervals = [{"id": str(index), **item} for index, item in enumerate(params["intervals"])]
            manifest = vision_bridge.render(
                source, partial, intervals, params["before"], params["after"], progress
            )
            progress(0.98)
            _name_sources(manifest, params)
            (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
            partial.replace(folder / "reel.mp4")
            entry = {
                key: params[key]
                for key in ("name", "videoId", "projectRevision", "mode", "before", "after", "sources", "digest")
            }
            entry["createdAt"] = _now_iso()
            entry["createdBy"] = job["created_by"]
            with database(store, write=True) as conn:
                self._finish(conn, job["job_id"], {"reelId": reel_id, "skipped": params["skipped"]})
                conn.execute(
                    "INSERT INTO reels (reel_id, video_name, manifest_name) VALUES (?, 'reel.mp4', 'manifest.json')",
                    (reel_id,),
                )
                _save_entry(conn, reel_id, entry)
            saved = True
        finally:
            if not saved:
                shutil.rmtree(folder, ignore_errors=True)


def _name_sources(manifest: dict, params: dict) -> None:
    """Replace the renderer's positional ids with rally and contact ids."""
    sources = params["sources"]

    def unique(values):
        return list(dict.fromkeys(values))

    for clip in manifest["clips"]:
        used = [sources[int(index)] for index in clip["rallyIds"]]
        clip["rallyIds"] = unique(item["rallyId"] for item in used)
        if params["mode"] == "contact":
            clip["contactIds"] = [item["contactId"] for item in used]
    manifest["rallyIds"] = unique(rally_id for clip in manifest["clips"] for rally_id in clip["rallyIds"])
    manifest["mode"] = params["mode"]
    manifest["sources"] = sources
    manifest["projectRevision"] = params["projectRevision"]


# Library


def _reel_exists(store, conn: sqlite3.Connection, reel_id: str) -> bool:
    row = conn.execute("SELECT video_name FROM reels WHERE reel_id = ?", (reel_id,)).fetchone()
    return row is not None and (store.reel_dir / reel_id / row["video_name"]).is_file()


def _library_entry(store, reel_id: str) -> dict | None:
    with database(store) as conn:
        row = conn.execute("SELECT body FROM reel_library WHERE reel_id = ?", (reel_id,)).fetchone()
    return None if row is None else json.loads(row["body"])


def list_reels(store) -> list[dict]:
    with database(store) as conn:
        rows = conn.execute(
            """SELECT reels.reel_id, reel_library.body FROM reels
               LEFT JOIN reel_library ON reel_library.reel_id = reels.reel_id"""
        ).fetchall()
    project = store.get_project()
    reels = []
    for row in rows:
        reel_id = row["reel_id"]
        entry = json.loads(row["body"]) if row["body"] else {}
        out_of_date, note = None, LEGACY_NOTE
        if entry:
            note = UNKNOWN_SOURCE_NOTE
            if entry["sources"]:
                current = _current_digest(project, entry["videoId"], entry["sources"])
                out_of_date = current != entry["digest"]
                note = None
                if current is None:
                    note = "A source rally or contact was removed, or its set now uses other film."
                elif out_of_date:
                    note = "A source rally or contact changed after this reel was made."
        reels.append(
            {
                "reelId": reel_id,
                "name": entry.get("name") or "Earlier reel",
                "url": f"/api/reel/{reel_id}",
                "manifestUrl": f"/api/reel/{reel_id}/manifest",
                "createdAt": entry.get("createdAt"),
                "createdBy": entry.get("createdBy"),
                "projectRevision": entry.get("projectRevision"),
                "mode": entry.get("mode"),
                "before": entry.get("before"),
                "after": entry.get("after"),
                "sourceIds": entry.get("sources") or [],
                "outOfDate": out_of_date,
                "note": note,
                "canRebuild": bool(entry.get("sources")),
            }
        )
    reels.sort(key=lambda item: (item["createdAt"] or "", item["reelId"]), reverse=True)
    return reels


def delete_reel(store, reel_id: str) -> None:
    """Remove a reel's derived files and rows. The film is never touched."""
    folder = (store.reel_dir / reel_id).resolve()
    if folder.parent != store.reel_dir.resolve():
        raise HTTPException(status_code=400, detail="Invalid reel id")
    with database(store, write=True) as conn:
        conn.execute("DELETE FROM reels WHERE reel_id = ?", (reel_id,))
        conn.execute("DELETE FROM reel_library WHERE reel_id = ?", (reel_id,))
    shutil.rmtree(folder, ignore_errors=True)


# Routes


def _job_payload(row: sqlite3.Row) -> dict:
    params = json.loads(row["params"])
    result = json.loads(row["result"]) if row["result"] else None
    if row["kind"] == "reel":
        request = {
            "kind": "reel",
            "setId": params["sources"][0]["setId"],
            "mode": params["mode"],
            "before": params["before"],
            "after": params["after"],
            "name": params["name"],
            "sources": [{k: v for k, v in item.items() if k != "setId"} for item in params["sources"]],
        }
        if result:
            result["url"] = f"/api/reel/{result['reelId']}"
            result["manifestUrl"] = f"/api/reel/{result['reelId']}/manifest"
    elif row["kind"] == "positions":
        request = {"kind": "positions", "setId": params["setId"]}
    else:
        request = {"kind": "suggestions", "videoId": params["videoId"]}
    return {
        "id": row["job_id"],
        "kind": row["kind"],
        "status": row["status"],
        "progress": row["progress"],
        "attempts": row["attempts"],
        "error": row["error"],
        "cancelRequested": bool(row["cancel_requested"]),
        "createdBy": row["created_by"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "request": request,
        "result": result,
    }


def _job_row(store, job_id: str) -> sqlite3.Row:
    if not is_safe_id(job_id):
        raise HTTPException(status_code=400, detail="Invalid job id")
    with database(store) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Unknown job")
    return row


ACTIONS = {"reel": "export", "suggestions": "review", "positions": "review"}


def register_jobs_routes(app: FastAPI, resolve_store, require_access) -> None:
    worker = Worker(app.state.hub)
    app.state.jobs = worker
    app.state.hub.pause_jobs = worker.paused
    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        # Jobs left by an earlier process are picked up when the server starts.
        worker.start()
        try:
            async with inner(application) as state:
                yield state
        finally:
            await run_in_threadpool(worker.stop)

    app.router.lifespan_context = lifespan

    def member(request: Request) -> tuple[str | None, str | None]:
        """(member id, role) in club mode, (None, None) in local mode."""
        session = request.state.club["session"]
        return (None, None) if session is None else (session["memberId"], session["role"])

    def require_owner(request: Request, created_by: str | None) -> None:
        member_id, role = member(request)
        if member_id is not None and not can_review(role) and created_by != member_id:
            raise HTTPException(status_code=403, detail="Only a coach or its creator can do that")

    def allowed(request: Request, action: str) -> bool:
        try:
            require_access(request, action)
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            return False
        return True

    @app.post("/api/jobs")
    async def post_job(request: Request):
        require_access(request, "read")
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Job body must be JSON") from exc
        kind = body.get("kind") if isinstance(body, dict) else None
        if not isinstance(kind, str) or kind not in ACTIONS:
            raise HTTPException(status_code=400, detail="kind must be reel, suggestions or positions")
        require_access(request, ACTIONS[kind])
        ctx = request.state.club
        if kind == "suggestions" and not allow_suggestions(ctx["policy"], has_file=False, local=ctx["local"]):
            raise HTTPException(status_code=403, detail="Rally suggestions are disabled")
        store = resolve_store(request)
        from server.footage import require_team_review

        def add():
            if kind == "positions":
                from server.positions import job_params

                params = job_params(store, body)
                key = _digest(["positions", params["setId"], params["videoId"]])
            else:
                build = _reel_params if kind == "reel" else _suggestion_params
                params, key = build(store, body)
            if kind == "reel":
                require_team_review(request, store, params["videoId"])
            # A finished positions job is never reused. It decides for itself which rallies changed.
            fresh = kind == "positions" or body.get("rebuildOf") is not None
            job_id, reused = enqueue(store, kind, params, key, member(request)[0], fresh=fresh)
            return {**_job_payload(_job_row(store, job_id)), "reused": reused, "skipped": params.get("skipped", 0)}

        payload = await run_in_threadpool(add)
        worker.wake()
        return payload

    @app.get("/api/jobs")
    def get_jobs(request: Request):
        require_access(request, "read")
        kinds = [kind for kind, action in ACTIONS.items() if allowed(request, action)]
        if not kinds:
            raise HTTPException(status_code=403, detail="Export is not allowed")
        with database(resolve_store(request)) as conn:
            rows = conn.execute(
                f"""SELECT * FROM jobs WHERE kind IN ({','.join('?' * len(kinds))})
                    ORDER BY created_at DESC LIMIT ?""",
                (*kinds, LIST_LIMIT),
            ).fetchall()
        return {"jobs": [_job_payload(row) for row in rows]}

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str, request: Request):
        require_access(request, "read")
        row = _job_row(resolve_store(request), job_id)
        require_access(request, ACTIONS[row["kind"]])
        return _job_payload(row)

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, request: Request):
        require_access(request, "read")
        store = resolve_store(request)
        row = _job_row(store, job_id)
        require_access(request, ACTIONS[row["kind"]])
        require_owner(request, row["created_by"])
        now = time.time()
        with database(store, write=True) as conn:
            # A running job with a live lease stops at its next progress step.
            conn.execute(
                """UPDATE jobs SET status = 'cancelled', lease_owner = NULL, updated_at = ?
                   WHERE job_id = ? AND (status = 'queued' OR (status = 'running' AND lease_expires < ?))""",
                (now, job_id, now),
            )
            conn.execute(
                "UPDATE jobs SET cancel_requested = 1, updated_at = ? WHERE job_id = ? AND status = 'running'",
                (now, job_id),
            )
        return _job_payload(_job_row(store, job_id))

    @app.get("/api/reels")
    def get_reels(request: Request):
        require_access(request, "export")
        member_id, role = member(request)
        reels = list_reels(resolve_store(request))
        for reel in reels:
            created_by = reel.pop("createdBy")
            reel["canDelete"] = member_id is None or can_review(role) or created_by == member_id
        return {"reels": reels}

    @app.delete("/api/reels/{reel_id}")
    def remove_reel(reel_id: str, request: Request):
        require_access(request, "export")
        if not is_safe_id(reel_id):
            raise HTTPException(status_code=400, detail="Invalid reel id")
        store = resolve_store(request)
        if store.reel_file(reel_id) is None:
            raise HTTPException(status_code=404, detail="Unknown reel")
        require_owner(request, (_library_entry(store, reel_id) or {}).get("createdBy"))
        delete_reel(store, reel_id)
        return {"ok": True}
