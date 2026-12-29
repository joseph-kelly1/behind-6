"""Validate a backup archive and restore it into one club store."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from server.footage import checked_footage, pending_deletions, replace_footage
from server.ids import is_safe_id, new_id
from server.positions import checked_positions, replace_positions
from server.proposals import checked_proposals, replace_proposals
from server.store import ConflictError, Store
from server.transfer_archive import (
    ArchiveError,
    extract_member,
    read_backup_zip,
    sha256_file,
)
from server.validate import validate_project
from server import vision_bridge

# Room below and above for the revisions that merging history adds.
MAX_REVISION = 2**62


def restore_backup(store: Store, archive_path: Path, revision: int) -> dict:
    current = store.get_project()
    if revision != current["revision"]:
        raise ConflictError(current["revision"])
    parsed = read_backup_zip(archive_path)
    incoming = parsed["project"]
    try:
        validate_project(incoming)
    except ValueError as exc:
        raise ArchiveError(str(exc)) from exc
    history = _validated_history(parsed["history"])
    films = parsed["media"].get("videos")
    if not isinstance(films, list):
        raise ArchiveError("media.json must list videos")
    proposals = parsed["proposals"]
    if proposals is not None:
        try:
            checked_proposals(proposals)
        except ValueError as exc:
            raise ArchiveError(str(exc)) from exc
    positions = parsed["positions"]
    if positions is not None:
        try:
            checked_positions(positions)
        except ValueError as exc:
            raise ArchiveError(str(exc)) from exc
    footage = parsed["footage"]
    if footage is not None:
        try:
            checked_footage(footage)
        except ValueError as exc:
            raise ArchiveError(str(exc)) from exc
    for film in films:
        _check_film(film)
    include_media = bool(parsed["manifest"].get("includeMedia"))
    staging = Path(tempfile.mkdtemp(prefix="behind6-restore-"))
    try:
        staged_media = _stage_media(archive_path, parsed, films, include_media, staging)
        id_map = _plan_ids(store, films, staged_media, include_media)
        restored = _remap_project(incoming, id_map)
        restored["revision"] = current["revision"]
        validate_project(restored)
        remapped_history = []
        for item in history:
            remapped_history.append(
                {
                    "revision": item["revision"],
                    "createdAt": item.get("createdAt"),
                    "summary": item.get("summary"),
                    "project": _remap_project(item["project"], id_map),
                }
            )
        _commit_media(store, staged_media, id_map, films)
        # Older backups have no suggestions, positions or footage records, so the ones already here stay.
        def also(conn, _saved):
            if proposals is not None:
                replace_proposals(conn, proposals)
            if positions is not None:
                replace_positions(conn, positions, id_map)
            if footage is not None:
                replace_footage(conn, footage, id_map)

        saved = store.put_project(restored, also=also)
        _merge_history(store, remapped_history, saved)
        return saved
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _check_film(film: object) -> None:
    """Refuse film details that would only fail after the film was copied."""
    if not isinstance(film, dict):
        raise ArchiveError("Each film reference must be an object")
    for key in ("sourceName", "playbackName"):
        name = film.get(key)
        if name and (not isinstance(name, str) or name in (".", "..") or "/" in name or "\\" in name):
            raise ArchiveError("Film file names must be plain names")
    times = film.get("times")
    numbers = [film.get("duration"), film.get("fps"), *(times if isinstance(times, list) else [])]
    if any(value is not None and not _finite(value) for value in numbers):
        raise ArchiveError("Film timing in media.json must be numbers")


def _finite(value: object) -> bool:
    return type(value) in (int, float) and -sys.float_info.max <= value <= sys.float_info.max


def _validated_history(payload: dict) -> list[dict]:
    revisions = payload.get("revisions")
    if not isinstance(revisions, list):
        raise ArchiveError("history.json must list revisions")
    cleaned = []
    for item in revisions:
        if not isinstance(item, dict) or not isinstance(item.get("project"), dict):
            raise ArchiveError("Each history row needs a project snapshot")
        try:
            validate_project(item["project"])
        except ValueError as exc:
            raise ArchiveError(str(exc)) from exc
        if type(item.get("revision")) is not int or not -MAX_REVISION < item["revision"] < MAX_REVISION:
            raise ArchiveError("History revision must be an integer")
        cleaned.append(item)
    return cleaned


def _stage_media(archive_path, parsed, films, include_media, staging: Path) -> dict:
    staged = {}
    if not include_media:
        return staged
    members = parsed["mediaMembers"]
    for film in films:
        if not isinstance(film, dict):
            raise ArchiveError("Each film reference must be an object")
        video_id = film.get("videoId")
        if not isinstance(video_id, str) or not is_safe_id(video_id):
            raise ArchiveError("Film videoId must be a safe id")
        source_name = film.get("sourceName") or "source.mp4"
        playback_name = film.get("playbackName") or "playback.mp4"
        source_member = f"media/{video_id}/{source_name}"
        playback_member = f"media/{video_id}/{playback_name}"
        folder = staging / video_id
        folder.mkdir(parents=True, exist_ok=True)
        source_path = folder / Path(source_name).name
        playback_path = folder / Path(playback_name).name
        if source_member not in members:
            if film.get("missing"):
                continue
            raise ArchiveError(f"Backup is missing media for {video_id}")
        extract_member(archive_path, source_member, source_path)
        expected = film.get("sourceSha256")
        if expected and sha256_file(source_path) != expected:
            raise ArchiveError(f"Media checksum mismatch for {video_id}")
        if playback_member in members:
            extract_member(archive_path, playback_member, playback_path)
            expected_play = film.get("playbackSha256")
            if expected_play and sha256_file(playback_path) != expected_play:
                raise ArchiveError(f"Playback checksum mismatch for {video_id}")
        else:
            info = vision_bridge.prepare(source_path, playback_path)
            film = dict(film)
            film["duration"] = info["duration"]
            film["fps"] = info["fps"]
            film["times"] = info["times"]
            film["playbackName"] = playback_path.name
        staged[video_id] = {
            "source": source_path,
            "playback": playback_path,
            "film": film,
        }
    return staged


def _plan_ids(store: Store, films: list, staged_media: dict, include_media: bool) -> dict[str, str]:
    mapping = {}
    for film in films:
        if not isinstance(film, dict):
            continue
        video_id = film.get("videoId")
        if not isinstance(video_id, str) or not video_id:
            continue
        if not is_safe_id(video_id):
            mapping[video_id] = new_id("vid")
            continue
        existing = store.get_media(video_id)
        source = store.source_path(video_id) if existing else None
        # An unfinished deletion still owns its folder.
        occupied = bool(existing and source and source.is_file()) or video_id in pending_deletions(store)
        if include_media and video_id in staged_media:
            if occupied:
                mapping[video_id] = new_id("vid")
            else:
                mapping[video_id] = video_id
            continue
        if occupied and source:
            local_hash = sha256_file(source)
            expected = film.get("sourceSha256")
            if expected and local_hash == expected:
                mapping[video_id] = video_id
            else:
                mapping[video_id] = new_id("vid")
        else:
            mapping[video_id] = video_id
    return mapping


def _remap_project(project: dict, id_map: dict[str, str]) -> dict:
    restored = json.loads(json.dumps(project))
    for set_obj in restored.get("sets") or []:
        video_id = set_obj.get("videoId")
        if isinstance(video_id, str) and video_id in id_map:
            set_obj["videoId"] = id_map[video_id]
    return restored


def _commit_media(store: Store, staged_media: dict, id_map: dict[str, str], films: list) -> None:
    films_by_id = {
        film.get("videoId"): film
        for film in films
        if isinstance(film, dict) and isinstance(film.get("videoId"), str)
    }
    for old_id, staged in staged_media.items():
        new_id_value = id_map.get(old_id, old_id)
        if not is_safe_id(new_id_value):
            raise ArchiveError("Mapped video id is not safe")
        folder = store.media_dir / new_id_value
        folder.mkdir(parents=True, exist_ok=True)
        film = staged["film"]
        source_name = Path(film.get("sourceName") or staged["source"].name).name
        playback_name = Path(film.get("playbackName") or staged["playback"].name).name
        source_dest = folder / source_name
        playback_dest = folder / playback_name
        shutil.copy2(staged["source"], source_dest)
        if staged["playback"].is_file():
            shutil.copy2(staged["playback"], playback_dest)
        else:
            vision_bridge.prepare(source_dest, playback_dest)
        times = film.get("times")
        duration = film.get("duration")
        fps = film.get("fps")
        if not isinstance(times, list) or duration is None or fps is None:
            info = vision_bridge.probe_timing(source_dest)
            times = info["times"]
            duration = info["duration"]
            fps = info["fps"]
        store._save_media(
            new_id_value,
            source_name,
            playback_name,
            {"duration": duration, "fps": fps, "times": times},
        )
        films_by_id.pop(old_id, None)


def _merge_history(store: Store, imported: list[dict], current: dict) -> None:
    restore_revision = current["revision"]
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT revision, created_at, summary, body FROM history"
        ).fetchall()
        occupied = {row["revision"] for row in rows}
        restore_row = next((row for row in rows if row["revision"] == restore_revision), None)
        if restore_row is None:
            store._insert_history(conn, current)
            occupied.add(restore_revision)

        pending = []
        for item in sorted(imported, key=lambda row: row["revision"]):
            if item["revision"] not in occupied:
                _insert_imported_history(conn, item, item["revision"])
                occupied.add(item["revision"])
            else:
                pending.append(item)
        if pending:
            start = min(occupied) - len(pending)
            for offset, item in enumerate(pending):
                table_revision = start + offset
                while table_revision in occupied:
                    table_revision -= 1
                _insert_imported_history(conn, item, table_revision)
                occupied.add(table_revision)


def _insert_imported_history(conn, item: dict, table_revision: int) -> None:
    project = dict(item["project"])
    created = item.get("createdAt")
    if not isinstance(created, str) or not created:
        created = _fresh_timestamp()
    summary = item.get("summary")
    if not isinstance(summary, str) or not summary:
        name = project.get("name") if isinstance(project.get("name"), str) else "project"
        summary = f"Saved {name}"
    conn.execute(
        """INSERT INTO history (revision, created_at, summary, body)
           VALUES (?, ?, ?, ?)""",
        (table_revision, created, summary, json.dumps(project)),
    )


def _fresh_timestamp() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
