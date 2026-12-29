"""Footage permissions, storage sizes and scoped deletion.

See server/footage.md for the contract.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from server import vision_bridge
from server.ids import is_safe_id
from server.imports import PLAYBACK_PER_ORIGINAL, require_space
from server.jobs import database
from server.policy import can_review
from server.positions import delete_film, film_counts
from server.sample_id import is_current_synthetic_sample, is_old_synthetic_sample

log = logging.getLogger(__name__)

PERMISSIONS = ("allowed", "not_allowed", "not_recorded")
SCOPES = ("playback", "reels", "film")
COLUMNS = (
    "video_id", "name", "imported_at", "recorded_on", "team_review", "model_improvement",
    "public_demo", "consent_note", "keep_until", "synthetic",
)
_PERMISSION_COLUMNS = ("team_review", "model_improvement", "public_demo")
# PATCH and response names for the columns an admin can change.
FIELDS = {
    "name": "name",
    "recordedOn": "recorded_on",
    "teamReview": "team_review",
    "modelImprovement": "model_improvement",
    "publicDemo": "public_demo",
    "consentNote": "consent_note",
    "keepUntil": "keep_until",
}
MAX_NAME = 80
MAX_NOTE = 500
CANCEL_WAIT = 20.0

MISSING_ORIGINAL = "The original film is missing. Relink it on the set that uses it."
MISSING_PLAYBACK = "The playback copy was deleted. An admin can rebuild it under Backup."
NOT_FOR_PLAYERS = "Team review is not allowed for this film. Ask a coach or admin."

_STREAMS = re.compile(r"^/api/(video|reel)/([A-Za-z0-9_-]{1,64})(/manifest)?$")
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


class Unsafe(Exception):
    """A path is outside the folder it must be in."""


def _ensure(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS footage (
            video_id TEXT PRIMARY KEY, name TEXT NOT NULL, imported_at TEXT NOT NULL, recorded_on TEXT,
            team_review TEXT NOT NULL, model_improvement TEXT NOT NULL, public_demo TEXT NOT NULL,
            consent_note TEXT NOT NULL, keep_until TEXT, synthetic INTEGER NOT NULL
        )"""
    )
    conn.execute("CREATE TABLE IF NOT EXISTS footage_uploads (name TEXT PRIMARY KEY, video_id TEXT NOT NULL)")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS footage_deletions (
            video_id TEXT PRIMARY KEY, scope TEXT NOT NULL, targets TEXT NOT NULL
        )"""
    )


@contextmanager
def _db(store, write: bool = False):
    with database(store, write) as conn:
        _ensure(conn)
        yield conn


@contextmanager
def _exclusive(store):
    """One deletion or rebuild at a time for each store."""
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(str(store.data_dir.resolve()), threading.Lock())
    if not lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Another film change is running. Try again in a moment.")
    try:
        yield
    finally:
        lock.release()


def _iso(stamp: float) -> str:
    moment = datetime.fromtimestamp(stamp, timezone.utc).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


# Records


def _insert(conn, video_id: str, name: str, imported_at: str, synthetic: bool) -> None:
    conn.execute(
        """INSERT OR IGNORE INTO footage (video_id, name, imported_at, team_review, model_improvement,
               public_demo, consent_note, synthetic)
           VALUES (?, ?, ?, 'allowed', 'not_recorded', 'not_recorded', '', ?)""",
        (video_id, name, imported_at, int(synthetic)),
    )


def record_import(store, video_id: str, filename: str) -> None:
    name = Path(filename or "").stem.strip()[:MAX_NAME] or "Imported film"
    with _db(store, write=True) as conn:
        _insert(conn, video_id, name, _iso(time.time()), False)


def ensure_records(store) -> None:
    """Give every stored film a record, including films from before this table."""
    with _db(store) as conn:
        missing = [
            row["video_id"]
            for row in conn.execute(
                "SELECT video_id FROM media WHERE video_id NOT IN (SELECT video_id FROM footage)"
            )
        ]
    for video_id in missing:
        source = store.source_path(video_id)
        found = source is not None and source.is_file()
        synthetic = found and (is_current_synthetic_sample(source) or is_old_synthetic_sample(source))
        imported = _iso(source.stat().st_mtime if found else time.time())
        name = "Synthetic sample film" if synthetic else f"Film imported {imported[:10]}"
        with _db(store, write=True) as conn:
            _insert(conn, video_id, name, imported, synthetic)


def _record(store, video_id: str) -> dict | None:
    with _db(store) as conn:
        row = conn.execute("SELECT * FROM footage WHERE video_id = ?", (video_id,)).fetchone()
    return None if row is None else dict(row)


def _sets_of(project: dict, video_id: str) -> list[dict]:
    return [
        {"id": item.get("id"), "name": item.get("name")}
        for item in project.get("sets") or []
        if item.get("videoId") == video_id
    ]


def _known(store, video_id: str) -> bool:
    return store.get_media(video_id) is not None or bool(_sets_of(store.get_project(), video_id))


def missing_message(store, video_id: str) -> str:
    return MISSING_ORIGINAL if _known(store, video_id) else "Unknown video"


# Access


def _is_player(request: Request) -> bool:
    role = request.state.club["role"]
    return role is not None and not can_review(role)


def require_team_review(request: Request, store, video_id: str | None) -> None:
    """Refuse a player for a film the team may not review. None means the film is unknown."""
    if not _is_player(request):
        return
    with _db(store) as conn:
        if video_id is None:
            row = conn.execute("SELECT 1 FROM footage WHERE team_review != 'allowed' LIMIT 1").fetchone()
        else:
            row = conn.execute(
                "SELECT 1 FROM footage WHERE video_id = ? AND team_review != 'allowed'", (video_id,)
            ).fetchone()
    if row is not None:
        raise HTTPException(status_code=403, detail=NOT_FOR_PLAYERS)


def _reel_films(store, conn) -> dict[str, str | None]:
    """The film of every reel, or None for a reel that does not record it."""
    rows = conn.execute(
        """SELECT reels.reel_id, reels.manifest_name, reel_library.body FROM reels
           LEFT JOIN reel_library ON reel_library.reel_id = reels.reel_id"""
    ).fetchall()
    films = {}
    for row in rows:
        video_id = json.loads(row["body"]).get("videoId") if row["body"] else None
        if video_id is None:
            try:
                manifest = store.reel_dir / row["reel_id"] / row["manifest_name"]
                video_id = json.loads(manifest.read_text()).get("videoId")
            except (OSError, ValueError, AttributeError):
                video_id = None
        films[row["reel_id"]] = video_id
    return films


def _check_stream(request: Request, store, kind: str, item_id: str) -> None:
    if kind == "reel":
        with _db(store) as conn:
            films = _reel_films(store, conn)
        if item_id in films:
            require_team_review(request, store, films[item_id])
        return
    require_team_review(request, store, item_id)
    playback = store.playback_path(item_id)
    if playback is not None and playback.is_file():
        return
    if not _known(store, item_id):
        return
    source = store.source_path(item_id)
    found = source is not None and source.is_file()
    raise HTTPException(status_code=404, detail=MISSING_PLAYBACK if found else MISSING_ORIGINAL)


# Listing


def _bytes(path: Path | None) -> int | None:
    return path.stat().st_size if path is not None and path.is_file() else None


def list_footage(store, with_note: bool) -> list[dict]:
    ensure_records(store)
    project = store.get_project()
    referenced = [item.get("videoId") for item in project.get("sets") or [] if item.get("videoId")]
    with _db(store) as conn:
        records = {row["video_id"]: dict(row) for row in conn.execute("SELECT * FROM footage")}
        media = {row["video_id"] for row in conn.execute("SELECT video_id FROM media")}
        pending = {row["video_id"]: row["scope"] for row in conn.execute("SELECT * FROM footage_deletions")}
        reels: dict[str, list] = {}
        films = _reel_films(store, conn)
        names = {
            row["reel_id"]: json.loads(row["body"]).get("name")
            for row in conn.execute("SELECT * FROM reel_library")
        }
    for reel_id, video_id in films.items():
        reels.setdefault(video_id, []).append({"reelId": reel_id, "name": names.get(reel_id) or "Earlier reel"})
    listed = []
    for video_id in dict.fromkeys([*sorted(media), *referenced, *pending]):
        record = records.get(video_id)
        original = _bytes(store.source_path(video_id))
        playback = _bytes(store.playback_path(video_id))
        keep = record["keep_until"] if record else None
        overdue = (date.today() - date.fromisoformat(keep)).days if keep else 0
        item = {
            "videoId": video_id,
            "name": record["name"] if record else "Missing film",
            "synthetic": bool(record and record["synthetic"]),
            "importedAt": record["imported_at"] if record else None,
            "recordedOn": record["recorded_on"] if record else None,
            "teamReview": record["team_review"] if record else "allowed",
            "modelImprovement": record["model_improvement"] if record else "not_recorded",
            "publicDemo": record["public_demo"] if record else "not_recorded",
            "keepUntil": keep,
            "daysOverdue": overdue if overdue > 0 else None,
            "originalBytes": original,
            "playbackBytes": playback,
            "missingOriginal": original is None,
            "missingPlayback": playback is None,
            "sets": _sets_of(project, video_id),
            "reels": reels.get(video_id, []),
            "deletionPending": pending.get(video_id),
        }
        if with_note:
            item["consentNote"] = record["consent_note"] if record else ""
        listed.append(item)
    return listed


def _date(value, label: str) -> str | None:
    if value is None or value == "":
        return None
    try:
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError(value)
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError(f"{label} must be a date like 2026-03-01") from exc


def _checked_field(column: str, value, label: str):
    if column in _PERMISSION_COLUMNS:
        if value not in PERMISSIONS:
            raise ValueError(f"{label} must be allowed, not_allowed or not_recorded")
        return value
    if column in ("recorded_on", "keep_until"):
        return _date(value, label)
    limit = MAX_NAME if column == "name" else MAX_NOTE
    if not isinstance(value, str) or len(value.strip()) > limit or (column == "name" and not value.strip()):
        raise ValueError(f"{label} must be text of up to {limit} characters")
    return value.strip()


def update_record(store, video_id: str, body: dict) -> None:
    if not body or set(body) - set(FIELDS):
        raise ValueError(f"Send only these fields: {', '.join(FIELDS)}")
    changes = {FIELDS[key]: _checked_field(FIELDS[key], value, key) for key, value in body.items()}
    ensure_records(store)
    if _record(store, video_id) is None and not _known(store, video_id):
        raise HTTPException(status_code=404, detail="Unknown film")
    with _db(store, write=True) as conn:
        _insert(conn, video_id, "Missing film", _iso(time.time()), False)
        assignments = ", ".join(f"{column} = ?" for column in changes)
        conn.execute(f"UPDATE footage SET {assignments} WHERE video_id = ?", (*changes.values(), video_id))


def carry_restriction(store, video_id: str, previous: str) -> None:
    """A relinked film keeps a team review restriction. It never gains a permission."""
    old = _record(store, previous)
    if old is None or old["team_review"] == "allowed":
        return
    ensure_records(store)
    with _db(store, write=True) as conn:
        conn.execute("UPDATE footage SET team_review = ? WHERE video_id = ?", (old["team_review"], video_id))


def record_upload(store, video_id: str, path: Path) -> None:
    """Remember which film an uploaded proposal file belongs to."""
    with _db(store, write=True) as conn:
        conn.execute("INSERT OR REPLACE INTO footage_uploads (name, video_id) VALUES (?, ?)", (path.name, video_id))


# Deletion


def _target(store, parts: list[str]) -> Path:
    """Turn ["media", id, name] into a path, or refuse if it could leave that folder."""
    roots = {"media": store.media_dir, "reels": store.reel_dir, "uploads": store.upload_dir}
    root, *names = parts
    if root not in roots or not names:
        raise Unsafe(parts)
    if any(name in ("", ".", "..") or Path(name).name != name or "\\" in name for name in names):
        raise Unsafe(parts)
    path = roots[root].resolve().joinpath(*names)
    # A linked folder on the way would delete somewhere else.
    if path.parent.resolve() != path.parent or (path.is_symlink() and path.is_dir()):
        raise Unsafe(parts)
    return path


def _files(path: Path) -> list[Path]:
    if path.is_symlink() or path.is_file():
        return [path]
    if not path.is_dir():
        return []
    return [item for child in sorted(path.iterdir()) for item in _files(child)]


def _plan(store, conn, video_id: str, scope: str) -> dict:
    """What one deletion removes: path targets and the reel ids among them."""
    media = conn.execute("SELECT * FROM media WHERE video_id = ?", (video_id,)).fetchone()
    targets: list[list[str]] = []
    reel_ids: list[str] = []
    blocked = None
    if scope == "playback" and media is not None:
        parts = ["media", video_id, media["playback_name"]]
        playback = _target(store, parts)
        source = _target(store, ["media", video_id, media["source_name"]])
        if playback.is_file():
            targets.append(parts)
            if not source.is_file():
                blocked = "The original is missing, so this is the only copy. Delete the whole film instead."
            elif media["playback_name"] == media["source_name"] or (
                not playback.is_symlink() and playback.samefile(source)
            ):
                blocked = "The playback copy is the original file. It cannot be deleted on its own."
    if scope in ("reels", "film"):
        reel_ids = sorted(reel_id for reel_id, film in _reel_films(store, conn).items() if film == video_id)
        leftovers = [
            row["work_reel_id"]
            for row in conn.execute("SELECT * FROM jobs WHERE kind = 'reel' AND work_reel_id IS NOT NULL")
            if json.loads(row["params"])["videoId"] == video_id
            and conn.execute("SELECT 1 FROM reels WHERE reel_id = ?", (row["work_reel_id"],)).fetchone() is None
            and (store.reel_dir / row["work_reel_id"]).exists()
        ]
        targets += [["reels", reel_id] for reel_id in [*reel_ids, *leftovers]]
    if scope == "film":
        targets.append(["media", video_id])
        targets += [
            ["uploads", row["name"]]
            for row in conn.execute("SELECT name FROM footage_uploads WHERE video_id = ? ORDER BY name", (video_id,))
        ]
    for parts in targets:
        _target(store, parts)
    return {"targets": targets, "reelIds": reel_ids, "blocked": blocked}


def _active_jobs(conn, video_id: str, scope: str) -> list:
    if scope == "playback":
        return []
    return [
        row
        for row in conn.execute("SELECT * FROM jobs WHERE status IN ('queued', 'running') ORDER BY job_id")
        if json.loads(row["params"])["videoId"] == video_id and (scope == "film" or row["kind"] == "reel")
    ]


def preview(store, video_id: str, scope: str) -> dict:
    if scope not in SCOPES:
        raise HTTPException(status_code=400, detail="scope must be playback, reels or film")
    project = store.get_project()
    with _db(store) as conn:
        row = conn.execute("SELECT * FROM footage_deletions WHERE video_id = ?", (video_id,)).fetchone()
        if row is not None:
            if row["scope"] != scope:
                raise HTTPException(
                    status_code=409, detail=f"Finish the unfinished deletion first. Its scope is {row['scope']}."
                )
            plan = {"targets": json.loads(row["targets"]), "reelIds": [], "blocked": None}
        else:
            media = conn.execute("SELECT 1 FROM media WHERE video_id = ?", (video_id,)).fetchone()
            if media is None and not _sets_of(project, video_id):
                raise HTTPException(status_code=404, detail="Unknown film")
            plan = _plan(store, conn, video_id, scope)
        jobs = [{"id": job["job_id"], "kind": job["kind"]} for job in _active_jobs(conn, video_id, scope)]
        earlier_reels = sum(film is None for film in _reel_films(store, conn).values())
        matched = {item["name"] for item in conn.execute("SELECT name FROM footage_uploads")}
        counts = film_counts(conn, video_id) if scope == "film" else {"trackedRallies": 0, "positionEntries": 0}
    items = []
    for parts in plan["targets"]:
        base = _target(store, parts)
        for path in _files(base):
            items.append({"path": "/".join([*parts, *path.relative_to(base).parts]), "bytes": path.lstat().st_size})
    sets = _sets_of(project, video_id)
    stays = ["Tagged contacts, scores and edit history stay."]
    if scope == "playback":
        stays.append("The original film stays. You can rebuild the playback copy from it.")
    elif scope == "reels":
        stays.append("The original film and the playback copy stay.")
    elif sets:
        stays.append(f"{', '.join(item['name'] for item in sets)} will show no film until you relink one.")
    if scope == "film":
        stays.append("Saved suggestions stay. They hold times and labels, with no pictures.")
    stays.append("Backups and downloaded copies are outside the app. Delete those yourself.")
    if scope != "playback" and earlier_reels:
        stays.append(
            f"{earlier_reels} earlier reels do not record their film, so they stay. Delete them in the export library."
        )
    unmatched = sum(path.name not in matched for path in store.upload_dir.iterdir())
    if scope == "film" and unmatched:
        stays.append(f"{unmatched} older uploaded suggestion files do not record their film, so they stay.")
    digest = hashlib.sha256(
        json.dumps([video_id, scope, items, jobs, [item["id"] for item in sets], row is not None, counts]).encode()
    ).hexdigest()
    return {
        "videoId": video_id,
        "scope": scope,
        "files": items,
        "bytes": sum(item["bytes"] for item in items),
        "reels": len(plan["reelIds"]),
        "jobs": jobs,
        **counts,
        "sets": sets,
        "stays": stays,
        "blocked": plan["blocked"],
        "resuming": row is not None,
        "digest": digest,
    }


def _stop_jobs(store, video_id: str, scope: str) -> None:
    """Cancel this film's jobs and wait until none is still working on it."""
    deadline = time.monotonic() + CANCEL_WAIT
    while True:
        with _db(store, write=True) as conn:
            running = _cancel(conn, video_id, scope)
        if not running:
            return
        if time.monotonic() > deadline:
            raise HTTPException(
                status_code=409, detail="A job on this film is still stopping. Nothing was deleted. Try again."
            )
        time.sleep(0.2)


