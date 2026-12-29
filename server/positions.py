"""Player positions per rally: tracks read from film, manual entries and their routes.

The "positions" job reads film and saves plain tracks. Names are worked out on each request
from the saved project, so a lineup edit or a manual entry needs no film work.
See docs/POSITIONS.md.
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from statistics import median

from fastapi import FastAPI, HTTPException, Request

from scoring.rotations import walk_set
from server.ids import is_safe_id, new_id
from server.jobs import database
from server.tracking import _settings
from vision import models
from vision.people import People
from vision.placement import on_court
from vision.positions import (
    SERVE_WINDOW,
    Camera,
    expected_points,
    floor_matrix,
    frame_at,
    match_entries,
    name_rallies,
    track_rally,
)

SIDES = ("home", "away")
# Court metres a manual entry can name, with room around the court.
RANGE = {"x": (-3, 12), "y": (-5, 23)}
MAX_TIME = 10_000_000
OFF = "Player tracking is off. Turn on Player tracking under Local analysis switches."
NO_CALIBRATION = "No court calibration covers this set. Calibrate the court at or before a rally, then try again."
BEFORE_CALIBRATION = "No court calibration covers the start of this rally."
_TABLES = {
    "position_tracks": ("set_id", "rally_id", "video_id", "input_key", "body", "created_at"),
    "position_entries": ("id", "set_id", "rally_id", "video_id", "kind", "body", "created_by", "created_at"),
}


def ensure(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS position_tracks (
            set_id TEXT NOT NULL, rally_id TEXT NOT NULL, video_id TEXT NOT NULL, input_key TEXT NOT NULL,
            body TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (set_id, rally_id)
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS position_entries (
            id TEXT PRIMARY KEY, set_id TEXT NOT NULL, rally_id TEXT NOT NULL, video_id TEXT NOT NULL,
            kind TEXT NOT NULL, body TEXT NOT NULL, created_by TEXT, created_at TEXT NOT NULL
        )"""
    )


@contextmanager
def _db(store, write: bool = False):
    with database(store, write) as conn:
        ensure(conn)
        yield conn


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# Inputs from the saved project


