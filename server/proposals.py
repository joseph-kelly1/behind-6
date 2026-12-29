"""Stored contact suggestions that a reviewer accepts, edits or rejects.

Proposals live in their own tables. Only an accepted or edited decision writes a
contact into the project, in the same transaction as the decision.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from statistics import median

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from server.ids import new_id
from server.store import ConflictError
from server.tracking import _settings
from server.validate import SIDES, SKILLS
from vision.tracking import analyze, normalize_fixture

MODEL = "local-tracking-baseline"
MODEL_VERSION = "1"
# Suggestions closer than this describe the same contact.
SAME_EVENT_SECONDS = 0.25
# A tagged contact this close to a suggestion of the same skill counts as covered.
COVERED_SECONDS = 0.5
PRECISION_TARGET = 0.9
MIN_REVIEWED = 20
NO_RALLY = "This time falls in no rally. Cut or trim a rally around it, or change the time, then accept."

_JSON_COLUMNS = ("proposed", "evidence", "final", "previous")
_TABLES = {
    "proposals": (
        "id", "set_id", "rally_id", "kind", "model", "model_version", "input_digest", "event_id", "camera",
        "proposed", "confidence", "evidence", "status", "decided_by", "decided_at", "decision_seq", "final",
        "seconds", "contact_id", "previous", "created_at",
    ),
    "proposal_runs": ("set_id", "input_digest", "model", "model_version", "camera", "start", "end", "created_at"),
}


class Refused(Exception):
    """A decision that cannot apply to the current match."""


def _ensure(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS proposals (
            id TEXT PRIMARY KEY, set_id TEXT NOT NULL, rally_id TEXT, kind TEXT NOT NULL,
            model TEXT NOT NULL, model_version TEXT NOT NULL, input_digest TEXT NOT NULL,
            event_id TEXT NOT NULL, camera TEXT NOT NULL, proposed TEXT NOT NULL, confidence REAL NOT NULL,
            evidence TEXT NOT NULL, status TEXT NOT NULL, decided_by TEXT, decided_at TEXT,
            decision_seq INTEGER, final TEXT, seconds REAL, contact_id TEXT, previous TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (set_id, input_digest, model, model_version, event_id)
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS proposal_runs (
            set_id TEXT NOT NULL, input_digest TEXT NOT NULL, model TEXT NOT NULL, model_version TEXT NOT NULL,
            camera TEXT NOT NULL, start REAL NOT NULL, "end" REAL NOT NULL, created_at TEXT NOT NULL,
            UNIQUE (set_id, input_digest, model, model_version)
        )"""
    )


def _connect(store):
    conn = store.connect()
    _ensure(conn)
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _decode(row) -> dict:
    item = dict(row)
    for key in _JSON_COLUMNS:
        item[key] = json.loads(item[key]) if item[key] else None
    return item


def _rows(store, table: str = "proposals", set_id: str | None = None) -> list[dict]:
    where, args = ("", ()) if set_id is None else (" WHERE set_id = ?", (set_id,))
    with _connect(store) as conn:
        rows = conn.execute(f"SELECT * FROM {table}{where} ORDER BY created_at, rowid", args).fetchall()
    return [_decode(row) if table == "proposals" else dict(row) for row in rows]


def _find_set(project: dict, set_id: object) -> dict:
    for item in project.get("sets") or []:
        if item.get("id") == set_id:
            return item
    raise HTTPException(status_code=404, detail="Unknown set")


def _rally_at(set_obj: dict, time: float) -> dict | None:
    rallies = set_obj.get("rallies") or []
    for rally in rallies:
        if rally["start"] <= time < rally["end"]:
            return rally
    return next((rally for rally in rallies if rally["end"] == time), None)


def _one_of(value: object, allowed: set) -> bool:
    return isinstance(value, str) and value in allowed


def _number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= sys.float_info.max:
        raise HTTPException(status_code=400, detail=f"{label} must be a number of zero or more")
    return float(value)