def _cancel(conn, video_id: str, scope: str) -> int:
    """Cancel queued jobs, ask running ones to stop and count those still running."""
    now = time.time()
    running = 0
    for job in _active_jobs(conn, video_id, scope):
        if job["status"] == "running" and job["lease_expires"] >= now:
            running += 1
            conn.execute("UPDATE jobs SET cancel_requested = 1, updated_at = ? WHERE job_id = ?", (now, job["job_id"]))
        else:
            conn.execute(
                "UPDATE jobs SET status = 'cancelled', lease_owner = NULL, updated_at = ? WHERE job_id = ?",
                (now, job["job_id"]),
            )
    return running


def _commit(store, video_id: str, scope: str) -> None:
    """Forget the deleted things and write down the files to remove, in one transaction."""
    with _db(store, write=True) as conn:
        plan = _plan(store, conn, video_id, scope)
        _cancel(conn, video_id, scope)
        conn.execute(
            "INSERT INTO footage_deletions (video_id, scope, targets) VALUES (?, ?, ?)",
            (video_id, scope, json.dumps(plan["targets"])),
        )
        for reel_id in plan["reelIds"]:
            conn.execute("DELETE FROM reels WHERE reel_id = ?", (reel_id,))
            conn.execute("DELETE FROM reel_library WHERE reel_id = ?", (reel_id,))
        if scope == "film":
            for table in ("media", "footage", "footage_uploads"):
                conn.execute(f"DELETE FROM {table} WHERE video_id = ?", (video_id,))
            delete_film(conn, video_id)


