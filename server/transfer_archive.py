"""Build and inspect versioned Behind 6 backup archives."""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from scoring.match_stats import match_stats
from server.footage import export_footage
from server.ids import is_safe_id
from server.positions import export_positions
from server.proposals import export_proposals
from server.transfer_csv import build_export_csv

BACKUP_VERSION = 1
ROOT_PREFIX = "behind6-backup/"
MAX_MEMBERS = 4000
MAX_JSON_BYTES = 32 * 1024 * 1024
MAX_MEMBER_BYTES = 8 * 1024 * 1024 * 1024
MAX_TOTAL_BYTES = 16 * 1024 * 1024 * 1024
MAX_RATIO = 200
CHUNK = 1024 * 1024

ALLOWED_JSON = {
    "manifest.json",
    "project.json",
    "history.json",
    "media.json",
    "proposals.json",
    "positions.json",
    "footage.json",
    "reports/match.json",
    "reports/export.csv",
}


class ArchiveError(ValueError):
    """Raised when a backup archive is missing, corrupt or unsafe."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def collect_film_refs(store, project: dict) -> list[dict]:
    refs = []
    seen = set()
    for set_obj in project.get("sets") or []:
        video_id = set_obj.get("videoId")
        if not isinstance(video_id, str) or not video_id or video_id in seen:
            continue
        seen.add(video_id)
        refs.append(_film_ref(store, video_id))
    return refs


def write_backup_zip(path: Path, store, include_media: bool) -> dict:
    project = store.get_project()
    history = _history_payload(store)
    films = collect_film_refs(store, project)
    match_report = {
        "stats": match_stats(project),
        "projectRevision": project.get("revision"),
    }
    export_csv = build_export_csv(project)
    files: dict[str, bytes | Path] = {
        "project.json": _json_bytes(project),
        "history.json": _json_bytes(history),
        "media.json": _json_bytes({"videos": films, "includeMedia": include_media}),
        "reports/match.json": _json_bytes(match_report),
        "reports/export.csv": export_csv.encode("utf-8"),
        "proposals.json": _json_bytes(export_proposals(store)),
        "positions.json": _json_bytes(export_positions(store)),
        "footage.json": _json_bytes(export_footage(store, [film["videoId"] for film in films])),
    }
    media_members = []
    if include_media:
        for film in films:
            video_id = film["videoId"]
            if not is_safe_id(video_id):
                continue
            source = store.source_path(video_id)
            playback = store.playback_path(video_id)
            if source is not None and source.is_file():
                member = f"media/{video_id}/{source.name}"
                files[member] = source
                media_members.append(member)
            if playback is not None and playback.is_file():
                member = f"media/{video_id}/{playback.name}"
                files[member] = playback
                media_members.append(member)
    checksums = {}
    for name, payload in files.items():
        if isinstance(payload, Path):
            checksums[name] = sha256_file(payload)
        else:
            checksums[name] = sha256_bytes(payload)
    created = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    manifest = {
        "format": "behind6-backup",
        "version": BACKUP_VERSION,
        "createdAt": created,
        "includeMedia": include_media,
        "projectRevision": project.get("revision"),
        "checksums": checksums,
        "excluded": ["accounts", "credentials", "sessions", "membership", "policy"],
    }
    files["manifest.json"] = _json_bytes(manifest)
    checksums["manifest.json"] = sha256_bytes(files["manifest.json"])
    manifest["checksums"] = checksums
    files["manifest.json"] = _json_bytes(manifest)

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in files.items():
            member = ROOT_PREFIX + name
            if isinstance(payload, Path):
                archive.write(payload, member)
            else:
                archive.writestr(member, payload)
    return manifest


def read_backup_zip(path: Path) -> dict:
    if not zipfile.is_zipfile(path):
        raise ArchiveError("Backup file is not a ZIP archive")
    with zipfile.ZipFile(path, "r") as archive:
        members = _safe_members(archive)
        manifest = _read_json(archive, members, "manifest.json")
        _validate_manifest(manifest)
        project = _read_json(archive, members, "project.json")
        history = _read_json(archive, members, "history.json")
        media = _read_json(archive, members, "media.json")
        proposals = _read_json(archive, members, "proposals.json") if "proposals.json" in members else None
        positions = _read_json(archive, members, "positions.json") if "positions.json" in members else None
        footage = _read_json(archive, members, "footage.json") if "footage.json" in members else None
        _verify_checksums(archive, members, manifest)
        files = {}
        for name in members:
            if name.startswith("media/"):
                files[name] = members[name]
        return {
            "manifest": manifest,
            "project": project,
            "history": history,
            "media": media,
            "proposals": proposals,
            "positions": positions,
            "footage": footage,
            "members": members,
            "mediaMembers": files,
        }


def extract_member(archive_path: Path, member: str, dest: Path) -> None:
    with zipfile.ZipFile(archive_path, "r") as archive:
        members = _safe_members(archive)
        if member not in members:
            raise ArchiveError(f"Missing archive member {member}")
        info = members[member]
        dest.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(info, "r") as source, dest.open("wb") as target:
            written = 0
            while True:
                chunk = source.read(CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > MAX_MEMBER_BYTES:
                    raise ArchiveError("Archive member is too large")
                target.write(chunk)


def _film_ref(store, video_id: str) -> dict:
    media = store.get_media(video_id) if is_safe_id(video_id) else None
    source = store.source_path(video_id) if media else None
    playback = store.playback_path(video_id) if media else None
    source_ok = bool(source and source.is_file())
    playback_ok = bool(playback and playback.is_file())
    return {
        "videoId": video_id,
        "sourceName": None if not media else media.get("source_name"),
        "playbackName": None if not media else media.get("playback_name"),
        "duration": None if not media else media.get("duration"),
        "fps": None if not media else media.get("fps"),
        "times": None if not media else media.get("times"),
        "sourcePresent": source_ok,
        "playbackPresent": playback_ok,
        "sourceSha256": sha256_file(source) if source_ok else None,
        "playbackSha256": sha256_file(playback) if playback_ok else None,
        "missing": not source_ok,
    }


def _history_payload(store) -> dict:
    revisions = []
    for item in store.list_history():
        snapshot = store.get_history(item["revision"])
        if snapshot is None:
            continue
        revisions.append(
            {
                "revision": item["revision"],
                "createdAt": item.get("createdAt"),
                "summary": item.get("summary"),
                "project": snapshot,
            }
        )
    return {"revisions": revisions}


def _json_bytes(payload: object) -> bytes:
    return json.dumps(payload, indent=2, ensure_ascii=True).encode("utf-8")


def _safe_members(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    infos = archive.infolist()
    if len(infos) > MAX_MEMBERS:
        raise ArchiveError("Archive has too many files")
    members: dict[str, zipfile.ZipInfo] = {}
    total = 0
    for info in infos:
        name = info.filename.replace("\\", "/")
        if name.endswith("/"):
            continue
        if info.flag_bits & 0x1:
            raise ArchiveError("Encrypted archives are not supported")
        if name.startswith("/") or name.startswith("../") or "/../" in f"/{name}/":
            raise ArchiveError("Archive path is not safe")
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise ArchiveError("Archive path is not safe")
        relative = name[len(ROOT_PREFIX) :] if name.startswith(ROOT_PREFIX) else name
        if relative.startswith("/") or ".." in Path(relative).parts:
            raise ArchiveError("Archive path is not safe")
        if not _allowed_member(relative):
            raise ArchiveError(f"Unexpected archive member {relative}")
        if info.file_size > MAX_MEMBER_BYTES:
            raise ArchiveError("Archive member is too large")
        if info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_RATIO:
            if info.file_size > 1024 * 1024:
                raise ArchiveError("Archive compression ratio is unsafe")
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise ArchiveError("Archive is too large")
        members[relative] = info
    required = {"manifest.json", "project.json", "history.json", "media.json"}
    missing = [name for name in required if name not in members]
    if missing:
        raise ArchiveError("Backup is missing " + ", ".join(missing))
    return members


def _allowed_member(name: str) -> bool:
    if name in ALLOWED_JSON:
        return True
    parts = Path(name).parts
    if len(parts) == 3 and parts[0] == "media" and is_safe_id(parts[1]):
        filename = parts[2]
        if filename in {".", ".."} or "/" in filename or "\\" in filename:
            return False
        return bool(filename) and not filename.startswith(".")
    return False


def _read_json(archive: zipfile.ZipFile, members: dict, name: str) -> dict:
    info = members[name]
    if info.file_size > MAX_JSON_BYTES:
        raise ArchiveError(f"{name} is too large")
    try:
        raw = archive.read(info)
        payload = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise ArchiveError(f"Could not read {name}") from exc
    if not isinstance(payload, dict):
        raise ArchiveError(f"{name} must be an object")
    return payload


def _validate_manifest(manifest: dict) -> None:
    if manifest.get("format") != "behind6-backup":
        raise ArchiveError("Unknown backup format")
    if manifest.get("version") != BACKUP_VERSION:
        raise ArchiveError("Unsupported backup version")
    checksums = manifest.get("checksums")
    if not isinstance(checksums, dict) or not checksums:
        raise ArchiveError("Backup checksums are missing")


def _verify_checksums(archive: zipfile.ZipFile, members: dict, manifest: dict) -> None:
    checksums = manifest["checksums"]
    for name, expected in checksums.items():
        if name == "manifest.json":
            continue
        if name not in members:
            raise ArchiveError(f"Checksum listed for missing file {name}")
        if not isinstance(expected, str) or len(expected) != 64:
            raise ArchiveError(f"Invalid checksum for {name}")
        digest = hashlib.sha256()
        with archive.open(members[name], "r") as handle:
            while True:
                chunk = handle.read(CHUNK)
                if not chunk:
                    break
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ArchiveError(f"Checksum mismatch for {name}")
    for name in members:
        if name == "manifest.json":
            continue
        if name not in checksums:
            raise ArchiveError(f"Missing checksum for {name}")