def save_evaluation(store, body: dict) -> dict:
    switches = _settings(store)
    if not (switches["playerTracking"] and switches["skillSuggestions"]):
        raise HTTPException(status_code=409, detail="Turn on player tracking and skill suggestions before saving suggestions")
    project = store.get_project()
    set_obj = _find_set(project, body.get("setId"))
    side = body.get("side")
    if side is not None and not _one_of(side, SIDES):
        raise HTTPException(status_code=400, detail="side must be home or away")
    offset = _number(body.get("offset", 0), "offset")
    camera = body.get("camera", "")
    if not isinstance(camera, str) or len(camera) > 60:
        raise HTTPException(status_code=400, detail="camera must be a label of up to 60 characters")
    camera = camera.strip() or "unlabeled"
    try:
        result = analyze(body.get("fixture"), switches)
        fixture = normalize_fixture(body.get("fixture"))
    except (AttributeError, TypeError, ValueError, KeyError, OverflowError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    for frame in fixture["frames"]:
        for detection in frame["detections"]:
            detection.pop("truthPlayerId", None)
    digest = _digest({
        "frames": fixture["frames"], "events": fixture["events"], "lineup": fixture["lineup"],
        "offset": offset, "side": side, "jerseyReading": switches["jerseyReading"],
    })
    rosters = {team: {player["id"] for player in project[team]["players"]} for team in SIDES}
    tracks = {track["id"]: track for track in result["tracks"]}
    events = {event["id"]: event for event in fixture["events"]}
    created = _now()
    saved = existing = decided = 0
    times = [frame["time"] + offset for frame in fixture["frames"]]
    times += [event["time"] + offset for event in fixture["events"] if event.get("time") is not None]
    with _connect(store) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            'INSERT OR IGNORE INTO proposal_runs (set_id, input_digest, model, model_version, camera, start, "end", created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (set_obj["id"], digest, MODEL, MODEL_VERSION, camera, min(times), max(times), created),
        )
        prior = [_decode(row) for row in conn.execute("SELECT * FROM proposals WHERE set_id = ?", (set_obj["id"],))]
        for suggestion in result["suggestions"]:
            if suggestion.get("time") is None:
                continue
            time = float(suggestion["time"]) + offset
            event_id = suggestion["eventId"]
            key = (digest, MODEL, MODEL_VERSION, event_id)
            if any((p["input_digest"], p["model"], p["model_version"], p["event_id"]) == key for p in prior):
                existing += 1
                continue
            if any(
                value and value["skill"] == suggestion["skill"] and abs(value["time"] - time) <= SAME_EVENT_SECONDS
                for p in prior if p["status"] != "open" for value in (p["proposed"], p["final"])
            ):
                decided += 1
                continue
            player_id = suggestion["playerId"]
            found = [team for team in ("home", "away") if player_id in rosters[team]]
            team = side or (found[0] if len(found) == 1 else None)
            if player_id not in rosters.get(team, set()):
                player_id = None
            track = tracks[suggestion["trackId"]]
            rally = _rally_at(set_obj, time)
            evidence = {
                "cue": events[event_id].get("cue"), "trackId": track["id"], "jersey": track["jersey"],
                "jerseyEvidence": track["jerseyEvidence"], "suggestedPlayerId": suggestion["playerId"],
            }
            conn.execute(
                """INSERT INTO proposals (id, set_id, rally_id, kind, model, model_version, input_digest, event_id,
                   camera, proposed, confidence, evidence, status, created_at)
                   VALUES (?, ?, ?, 'contact', ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)""",
                (new_id("sug"), set_obj["id"], rally["id"] if rally else None, MODEL, MODEL_VERSION, digest, event_id,
                 camera, json.dumps({"time": time, "skill": suggestion["skill"], "team": team, "playerId": player_id}),
                 suggestion["confidence"], json.dumps(evidence), created),
            )
            saved += 1
    return {"saved": saved, "alreadySaved": existing, "alreadyDecided": decided}


def _contradicts(proposed: dict, contact: dict) -> bool:
    if contact["skill"] != proposed["skill"]:
        return True
    if proposed["team"] and contact["team"] != proposed["team"]:
        return True
    return bool(proposed["playerId"] and contact["playerId"] and contact["playerId"] != proposed["playerId"])