def _remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path)


def _finish(store, video_id: str) -> None:
    with _db(store) as conn:
        row = conn.execute("SELECT targets FROM footage_deletions WHERE video_id = ?", (video_id,)).fetchone()
    failed = False
    for parts in json.loads(row["targets"]):
        try:
            _remove(_target(store, parts))
        except (OSError, Unsafe):
            log.exception("Could not delete %s", "/".join(parts))
            failed = True
    if failed:
        raise HTTPException(
            status_code=500, detail="Some files could not be deleted. Open the deletion again to finish it."
        )
    with _db(store, write=True) as conn:
        conn.execute("DELETE FROM footage_deletions WHERE video_id = ?", (video_id,))


def delete_footage(store, video_id: str, scope: str, digest: str) -> dict:
    with _exclusive(store):
        planned = preview(store, video_id, scope)
        if digest != planned["digest"]:
            raise HTTPException(
                status_code=409, detail="The film changed since the preview. Nothing was deleted. Check it again."
            )
        if planned["blocked"]:
            raise HTTPException(status_code=409, detail=planned["blocked"])
        if not planned["resuming"]:
            _stop_jobs(store, video_id, scope)
            _commit(store, video_id, scope)
        _finish(store, video_id)
    return {"deleted": scope, "files": len(planned["files"]), "bytes": planned["bytes"]}


