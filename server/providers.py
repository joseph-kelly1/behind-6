"""Optional simulated provider checks with isolated permissions and budgets."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from server.auth import COOKIE_NAME
from pydantic import BaseModel, Field

TOOLS = {"summary", "ambiguous_action_review", "jersey_review"}
DATA_TYPES = {"aggregate_stats", "cropped_images", "short_clips"}
TOOL_DATA = {
    "summary": {"aggregate_stats"},
    "ambiguous_action_review": {"short_clips", "aggregate_stats"},
    "jersey_review": {"cropped_images"},
}
DEFAULT_CONFIG = {
    "enabled": False,
    "tools": {tool: False for tool in sorted(TOOLS)},
    "dataPermissions": {kind: False for kind in sorted(DATA_TYPES)},
    "matchBudgetCents": 0,
    "tournamentBudgetCents": 0,
    "monthlyBudgetCents": 0,
}
ESTIMATE_CENTS = 30
SIMULATED_ACTUAL_CENTS = 12


class SettingsBody(BaseModel):
    enabled: bool
    tools: dict[str, bool]
    dataPermissions: dict[str, bool]
    matchBudgetCents: int = Field(ge=0, le=100_000)
    tournamentBudgetCents: int = Field(ge=0, le=1_000_000)
    monthlyBudgetCents: int = Field(ge=0, le=1_000_000)


class GrantBody(BaseModel):
    memberId: str = Field(min_length=1, max_length=128)
    tool: str
    dataTypes: list[str]
    maxCents: int = Field(ge=0, le=100_000)


class CheckBody(BaseModel):
    tool: str
    setId: str = Field(min_length=1, max_length=128)
    rallyId: str | None = Field(default=None, max_length=128)


class ProviderDB:
    """One database per resolved project store. Its path defines budget identity."""

    def __init__(self, store_dir: Path):
        self.path = Path(store_dir).resolve() / "providers.sqlite"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)")
            conn.execute("""CREATE TABLE IF NOT EXISTS grants (
                member_id TEXT NOT NULL, tool TEXT NOT NULL, data_types TEXT NOT NULL,
                max_cents INTEGER NOT NULL, PRIMARY KEY(member_id, tool)
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS requests (
                id TEXT PRIMARY KEY, member_id TEXT NOT NULL, tool TEXT NOT NULL, set_id TEXT NOT NULL,
                state TEXT NOT NULL, reserved_cents INTEGER NOT NULL, actual_cents INTEGER,
                created_at TEXT NOT NULL, receipt TEXT, data_types TEXT NOT NULL DEFAULT '[]'
            )""")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(requests)")}
            if "data_types" not in columns:
                conn.execute("ALTER TABLE requests ADD COLUMN data_types TEXT NOT NULL DEFAULT '[]'")
            conn.execute("""CREATE TABLE IF NOT EXISTS budget_usage (
                request_id TEXT NOT NULL, scope_kind TEXT NOT NULL, scope_id TEXT NOT NULL,
                reserved_cents INTEGER NOT NULL, actual_cents INTEGER, state TEXT NOT NULL,
                PRIMARY KEY(request_id, scope_kind, scope_id)
            )""")
            conn.execute("INSERT OR IGNORE INTO config (id, body) VALUES (1, ?)", (json.dumps(DEFAULT_CONFIG),))

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def settings(self) -> dict:
        with self.connect() as conn:
            return json.loads(conn.execute("SELECT body FROM config WHERE id=1").fetchone()[0])

    def write_settings(self, value: dict) -> dict:
        value = dict(value)
        for field, known in (("tools", TOOLS), ("dataPermissions", DATA_TYPES)):
            incoming = value[field]
            if set(incoming) - known or any(not isinstance(enabled, bool) for enabled in incoming.values()):
                raise ValueError(f"Invalid {field}")
            value[field] = {key: bool(incoming.get(key, False)) for key in sorted(known)}
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE config SET body=? WHERE id=1", (json.dumps(value),))
            disabled_tools = [tool for tool in TOOLS if not value["enabled"] or not value["tools"].get(tool, False)]
            for tool in disabled_tools:
                conn.execute("UPDATE requests SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND tool=?", (tool,))
                conn.execute("UPDATE budget_usage SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND request_id IN (SELECT id FROM requests WHERE tool=?)", (tool,))
            disabled_data = [kind for kind in DATA_TYPES if not value["dataPermissions"].get(kind, False)]
            for kind in disabled_data:
                conn.execute("UPDATE requests SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND data_types LIKE ?", (f'%"{kind}"%',))
                conn.execute("UPDATE budget_usage SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND request_id IN (SELECT id FROM requests WHERE data_types LIKE ?)", (f'%"{kind}"%',))
            conn.execute("COMMIT")
        return value

    def grant(self, member_id: str, tool: str, data_types: list[str], max_cents: int) -> None:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            prior = conn.execute("SELECT data_types, max_cents FROM grants WHERE member_id=? AND tool=?", (member_id, tool)).fetchone()
            conn.execute("""INSERT INTO grants(member_id, tool, data_types, max_cents) VALUES(?,?,?,?)
                ON CONFLICT(member_id, tool) DO UPDATE SET data_types=excluded.data_types, max_cents=excluded.max_cents""",
                (member_id, tool, json.dumps(sorted(set(data_types))), max_cents))
            if prior is not None and (not set(json.loads(prior[0])) <= set(data_types) or max_cents < prior[1]):
                conn.execute("UPDATE requests SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND member_id=? AND tool=?", (member_id, tool))
                conn.execute("UPDATE budget_usage SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND request_id IN (SELECT id FROM requests WHERE member_id=? AND tool=?)", (member_id, tool))
            conn.execute("COMMIT")

    def list_grants(self) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT member_id, tool, data_types, max_cents FROM grants ORDER BY member_id, tool").fetchall()
        return [{"memberId": row[0], "tool": row[1], "dataTypes": json.loads(row[2]), "maxCents": row[3]} for row in rows]

    def revoke_grant(self, member_id: str, tool: str) -> None:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM grants WHERE member_id=? AND tool=?", (member_id, tool))
            conn.execute("UPDATE requests SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND member_id=? AND tool=?", (member_id, tool))
            conn.execute("UPDATE budget_usage SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND request_id IN (SELECT id FROM requests WHERE member_id=? AND tool=?)", (member_id, tool))
            conn.execute("COMMIT")

    def grant_for(self, member_id: str, tool: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT data_types, max_cents FROM grants WHERE member_id=? AND tool=?", (member_id, tool)).fetchone()
        return None if row is None else {"dataTypes": json.loads(row[0]), "maxCents": row[1]}

    def reserve(self, request_id: str, member_id: str, tool: str, set_id: str, cap_cents: int, data_types: set[str]) -> dict:
        now = datetime.now(timezone.utc)
        month = now.strftime("%Y-%m")
        created = now.isoformat()
        with self.lock, self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            config = json.loads(conn.execute("SELECT body FROM config WHERE id=1").fetchone()[0])
            if not config["enabled"] or not config["tools"].get(tool, False):
                conn.execute("ROLLBACK")
                raise ValueError("Provider tool is disabled")
            grant_row = conn.execute("SELECT max_cents FROM grants WHERE member_id=? AND tool=?", (member_id, tool)).fetchone()
            grant_data = conn.execute("SELECT data_types, max_cents FROM grants WHERE member_id=? AND tool=?", (member_id, tool)).fetchone()
            if grant_data is None or grant_data[1] < max(ESTIMATE_CENTS, cap_cents) or not data_types <= set(json.loads(grant_data[0])) or not all(config["dataPermissions"].get(kind, False) for kind in data_types):
                conn.execute("ROLLBACK")
                raise ValueError("Coach grant or team data permission changed")
            scopes = [("match", "active-project", config["matchBudgetCents"]), ("tournament", "active-project", config["tournamentBudgetCents"]), ("month", month, config["monthlyBudgetCents"])]
            # These explicit identities are scoped by this database path.
            for kind, scope, cap in scopes:
                reserved, spent = conn.execute("SELECT COALESCE(SUM(CASE WHEN state IN ('reserved','in_flight','unresolved') THEN reserved_cents ELSE 0 END),0), COALESCE(SUM(CASE WHEN state='complete' THEN actual_cents ELSE 0 END),0) FROM budget_usage WHERE scope_kind=? AND scope_id=?", (kind, scope)).fetchone()
                if cap < ESTIMATE_CENTS or spent + reserved + ESTIMATE_CENTS > cap:
                    conn.execute("ROLLBACK")
                    raise ValueError("Budget limit reached")
            conn.execute("INSERT INTO requests(id,member_id,tool,set_id,state,reserved_cents,actual_cents,created_at,data_types) VALUES(?,?,?,?,?,?,NULL,?,?)", (request_id, member_id, tool, set_id, "reserved", ESTIMATE_CENTS, created, json.dumps(sorted(data_types))))
            for kind, scope, _ in scopes:
                conn.execute("INSERT INTO budget_usage VALUES(?,?,?,?,NULL,'reserved')", (request_id, kind, scope, ESTIMATE_CENTS))
            conn.execute("COMMIT")
            return {"month": month, "reservedCents": ESTIMATE_CENTS}

    def dispatch(self, request_id: str, member_id: str, tool: str, data_types: set[str]) -> bool:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            config = json.loads(conn.execute("SELECT body FROM config WHERE id=1").fetchone()[0])
            grant = conn.execute("SELECT data_types, max_cents FROM grants WHERE member_id=? AND tool=?", (member_id, tool)).fetchone()
            request = conn.execute("SELECT data_types, state FROM requests WHERE id=? AND member_id=? AND tool=?", (request_id, member_id, tool)).fetchone()
            permitted = bool(config["enabled"] and config["tools"].get(tool, False) and all(config["dataPermissions"].get(kind, False) for kind in data_types))
            permitted = permitted and grant is not None and grant[1] >= ESTIMATE_CENTS and data_types <= set(json.loads(grant[0]))
            permitted = permitted and request is not None and request[1] == "reserved" and data_types <= set(json.loads(request[0]))
            if not permitted:
                if request is not None and request[1] == "reserved":
                    conn.execute("UPDATE requests SET state='cancelled', reserved_cents=0 WHERE id=?", (request_id,))
                    conn.execute("UPDATE budget_usage SET state='cancelled', reserved_cents=0 WHERE request_id=? AND state='reserved'", (request_id,))
                conn.execute("COMMIT")
                return False
            conn.execute("UPDATE requests SET state='in_flight' WHERE id=? AND state='reserved'", (request_id,))
            conn.execute("UPDATE budget_usage SET state='in_flight' WHERE request_id=? AND state='reserved'", (request_id,))
            conn.execute("COMMIT")
            return True

    def finish(self, request_id: str, actual_cents: int, receipt: dict) -> None:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute("UPDATE requests SET state='complete', reserved_cents=0, actual_cents=?, receipt=? WHERE id=? AND state='in_flight'", (actual_cents, json.dumps(receipt), request_id))
            if cursor.rowcount:
                conn.execute("UPDATE budget_usage SET state='complete', reserved_cents=0, actual_cents=? WHERE request_id=? AND state='in_flight'", (actual_cents, request_id))
            conn.execute("COMMIT")

    def timeout(self, request_id: str) -> None:
        # Provider acceptance is unknown, so all three reservations remain held.
        with self.connect() as conn:
            conn.execute("UPDATE requests SET state='unresolved' WHERE id=? AND state='in_flight'", (request_id,))
            conn.execute("UPDATE budget_usage SET state='unresolved' WHERE request_id=? AND state='in_flight'", (request_id,))

    def cancel(self, request_id: str, actor_id: str) -> bool:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT state, member_id FROM requests WHERE id=?", (request_id,)).fetchone()
            if row is None or row[0] != "reserved" or row[1] != actor_id:
                conn.execute("ROLLBACK")
                return False
            conn.execute("UPDATE requests SET state='cancelled', reserved_cents=0 WHERE id=?", (request_id,))
            conn.execute("UPDATE budget_usage SET state='cancelled', reserved_cents=0 WHERE request_id=?", (request_id,))
            conn.execute("COMMIT")
            return True

    def receipts(self) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT id,member_id,tool,set_id,state,reserved_cents,actual_cents,created_at,receipt FROM requests ORDER BY created_at DESC").fetchall()
        return [{"id": r[0], "memberId": r[1], "tool": r[2], "setId": r[3], "state": r[4], "reservedCents": r[5], "actualCents": r[6], "createdAt": r[7], "receipt": json.loads(r[8]) if r[8] else None} for r in rows]

    def request(self, request_id: str) -> dict | None:
        return next((row for row in self.receipts() if row["id"] == request_id), None)


class SimulatedProvider:
    """Local deterministic adapter. This class does not access a network."""

    def check(self, tool: str, payload: dict) -> dict:
        if tool == "summary":
            return {"result": f"Reviewed {payload['rallyCount']} rallies and {payload['contactCount']} recorded contacts."}
        if tool == "ambiguous_action_review":
            return {"result": f"Flagged {payload['rallyCount']} supplied rallies for coach review.", "reviewRallyIds": payload["rallyIds"][:3]}
        return {"result": f"Found {payload['unknownPlayerCount']} contacts without a player identity.", "unknownContacts": payload["unknownContactIds"][:5]}


def _project_payload(project: dict, set_id: str, tool: str, rally_id: str | None) -> dict:
    selected = next((item for item in project.get("sets", []) if item.get("id") == set_id), None)
    if selected is None:
        raise ValueError("Set not found")
    rallies = selected.get("rallies", [])
    if rally_id is not None:
        rallies = [rally for rally in rallies if rally.get("id") == rally_id]
        if not rallies:
            raise ValueError("Rally not found in set")
    contacts = [contact for rally in rallies for contact in rally.get("contacts", [])]
    if tool == "summary":
        return {"rallyCount": len(rallies), "contactCount": len(contacts)}
    if tool == "ambiguous_action_review":
        return {"rallyCount": len(rallies), "rallyIds": [rally.get("id") for rally in rallies]}
    return {"unknownPlayerCount": sum(contact.get("playerId") is None for contact in contacts), "unknownContactIds": [contact.get("id") for contact in contacts if contact.get("playerId") is None]}


def _safe_settings(config: dict) -> dict:
    return {**config, "provider": "simulated", "secretConfigured": False}


def register_provider_routes(app: FastAPI, resolve_store: Callable, require_access: Callable) -> None:
    """Install provider routes without coupling this module to the application factory."""

    def identity(request: Request) -> tuple[ProviderDB, str]:
        store = resolve_store(request)
        ctx = getattr(request.state, "club", None)
        if ctx is None or ctx.get("local") or ctx.get("session") is None:
            raise HTTPException(status_code=400, detail="Provider tools require an authenticated club session")
        session = ctx["session"]
        hub = getattr(app.state, "hub", None)
        if hub is not None:
            live = hub.auth.resolve_session(request.cookies.get(COOKIE_NAME))
            if live is None or live["memberId"] != session["memberId"] or live["clubId"] != session["clubId"]:
                raise HTTPException(status_code=401, detail="Club session expired")
            member = hub.auth.get_member(live["memberId"])
            if member is None or member["revoked"] or member["clubId"] != live["clubId"]:
                raise HTTPException(status_code=403, detail="Club membership is not active")
            session = live
        return ProviderDB(store.data_dir), session["memberId"]

    @app.get("/api/providers/settings")
    def get_settings(request: Request):
        require_access(request, "edit")
        db, _ = identity(request)
        return {"settings": _safe_settings(db.settings()), "grants": db.list_grants(), "receipts": db.receipts()}

    @app.put("/api/providers/settings")
    def put_settings(body: SettingsBody, request: Request):
        require_access(request, "admin")
        db, _ = identity(request)
        try:
            value = db.write_settings(body.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"settings": _safe_settings(value)}

    @app.put("/api/providers/grants")
    def put_grant(body: GrantBody, request: Request):
        require_access(request, "admin")
        db, _ = identity(request)
        config = db.settings()
        hub = getattr(app.state, "hub", None)
        if hub is not None:
            member = hub.auth.get_member(body.memberId)
            if member is None or member["revoked"] or member["clubId"] != request.state.club["session"]["clubId"] or member["role"] != "coach":
                raise HTTPException(status_code=422, detail="Grant target must be an active coach in this club")
        if body.tool not in TOOLS or not body.dataTypes or set(body.dataTypes) - DATA_TYPES:
            raise HTTPException(status_code=422, detail="Invalid tool or data types")
        if not set(body.dataTypes) <= TOOL_DATA[body.tool] or not all(config["dataPermissions"].get(kind, False) for kind in body.dataTypes):
            raise HTTPException(status_code=403, detail="Data types are not allowed by team settings")
        db.grant(body.memberId, body.tool, body.dataTypes, body.maxCents)
        return {"grant": {"memberId": body.memberId, "tool": body.tool, "dataTypes": sorted(set(body.dataTypes)), "maxCents": body.maxCents}}

    @app.delete("/api/providers/grants/{member_id}/{tool}")
    def delete_grant(member_id: str, tool: str, request: Request):
        require_access(request, "admin")
        if tool not in TOOLS:
            raise HTTPException(status_code=404, detail="Grant not found")
        db, _ = identity(request)
        db.revoke_grant(member_id, tool)
        return {"ok": True}

    @app.post("/api/providers/check")
    def run_check(body: CheckBody, request: Request):
        require_access(request, "edit")
        db, member_id = identity(request)
        if body.tool not in TOOLS:
            raise HTTPException(status_code=422, detail="Unknown tool")
        config = db.settings()
        grant = db.grant_for(member_id, body.tool)
        if grant is None:
            raise HTTPException(status_code=403, detail="An administrator must grant this coach access")
        allowed_types = set(grant["dataTypes"])
        required = TOOL_DATA[body.tool]
        if not required.intersection(allowed_types) or not all(config["dataPermissions"].get(kind, False) for kind in required.intersection(allowed_types)):
            raise HTTPException(status_code=403, detail="Required data permission is disabled")
        try:
            payload = _project_payload(db_project(resolve_store(request)), body.setId, body.tool, body.rallyId)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        request_id = f"prv-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}-{member_id[:8]}"
        try:
            reserved = db.reserve(request_id, member_id, body.tool, body.setId, ESTIMATE_CENTS, required.intersection(allowed_types))
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        data_types = required.intersection(allowed_types)
        if not db.dispatch(request_id, member_id, body.tool, data_types):
            raise HTTPException(status_code=409, detail="Provider access changed before dispatch")
        try:
            response = SimulatedProvider().check(body.tool, payload)
        except TimeoutError:
            db.timeout(request_id)
            raise HTTPException(status_code=504, detail="Provider timed out. Reserved funds remain held for review")
        receipt = {"provider": "simulated", "estimatedCents": ESTIMATE_CENTS, "actualCents": SIMULATED_ACTUAL_CENTS, "dataTypes": sorted(required.intersection(allowed_types))}
        db.finish(request_id, SIMULATED_ACTUAL_CENTS, receipt)
        return {"requestId": request_id, "provider": "simulated", "result": response["result"], "details": response, "receipt": receipt, "reservedCents": reserved["reservedCents"]}

    @app.get("/api/providers/receipts")
    def get_receipts(request: Request):
        require_access(request, "edit")
        db, _ = identity(request)
        return {"receipts": db.receipts()}

    @app.delete("/api/providers/requests/{request_id}")
    def cancel_request(request_id: str, request: Request):
        require_access(request, "edit")
        db, member_id = identity(request)
        if not db.cancel(request_id, member_id):
            raise HTTPException(status_code=409, detail="Request cannot be cancelled")
        return {"ok": True}


def db_project(store) -> dict:
    return store.get_project()