def _disagreements(item: dict, others: list[dict], set_obj: dict) -> list[dict]:
    proposed = item["proposed"]
    found = []
    if len(item["evidence"].get("jerseyEvidence") or {}) > 1:
        found.append({"kind": "jersey", "text": "The jersey readings on this player disagree."})
    if any(
        other["id"] != item["id"] and other["status"] != "rejected"
        and abs(other["proposed"]["time"] - proposed["time"]) <= SAME_EVENT_SECONDS
        and other["proposed"] != proposed
        for other in others
    ):
        found.append({"kind": "competing", "text": "Another suggestion describes this contact differently."})
    if any(
        contact.get("proposalId") != item["id"] and abs(contact["time"] - proposed["time"]) <= SAME_EVENT_SECONDS
        and _contradicts(proposed, contact)
        for rally in set_obj.get("rallies") or [] for contact in rally["contacts"]
    ):
        found.append({"kind": "contact", "text": "A tagged contact at this time says something else."})
    return found


def list_proposals(store, set_id: str | None, status: str | None, skill: str | None) -> dict:
    project = store.get_project()
    sets = {item["id"]: item for item in project.get("sets") or []}
    rows = _rows(store, set_id=set_id)
    result = []
    for item in rows:
        if (status and item["status"] != status) or (skill and item["proposed"]["skill"] != skill):
            continue
        set_obj = sets.get(item["set_id"], {"rallies": []})
        value = item["final"] or item["proposed"]
        rally = _rally_at(set_obj, value["time"])
        contacts = {contact["id"] for r in set_obj["rallies"] for contact in r["contacts"]}
        result.append({
            "id": item["id"], "setId": item["set_id"], "kind": item["kind"], "model": item["model"],
            "modelVersion": item["model_version"], "inputDigest": item["input_digest"], "camera": item["camera"],
            "proposed": item["proposed"], "confidence": item["confidence"], "evidence": item["evidence"],
            "status": item["status"], "decidedBy": item["decided_by"], "decidedAt": item["decided_at"],
            "final": item["final"], "createdAt": item["created_at"],
            "rallyId": rally["id"] if rally else None,
            "note": None if rally or item["status"] != "open" else NO_RALLY,
            "disagreements": _disagreements(item, [o for o in rows if o["set_id"] == item["set_id"]], set_obj),
            "contactMissing": bool(item["contact_id"]) and item["contact_id"] not in contacts,
        })
    result.sort(key=lambda p: (p["status"] != "open", not p["disagreements"], p["confidence"], p["proposed"]["time"]))
    decided = [item for item in rows if item["decision_seq"] is not None]
    last = max(decided, key=lambda item: item["decision_seq"])["id"] if decided else None
    return {"proposals": result, "lastDecisionId": last}


def _final_values(project: dict, proposed: dict, body: dict) -> dict:
    value = {key: body[key] if key in body else proposed[key] for key in ("time", "skill", "team", "playerId")}
    value["time"] = _number(value["time"], "time")
    if not _one_of(value["skill"], SKILLS):
        raise HTTPException(status_code=400, detail="Choose a supported skill")
    if not _one_of(value["team"], SIDES):
        raise HTTPException(status_code=400, detail="Choose a team")
    if value["playerId"] is not None and not _one_of(value["playerId"], {p["id"] for p in project[value["team"]]["players"]}):
        raise HTTPException(status_code=400, detail="Choose a player on that team, or unknown")
    return value


def _same(proposed: dict, final: dict) -> bool:
    return (
        abs(proposed["time"] - final["time"]) < 1e-6
        and proposed["skill"] == final["skill"]
        and proposed["playerId"] == final["playerId"]
        and proposed["team"] in (None, final["team"])
    )