def pending_deletions(store) -> set[str]:
    with _db(store) as conn:
        return {row["video_id"] for row in conn.execute("SELECT video_id FROM footage_deletions")}


def rebuild_playback(store, video_id: str) -> None:
    with _exclusive(store):
        if video_id in pending_deletions(store):
            raise HTTPException(status_code=409, detail="Finish the unfinished deletion first.")
        media = store.get_media(video_id)
        source = store.source_path(video_id)
        if media is None or source is None or not source.is_file():
            raise HTTPException(status_code=404, detail=missing_message(store, video_id))
        if media["playback_name"] == media["source_name"]:
            raise HTTPException(status_code=409, detail="This film plays from its original file.")
        playback = _target(store, ["media", video_id, media["playback_name"]])
        require_space(store.media_dir, int(source.stat().st_size * PLAYBACK_PER_ORIGINAL))
        partial = _target(store, ["media", video_id, "playback.rebuild.mp4"])
        try:
            info = vision_bridge.prepare(source, partial)
            partial.replace(playback)
        except Exception as exc:
            log.exception("Could not rebuild the playback copy of %s", video_id)
            raise HTTPException(status_code=400, detail=f"Could not rebuild the playback copy: {exc}") from exc
        finally:
            partial.unlink(missing_ok=True)
        store._save_media(video_id, media["source_name"], media["playback_name"], info)