def _set_of(project: dict, set_id) -> dict:
    found = next((item for item in project.get("sets") or [] if item.get("id") == set_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail="Unknown set")
    return found


def active_calibration(set_obj: dict, at: float) -> dict | None:
    """The same rule as activeCalibration in web/src/domain/calibration.ts."""
    active = None
    for item in set_obj.get("calibrations") or []:
        if not item.get("earlierFilm") and item["start"] <= at + 1e-6 and (active is None or item["start"] >= active["start"]):
            active = item
    return active


def rallies_of(set_obj: dict) -> list[dict]:
    """What tracking and naming need to know about each rally, from the saved set."""
    rows = {row["rallyId"]: row for row in walk_set(set_obj)["rows"]}
    found = []
    for number, rally in enumerate(set_obj.get("rallies") or [], 1):
        row = rows[rally["id"]]
        team = row["near"] if row["near"] in SIDES else "home"
        serve = next(
            (contact["time"] for contact in rally.get("contacts") or []
             if contact.get("skill") == "serve" and rally["start"] <= contact["time"] <= rally["end"]),
            rally["start"],
        )
        calibration = active_calibration(set_obj, rally["start"])
        key = None
        if calibration is not None:
            key = json.dumps([round(float(rally["start"]), 3), round(float(rally["end"]), 3), team,
                              calibration["id"], calibration.get("version"), models.VERSION])
        found.append({
            "id": rally["id"], "number": number, "start": rally["start"], "end": rally["end"], "serve": serve,
            "team": team, "serving": row["server"] == team, "calibration": calibration, "key": key,
            "positions": on_court(row[f"{team}Lineup"], row[f"{team}Rotation"]),
        })
    return found


# Stored tracks and entries


def saved_tracks(store, set_id: str) -> dict[str, dict]:
    with _db(store) as conn:
        rows = conn.execute("SELECT * FROM position_tracks WHERE set_id = ?", (set_id,)).fetchall()
    return {row["rally_id"]: {**dict(row), "tracks": json.loads(row["body"])["tracks"]} for row in rows}


def save_tracks(store, set_id: str, rally_id: str, video_id: str, key: str, tracks: list[dict]) -> None:
    with _db(store, write=True) as conn:
        conn.execute(
            # The film may have been deleted while this rally was read.
            """INSERT OR REPLACE INTO position_tracks (set_id, rally_id, video_id, input_key, body, created_at)
               SELECT ?, ?, ?, ?, ?, ? WHERE EXISTS (SELECT 1 FROM media WHERE video_id = ?)""",
            (set_id, rally_id, video_id, key, json.dumps({"tracks": tracks}, separators=(",", ":")), _now(), video_id),
        )


def saved_entries(store, set_id: str) -> list[dict]:
    with _db(store) as conn:
        rows = conn.execute("SELECT * FROM position_entries WHERE set_id = ? ORDER BY rowid", (set_id,)).fetchall()
    return [{**dict(row), **json.loads(row["body"])} for row in rows]


def film_counts(conn, video_id: str) -> dict:
    ensure(conn)
    return {
        name: conn.execute(f"SELECT COUNT(*) FROM {table} WHERE video_id = ?", (video_id,)).fetchone()[0]
        for name, table in (("trackedRallies", "position_tracks"), ("positionEntries", "position_entries"))
    }


def delete_film(conn, video_id: str) -> None:
    ensure(conn)
    for table in _TABLES:
        conn.execute(f"DELETE FROM {table} WHERE video_id = ?", (video_id,))


# The job


def _film(store, video_id):
    source = store.source_path(video_id) if video_id else None
    if source is None or not source.is_file():
        from server.footage import missing_message

        detail = missing_message(store, video_id) if video_id else "This set has no video. Import or relink film first."
        raise HTTPException(status_code=409, detail=detail)
    return source


def job_params(store, body: dict) -> dict:
    """Check everything that would stop a positions job before it is queued."""
    if not _settings(store)["playerTracking"]:
        raise HTTPException(status_code=409, detail=OFF)
    set_obj = _set_of(store.get_project(), body.get("setId"))
    _film(store, set_obj.get("videoId"))
    rallies = rallies_of(set_obj)
    if not rallies:
        raise HTTPException(status_code=409, detail="This set has no rallies. Cut rallies first.")
    if not any(rally["calibration"] for rally in rallies):
        raise HTTPException(status_code=409, detail=NO_CALIBRATION)
    if not models.installed():
        raise HTTPException(status_code=409, detail=models.MISSING)
    return {"setId": set_obj["id"], "videoId": set_obj["videoId"]}


def run_job(store, params: dict, progress) -> dict:
    """Read film for each rally with no current result. Each rally is saved as it finishes."""
    if not _settings(store)["playerTracking"]:
        raise HTTPException(status_code=409, detail=OFF)
    set_id, video_id = params["setId"], params["videoId"]
    set_obj = _set_of(store.get_project(), set_id)
    if set_obj.get("videoId") != video_id:
        raise HTTPException(status_code=409, detail="The set's film changed. Start tracking again.")
    film = _film(store, video_id)
    rallies = rallies_of(set_obj)
    saved = saved_tracks(store, set_id)
    stale = [
        rally for rally in rallies
        if rally["key"] and (saved.get(rally["id"], {}).get("video_id"), saved.get(rally["id"], {}).get("input_key"))
        != (video_id, rally["key"])
    ]
    skipped = [{"rallyId": rally["id"], "reason": BEFORE_CALIBRATION} for rally in rallies if not rally["key"]]
    people = People() if stale else None
    cameras: dict[tuple, Camera] = {}
    for index, rally in enumerate(stale):
        progress(index / len(stale))
        calibration = rally["calibration"]
        key = (calibration["id"], calibration.get("version"))
        if key not in cameras:
            cameras[key] = Camera(frame_at(film, calibration["start"]))
        found = track_rally(
            film, rally["start"], rally["end"], floor_matrix(calibration), cameras[key], people, True,
            lambda fraction: progress((index + fraction) / len(stale)),
        )
        save_tracks(store, set_id, rally["id"], video_id, rally["key"], found["tracks"])
    return {"tracked": len(stale), "kept": len(rallies) - len(stale) - len(skipped), "skipped": skipped}


# Names


def _named(store, set_id: str) -> tuple[dict, list[dict], dict, dict]:
    """The set, its rallies, the usable tracks of each and the entries matched to them."""
    project = store.get_project()
    set_obj = _set_of(project, set_id)
    video_id = set_obj.get("videoId")
    rallies = rallies_of(set_obj)
    saved = {key: row for key, row in saved_tracks(store, set_id).items() if row["video_id"] == video_id}
    entries = [entry for entry in saved_entries(store, set_id) if entry["video_id"] == video_id]
    read_numbers = _settings(store)["jerseyReading"]
    matched: dict[str, dict] = {}
    groups: dict[str, list] = {}
    for rally in rallies:
        row = saved.get(rally["id"])
        if row is None or rally["key"] is None:
            continue
        tracks = row["tracks"] if read_numbers else [{**track, "votes": {}} for track in row["tracks"]]
        own = [entry for entry in entries if entry["rally_id"] == rally["id"]]
        names = [entry for entry in own if entry["kind"] == "name"]
        # Track id to the entries that name it.
        applied: dict[int, list[str]] = {}
        for entry in names:
            for track_id in match_entries(tracks, [entry]):
                applied.setdefault(track_id, []).append(entry["id"])
        matched[rally["id"]] = {
            "tracks": tracks,
            "current": row["input_key"] == rally["key"],
            "applied": applied,
            "spots": {entry["playerId"]: entry for entry in own if entry["kind"] == "spot"},
        }
        groups.setdefault(rally["team"], []).append({
            "id": rally["id"], "tracks": tracks, "serve": rally["serve"], "positions": rally["positions"],
            "serving": rally["serving"], "near": True, "entered": match_entries(tracks, names),
        })
    results: dict[str, dict] = {}
    for team, group in groups.items():
        numbers = {player["id"]: player["number"].strip() or None for player in project[team]["players"]}
        results.update(name_rallies(group, numbers))
        for item in group:
            matched[item["id"]]["names"] = results[item["id"]]["names"]
            matched[item["id"]]["entered"] = item["entered"]
    return set_obj, rallies, matched, entries


def _point(x: float, y: float) -> dict:
    return {"x": round(x, 2), "y": round(y, 2)}


def _serve_samples(track: dict, serve: float) -> list:
    at = [sample for sample in track["samples"] if SERVE_WINDOW[0] <= sample[0] - serve <= SERVE_WINDOW[1]]
    return at if len(at) >= 2 else []


def _anchor(track: dict, samples: list, serve: float) -> dict:
    """A sample of the track, for naming it later."""
    sample = min(samples, key=lambda item: abs(item[0] - serve)) if samples else track["samples"][len(track["samples"]) // 2]
    return {"time": sample[0], "x": sample[1], "y": sample[2]}


def _path(tracks: list[dict]) -> list:
    return sorted(sample for track in tracks for sample in track["samples"])


def _rally_reply(rally: dict, found: dict | None, paths: bool) -> dict:
    reply = {
        "rallyId": rally["id"], "number": rally["number"], "start": rally["start"], "end": rally["end"],
        "serve": rally["serve"], "team": rally["team"], "serving": rally["serving"],
        "status": "missing", "reason": None, "players": [], "others": [],
    }
    if rally["key"] is None:
        return {**reply, "status": "skipped", "reason": BEFORE_CALIBRATION}
    if found is None:
        return reply
    reply["status"] = "ready" if found["current"] else "outOfDate"
    names, applied = found["names"], found["applied"]
    usual = expected_points(rally["positions"])
    for position, player in sorted(rally["positions"].items()):
        tracks = [track for track in found["tracks"] if names.get(track["id"], {}).get("playerId") == player]
        serving = [(track, _serve_samples(track, rally["serve"])) for track in tracks]
        track, samples = next((item for item in serving if item[1]), (tracks[0] if tracks else None, []))
        spot = found["spots"].get(player)
        entry_ids = [entry_id for item in tracks for entry_id in applied.get(item["id"], [])]
        at = None
        if samples:
            at = _point(median(item[1] for item in samples), median(item[2] for item in samples))
        elif spot:
            at = _point(spot["x"], spot["y"])
            entry_ids.append(spot["id"])
        if track is not None:
            source, clear = names[track["id"]]["source"], names[track["id"]]["clear"]
        else:
            source, clear = ("entered", True) if spot else ("expected", False)
        item = {
            "playerId": player, "position": position, "source": source, "clear": clear, "at": at,
            "usual": _point(*usual[player]), "seenAtServe": bool(samples),
            "anchor": _anchor(track, samples, rally["serve"]) if track else None, "entryIds": entry_ids,
        }
        if paths:
            item["path"] = _path(tracks)
        reply["players"].append(item)
    on_court_players = set(rally["positions"].values())
    for track in found["tracks"]:
        if names.get(track["id"], {}).get("playerId") in on_court_players:
            continue
        item = {
            "trackId": track["id"], "anchor": _anchor(track, _serve_samples(track, rally["serve"]), rally["serve"]),
            "notPlayer": track["id"] in found["entered"] and found["entered"][track["id"]] is None,
            "entryIds": applied.get(track["id"], []),
        }
        if paths:
            item["path"] = _path([track])
        reply["others"].append(item)
    return reply


def positions_of(store, set_id: str) -> dict:
    set_obj, rallies, matched, _ = _named(store, set_id)
    return {
        "setId": set_id, "videoId": set_obj.get("videoId"),
        "rallies": [_rally_reply(rally, matched.get(rally["id"]), False) for rally in rallies],
    }


def rally_positions(store, set_id: str, rally_id: str) -> dict:
    _, rallies, matched, _ = _named(store, set_id)
    rally = next((item for item in rallies if item["id"] == rally_id), None)
    if rally is None:
        raise HTTPException(status_code=404, detail="Unknown rally")
    return _rally_reply(rally, matched.get(rally_id), True)


# Manual entries


def _number(body: dict, key: str, low: float, high: float) -> float:
    value = body.get(key)
    # The comparison also refuses NaN, infinity and integers too large for a float.
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise HTTPException(status_code=400, detail=f"{key} must be a number from {low:g} to {high:g}")
    return float(value)


def _overlaps(a: dict, b: dict) -> bool:
    return a["samples"][0][0] <= b["samples"][-1][0] and b["samples"][0][0] <= a["samples"][-1][0]


def put_entry(store, body: dict, actor: str) -> dict:
    """Save a manual name or spot. It replaces the one it corrects."""
    set_id, rally_id, kind = body.get("setId"), body.get("rallyId"), body.get("kind")
    for label, value in (("setId", set_id), ("rallyId", rally_id)):
        if not isinstance(value, str) or not is_safe_id(value):
            raise HTTPException(status_code=400, detail=f"Invalid {label}")
    if kind not in ("name", "spot"):
        raise HTTPException(status_code=400, detail="kind must be name or spot")
    set_obj = _set_of(store.get_project(), set_id)
    rally = next((item for item in rallies_of(set_obj) if item["id"] == rally_id), None)
    if rally is None:
        raise HTTPException(status_code=404, detail="Unknown rally")
    video_id = set_obj.get("videoId")
    _film(store, video_id)
    if "playerId" not in body:
        raise HTTPException(status_code=400, detail="playerId is required")
    player = body["playerId"]
    if not (player is None and kind == "name") and (
        not isinstance(player, str) or player not in rally["positions"].values()
    ):
        raise HTTPException(status_code=400, detail="Choose a player who is on court in this rally")
    entry = {"playerId": player, "x": _number(body, "x", *RANGE["x"]), "y": _number(body, "y", *RANGE["y"])}
    if kind == "name":
        entry["time"] = _number(body, "time", 0, MAX_TIME)
    row = saved_tracks(store, set_id).get(rally_id)
    tracks = row["tracks"] if row and row["video_id"] == video_id else []
    by_id = {track["id"]: track for track in tracks}
    named = next(iter(match_entries(tracks, [entry])), None) if kind == "name" else None
    if kind == "name" and named is None:
        raise HTTPException(status_code=400, detail="No tracked person is at that place and time. Reload and try again.")
    entry_id = new_id("pos")
    created = _now()
    with _db(store, write=True) as conn:
        rows = conn.execute(
            "SELECT id, body FROM position_entries WHERE set_id = ? AND rally_id = ? AND video_id = ? AND kind = ?",
            (set_id, rally_id, video_id, kind),
        ).fetchall()
        for old in rows:
            value = json.loads(old["body"])
            if kind == "spot":
                replaced = value["playerId"] == player
            else:
                track = next(iter(match_entries(tracks, [value])), None)
                # One person cannot be in two places, so an overlapping track loses the same name.
                replaced = track == named or (
                    track is not None and player is not None and value["playerId"] == player
                    and _overlaps(by_id[track], by_id[named])
                )
            if replaced:
                conn.execute("DELETE FROM position_entries WHERE id = ?", (old["id"],))
        conn.execute(
            f"INSERT INTO position_entries ({', '.join(_TABLES['position_entries'])}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (entry_id, set_id, rally_id, video_id, kind, json.dumps(entry), actor, created),
        )
    return {"id": entry_id, "kind": kind, "createdBy": actor, "createdAt": created, **entry}


def delete_entry(store, entry_id: str) -> None:
    if not is_safe_id(entry_id):
        raise HTTPException(status_code=400, detail="Invalid entry id")
    with _db(store, write=True) as conn:
        if not conn.execute("DELETE FROM position_entries WHERE id = ?", (entry_id,)).rowcount:
            raise HTTPException(status_code=404, detail="Unknown entry")


# Backup


def export_positions(store) -> dict:
    with _db(store) as conn:
        return {table: [dict(row) for row in conn.execute(f"SELECT * FROM {table}")] for table in _TABLES}


def _finite(value) -> bool:
    return type(value) in (int, float) and -1e12 <= value <= 1e12


def _body_ok(table: str, row: dict) -> bool:
    body = json.loads(row["body"])
    if table == "position_entries":
        return (
            row["kind"] in ("name", "spot")
            and _finite(body["x"]) and _finite(body["y"]) and isinstance(body["playerId"], (str, type(None)))
            and (row["kind"] == "spot" or _finite(body["time"]))
        )
    return all(
        type(track["id"]) is int
        and len(track["samples"]) > 0
        and all(len(sample) == 7 and all(map(_finite, sample)) for sample in track["samples"])
        and all(_finite(weight) for weight in track["votes"].values())
        and all(map(_finite, track["clothes"]))
        for track in body["tracks"]
    )


def checked_positions(payload: dict) -> dict:
    """Reject a backup table that cannot be restored, before anything is written."""
    for table, columns in _TABLES.items():
        rows = payload.get(table)
        if not isinstance(rows, list):
            raise ValueError(f"positions.json must list {table}")
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(columns) or not all(
                isinstance(value, str) or (key == "created_by" and value is None) for key, value in row.items()
            ):
                raise ValueError(f"positions.json has a bad row in {table}")
            try:
                usable = _body_ok(table, row)
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"positions.json has a bad row in {table}") from exc
            if not usable:
                raise ValueError(f"positions.json has a bad row in {table}")
    # A trial insert finds repeated ids and text the database cannot hold.
    trial = sqlite3.connect(":memory:")
    try:
        replace_positions(trial, payload, {})
    except (sqlite3.Error, UnicodeError) as exc:
        raise ValueError("positions.json has repeated or unusable rows") from exc
    finally:
        trial.close()
    return payload


def replace_positions(conn, payload: dict, id_map: dict[str, str]) -> None:
    ensure(conn)
    for table, columns in _TABLES.items():
        conn.execute(f"DELETE FROM {table}")
        conn.executemany(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
            [tuple(id_map.get(row[name], row[name]) if name == "video_id" else row[name] for name in columns)
             for row in payload[table]],
        )


# Routes


def register_positions_routes(app: FastAPI, resolve_store, require_access) -> None:
    @app.get("/api/positions")
    def get_positions(request: Request, setId: str):
        require_access(request, "review")
        return positions_of(resolve_store(request), setId)

    @app.get("/api/positions/rally")
    def get_rally_positions(request: Request, setId: str, rallyId: str):
        require_access(request, "review")
        return rally_positions(resolve_store(request), setId, rallyId)

    @app.put("/api/positions/entries")
    async def put_position_entry(request: Request):
        require_access(request, "review")
        try:
            body = await request.json()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Request body must be valid JSON") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Request body must be an object")
        session = (getattr(request.state, "club", None) or {}).get("session")
        return put_entry(resolve_store(request), body, session["name"] if session else "local reviewer")

    @app.delete("/api/positions/entries/{entry_id}")
    def delete_position_entry(entry_id: str, request: Request):
        require_access(request, "review")
        delete_entry(resolve_store(request), entry_id)
        return {"ok": True}