def _mark(conn, proposal_id: str, status: str, actor: str, final, rally_id, contact_id, previous, seconds) -> None:
    cursor = conn.execute(
        """UPDATE proposals SET status = ?, decided_by = ?, decided_at = ?, final = ?, rally_id = COALESCE(?, rally_id),
           contact_id = ?, previous = ?, seconds = ?,
           decision_seq = (SELECT COALESCE(MAX(decision_seq), 0) + 1 FROM proposals)
           WHERE id = ? AND status = 'open'""",
        (status, actor, _now(), json.dumps(final) if final else None, rally_id, contact_id,
         json.dumps(previous) if previous else None, seconds, proposal_id),
    )
    if cursor.rowcount != 1:
        raise Refused("Someone already decided this suggestion")


def _one(store, proposal_id: str) -> dict:
    item = next((row for row in _rows(store) if row["id"] == proposal_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Unknown suggestion")
    return item


def _current_project(store, revision: object) -> dict:
    project = store.get_project()
    if type(revision) is not int:
        raise HTTPException(status_code=400, detail="revision is required")
    if revision != project["revision"]:
        raise ConflictError(project["revision"])
    return project


def decide(store, proposal_id: str, body: dict, actor: str) -> dict:
    item = _one(store, proposal_id)
    if item["status"] != "open":
        raise Refused("Someone already decided this suggestion")
    seconds = None if body.get("seconds") is None else _number(body["seconds"], "seconds")
    if body.get("decision") == "reject":
        with _connect(store) as conn:
            _mark(conn, proposal_id, "rejected", actor, None, None, None, None, seconds)
        return {"status": "rejected", "project": None}
    if body.get("decision") != "accept":
        raise HTTPException(status_code=400, detail="decision must be accept or reject")
    project = _current_project(store, body.get("revision"))
    final = _final_values(project, item["proposed"], body)
    set_obj = _find_set(project, item["set_id"])
    rally = _rally_at(set_obj, final["time"])
    if rally is None:
        raise Refused(NO_RALLY)
    if rally["confirmed"] and body.get("reopenRally") is not True:
        raise Refused("This rally is confirmed. Accepting returns it to unconfirmed. Send reopenRally to agree.")
    previous = {"confirmed": rally["confirmed"], "complete": set_obj["complete"], "setDigest": _digest(set_obj)}
    contact = {
        "id": new_id("contact"), "time": final["time"], "team": final["team"], "playerId": final["playerId"],
        "skill": final["skill"], "outcome": "unknown", "grade": "", "phase": "",
        "origin": None, "end": None, "nextId": None, "proposalId": proposal_id,
    }
    rally["contacts"] = sorted(rally["contacts"] + [contact], key=lambda c: c["time"])
    rally["confirmed"] = False
    set_obj["complete"] = False
    status = "accepted" if _same(item["proposed"], final) else "edited"
    saved = store.put_project(project, also=lambda conn, _saved: (
        _ensure(conn),
        _mark(conn, proposal_id, status, actor, final, rally["id"], contact["id"], previous, seconds),
    ))
    return {"status": status, "project": saved}


def _reopen(conn, item: dict) -> None:
    cursor = conn.execute(
        """UPDATE proposals SET status = 'open', decided_by = NULL, decided_at = NULL, decision_seq = NULL,
           final = NULL, seconds = NULL, contact_id = NULL, previous = NULL WHERE id = ? AND decision_seq = ?""",
        (item["id"], item["decision_seq"]),
    )
    if cursor.rowcount != 1:
        raise Refused("The last decision changed. Reload the queue.")


def undo_last(store, set_id: object, revision: object) -> dict:
    decided = [item for item in _rows(store) if item["set_id"] == set_id and item["decision_seq"] is not None]
    if not decided:
        raise Refused("There is no decision to undo in this set")
    item = max(decided, key=lambda row: row["decision_seq"])
    if item["status"] == "rejected":
        with _connect(store) as conn:
            _reopen(conn, item)
        return {"id": item["id"], "project": None}
    project = _current_project(store, revision)
    set_obj = _find_set(project, set_id)
    rally = next((r for r in set_obj["rallies"] if any(c["id"] == item["contact_id"] for c in r["contacts"])), None)
    if rally is None:
        with _connect(store) as conn:
            _reopen(conn, item)
        return {"id": item["id"], "project": None}
    rally["contacts"] = [c for c in rally["contacts"] if c["id"] != item["contact_id"]]
    for contact in rally["contacts"]:
        for key in ("nextId", "linkedId"):
            if contact.get(key) == item["contact_id"]:
                contact[key] = None
    # Confirm again only when removing the contact gives back exactly the set the reviewer had confirmed.
    previous = item["previous"]
    rally["confirmed"], set_obj["complete"] = previous["confirmed"], previous["complete"]
    if _digest(set_obj) != previous["setDigest"]:
        # A rally confirmed with the contact in it was not confirmed without it.
        rally["confirmed"], set_obj["complete"] = False, False
    saved = store.put_project(project, also=lambda conn, _saved: (_ensure(conn), _reopen(conn, item)))
    return {"id": item["id"], "project": saved}


def metrics(store, set_id: str | None) -> dict:
    project = store.get_project()
    proposals = _rows(store, set_id=set_id)
    runs = _rows(store, "proposal_runs", set_id)
    groups: dict[tuple[str, str], dict] = {}

    def group(camera: str, skill: str) -> dict:
        return groups.setdefault((camera, skill), {
            "offered": 0, "open": 0, "accepted": 0, "edited": 0, "rejected": 0, "missed": 0, "seconds": [],
        })

    for item in proposals:
        row = group(item["camera"], item["proposed"]["skill"])
        row["offered"] += 1
        row[item["status"]] += 1
        if item["seconds"] is not None:
            row["seconds"].append(item["seconds"])
    missed = set()
    for set_obj in project.get("sets") or []:
        set_runs = [run for run in runs if run["set_id"] == set_obj["id"]]
        for rally in set_obj.get("rallies") or []:
            for contact in rally["contacts"]:
                if contact.get("proposalId"):
                    continue
                # A rejected suggestion was not usable, so the reviewer still had to find this contact.
                covered = any(
                    item["set_id"] == set_obj["id"] and item["status"] != "rejected"
                    and value and value["skill"] == contact["skill"]
                    and abs(value["time"] - contact["time"]) <= COVERED_SECONDS
                    for item in proposals for value in (item["proposed"], item["final"])
                )
                if covered:
                    continue
                for run in set_runs:
                    key = (run["camera"], set_obj["id"], contact["id"])
                    if run["start"] <= contact["time"] <= run["end"] and key not in missed:
                        missed.add(key)
                        group(run["camera"], contact["skill"])["missed"] += 1
    rows = []
    for (camera, skill), row in sorted(groups.items()):
        seconds = row.pop("seconds")
        decided = row["accepted"] + row["edited"] + row["rejected"]
        precision = row["accepted"] / decided if decided else None
        if decided < MIN_REVIEWED:
            verdict = "not enough reviewed suggestions"
        else:
            verdict = "meets target" if precision >= PRECISION_TARGET else "below target"
        rows.append({
            "camera": camera, "skill": skill, **row, "decided": decided, "precision": precision,
            "medianSeconds": median(seconds) if seconds else None, "verdict": verdict,
        })
    return {"rows": rows, "target": PRECISION_TARGET, "minimumReviewed": MIN_REVIEWED}


def export_proposals(store) -> dict:
    with _connect(store) as conn:
        return {table: [dict(row) for row in conn.execute(f"SELECT * FROM {table}")] for table in _TABLES}


def _finite(value: object) -> bool:
    return type(value) in (int, float) and -sys.float_info.max <= value <= sys.float_info.max


def _value_ok(value: object) -> bool:
    """A proposed or final contact description, as the queue and the metrics read it."""
    return (
        isinstance(value, dict)
        and _finite(value.get("time"))
        and _one_of(value.get("skill"), SKILLS)
        and "team" in value and (value["team"] is None or _one_of(value["team"], SIDES))
        and "playerId" in value and isinstance(value["playerId"], (str, type(None)))
    )


def _row_ok(table: str, row: dict) -> bool:
    if table == "proposal_runs":
        return _finite(row["start"]) and _finite(row["end"]) and isinstance(row["camera"], str)
    item = _decode(row)
    evidence, previous = item["evidence"], item["previous"]
    return (
        isinstance(item["id"], str)
        and isinstance(item["camera"], str)
        and _one_of(item["status"], {"open", "accepted", "edited", "rejected"})
        and _finite(item["confidence"])
        and (item["seconds"] is None or _finite(item["seconds"]))
        and (item["decision_seq"] is None or type(item["decision_seq"]) is int)
        and _value_ok(item["proposed"])
        and (item["final"] is None or _value_ok(item["final"]))
        and isinstance(evidence, dict)
        and isinstance(evidence.get("jerseyEvidence"), (dict, type(None)))
        and (previous is None or {"confirmed", "complete", "setDigest"} <= set(previous))
    )


def checked_proposals(payload: dict) -> dict:
    """Reject a backup table that cannot be restored, before anything is written."""
    for table, columns in _TABLES.items():
        rows = payload.get(table)
        if not isinstance(rows, list):
            raise ValueError(f"proposals.json must list {table}")
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(columns):
                raise ValueError(f"proposals.json has a bad row in {table}")
            if any(value is not None and not isinstance(value, (str, int, float)) for value in row.values()):
                raise ValueError(f"proposals.json has a bad value in {table}")
            try:
                usable = _row_ok(table, row)
            except (TypeError, ValueError) as exc:
                raise ValueError("proposals.json has a bad suggestion") from exc
            if not usable:
                raise ValueError("proposals.json has a bad suggestion")
    # A trial insert finds repeated ids, missing values and text the database cannot hold.
    trial = sqlite3.connect(":memory:")
    try:
        replace_proposals(trial, payload)
    except (sqlite3.Error, OverflowError, UnicodeError) as exc:
        raise ValueError("proposals.json has repeated or unusable rows") from exc
    finally:
        trial.close()
    return payload


def replace_proposals(conn, payload: dict) -> None:
    _ensure(conn)
    for table, columns in _TABLES.items():
        conn.execute(f"DELETE FROM {table}")
        names = ", ".join(f'"{name}"' for name in columns)
        marks = ", ".join("?" for _ in columns)
        conn.executemany(
            f"INSERT INTO {table} ({names}) VALUES ({marks})",
            [tuple(row[name] for name in columns) for row in payload[table]],
        )


def _actor(request: Request) -> str:
    session = (getattr(request.state, "club", None) or {}).get("session")
    return session["name"] if session else "local reviewer"


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Request body must be valid JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Request body must be an object")
    return body


def _answer(action):
    try:
        return action()
    except ConflictError as exc:
        return JSONResponse(status_code=409, content={"detail": "stale revision", "revision": exc.revision})
    except Refused as exc:
        return JSONResponse(status_code=409, content={"detail": str(exc)})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"detail": str(exc)})


def register_proposal_routes(app: FastAPI, resolve_store, require_access) -> None:
    @app.post("/api/proposals")
    async def post_proposals(request: Request):
        require_access(request, "review")
        body = await _body(request)
        return save_evaluation(resolve_store(request), body)

    @app.get("/api/proposals")
    def get_proposals(request: Request, setId: str | None = None, status: str | None = None, skill: str | None = None):
        require_access(request, "review")
        return list_proposals(resolve_store(request), setId, status, skill)

    @app.get("/api/proposals/metrics")
    def get_metrics(request: Request, setId: str | None = None):
        require_access(request, "review")
        return metrics(resolve_store(request), setId)

    @app.post("/api/proposals/undo")
    async def post_undo(request: Request):
        require_access(request, "review")
        body = await _body(request)
        return _answer(lambda: undo_last(resolve_store(request), body.get("setId"), body.get("revision")))

    @app.post("/api/proposals/{proposal_id}/decide")
    async def post_decide(proposal_id: str, request: Request):
        require_access(request, "review")
        body = await _body(request)
        return _answer(lambda: decide(resolve_store(request), proposal_id, body, _actor(request)))