# Backup


def export_footage(store, video_ids: list[str]) -> dict:
    ensure_records(store)
    records = [_record(store, video_id) for video_id in video_ids]
    return {"films": [record for record in records if record is not None]}


def checked_footage(payload: dict) -> dict:
    """Reject a footage record that cannot be restored, before anything is written."""
    films = payload.get("films")
    if not isinstance(films, list):
        raise ValueError("footage.json must list films")
    for row in films:
        if not isinstance(row, dict) or set(row) != set(COLUMNS):
            raise ValueError("footage.json has a bad row")
        if not isinstance(row["video_id"], str) or not isinstance(row["imported_at"], str):
            raise ValueError("footage.json has a bad row")
        if row["synthetic"] not in (0, 1):
            raise ValueError("footage.json has a bad row")
        for column in FIELDS.values():
            _checked_field(column, row[column], f"footage.json {column}")
    # A trial insert finds text the database cannot hold.
    trial = sqlite3.connect(":memory:")
    trial.row_factory = sqlite3.Row
    try:
        replace_footage(trial, payload, {})
    except (sqlite3.Error, UnicodeError) as exc:
        raise ValueError("footage.json has unusable text") from exc
    finally:
        trial.close()
    return payload


def replace_footage(conn, payload: dict, id_map: dict[str, str]) -> None:
    """Restore records for the restored films. A "not allowed" already here stays."""
    _ensure(conn)
    for row in payload["films"]:
        video_id = id_map.get(row["video_id"], row["video_id"])
        values = dict(row, video_id=video_id)
        current = conn.execute(
            "SELECT * FROM footage WHERE video_id IN (?, ?)", (row["video_id"], video_id)
        ).fetchall()
        for column in _PERMISSION_COLUMNS:
            if any(item[column] == "not_allowed" for item in current):
                values[column] = "not_allowed"
        conn.execute(
            f"INSERT OR REPLACE INTO footage ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
            [values[column] for column in COLUMNS],
        )


# Routes


def _film_id(video_id: str) -> str:
    if not is_safe_id(video_id):
        raise HTTPException(status_code=400, detail="Invalid video id")
    return video_id


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Request body must be JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Request body must be an object")
    return body


def register_footage_routes(app: FastAPI, resolve_store, require_access) -> None:
    @app.middleware("http")
    async def film_guard(request: Request, call_next):
        match = _STREAMS.match(request.url.path) if request.method == "GET" else None
        if match:
            try:
                require_access(request, "read")
                await run_in_threadpool(_check_stream, request, resolve_store(request), match[1], match[2])
            except HTTPException as exc:
                return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        return await call_next(request)

    @app.get("/api/footage")
    def get_footage(request: Request):
        require_access(request, "read")
        return {"films": list_footage(resolve_store(request), not _is_player(request))}

    @app.patch("/api/footage/{video_id}")
    async def patch_footage(video_id: str, request: Request):
        require_access(request, "admin")
        body = await _body(request)
        store = resolve_store(request)

        def save():
            try:
                update_record(store, _film_id(video_id), body)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return {"films": list_footage(store, True)}

        return await run_in_threadpool(save)

    @app.get("/api/footage/{video_id}/deletion-preview")
    def get_preview(video_id: str, request: Request, scope: str = "film"):
        require_access(request, "admin")
        try:
            return preview(resolve_store(request), _film_id(video_id), scope)
        except Unsafe as exc:
            raise HTTPException(status_code=409, detail=_UNSAFE_DETAIL) from exc

    @app.delete("/api/footage/{video_id}")
    async def delete_route(video_id: str, request: Request):
        require_access(request, "admin")
        body = await _body(request)
        if body.get("videoId") != _film_id(video_id):
            raise HTTPException(status_code=400, detail="Repeat the film id in the request body")
        scope, digest = body.get("scope"), body.get("digest")
        try:
            return await run_in_threadpool(delete_footage, resolve_store(request), video_id, scope, digest)
        except Unsafe as exc:
            raise HTTPException(status_code=409, detail=_UNSAFE_DETAIL) from exc

    @app.post("/api/footage/{video_id}/rebuild-playback")
    async def rebuild(video_id: str, request: Request):
        require_access(request, "admin")
        store = resolve_store(request)
        try:
            await run_in_threadpool(rebuild_playback, store, _film_id(video_id))
        except Unsafe as exc:
            raise HTTPException(status_code=409, detail=_UNSAFE_DETAIL) from exc
        return {"ok": True}

    @app.post("/api/footage/{video_id}/carry-restriction")
    async def carry(video_id: str, request: Request):
        require_access(request, "edit")
        previous = (await _body(request)).get("from")
        if not isinstance(previous, str):
            raise HTTPException(status_code=400, detail="from is required")
        carry_restriction(resolve_store(request), _film_id(video_id), _film_id(previous))
        return {"ok": True}


_UNSAFE_DETAIL = (
    "A file of this film is linked to a place outside its folder. Nothing was deleted. "
    "Remove the link by hand first."
)
