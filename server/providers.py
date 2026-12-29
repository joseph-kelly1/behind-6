"""Optional simulated provider checks with isolated permissions and budgets."""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from server.auth import COOKIE_NAME
from pydantic import BaseModel, Field
import httpx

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
    "externalSummaryEnabled": False,
}
ESTIMATE_CENTS = 30
SIMULATED_ACTUAL_CENTS = 12
OPENAI_ENDPOINT = "https://api.openai.com/v1/responses"
EXTERNAL_MODEL = "gpt-6-luna"
MAX_INPUT_TOKENS = 256
MAX_OUTPUT_TOKENS = 160
# Standard tier rates in tenths of a cent per million tokens. Input is reserved at
# the 30 minute cache-write rate, which exceeds the ordinary input rate.
INPUT_CACHE_WRITE_TENTH_CENTS_PER_MILLION = 125
OUTPUT_TENTH_CENTS_PER_MILLION = 500


class SettingsBody(BaseModel):
    enabled: bool
    tools: dict[str, bool]
    dataPermissions: dict[str, bool]
    matchBudgetCents: int = Field(ge=0, le=100_000)
    tournamentBudgetCents: int = Field(ge=0, le=1_000_000)
    monthlyBudgetCents: int = Field(ge=0, le=1_000_000)
    externalSummaryEnabled: bool = False


class GrantBody(BaseModel):
    memberId: str = Field(min_length=1, max_length=128)
    tool: str
    dataTypes: list[str]
    maxCents: int = Field(ge=0, le=100_000)
    externalSummary: bool = False


class CheckBody(BaseModel):
    tool: str
    setId: str = Field(min_length=1, max_length=128)
    rallyId: str | None = Field(default=None, max_length=128)
    provider: str = "simulated"
    confirmedModel: str | None = None
    confirmedMaxCents: int | None = Field(default=None, ge=0, le=100_000)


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
                max_cents INTEGER NOT NULL, external_summary INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(member_id, tool)
            )""")
            grant_columns = {row[1] for row in conn.execute("PRAGMA table_info(grants)")}
            if "external_summary" not in grant_columns:
                conn.execute("ALTER TABLE grants ADD COLUMN external_summary INTEGER NOT NULL DEFAULT 0")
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
            value = json.loads(conn.execute("SELECT body FROM config WHERE id=1").fetchone()[0])
        return {**DEFAULT_CONFIG, **value}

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
            if not value.get("externalSummaryEnabled", False):
                conn.execute("UPDATE requests SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND tool='summary' AND receipt LIKE '%external-pending%'")
                conn.execute("UPDATE budget_usage SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND request_id IN (SELECT id FROM requests WHERE tool='summary' AND receipt LIKE '%external-pending%')")
            disabled_data = [kind for kind in DATA_TYPES if not value["dataPermissions"].get(kind, False)]
            for kind in disabled_data:
                conn.execute("UPDATE requests SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND data_types LIKE ?", (f'%"{kind}"%',))
                conn.execute("UPDATE budget_usage SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND request_id IN (SELECT id FROM requests WHERE data_types LIKE ?)", (f'%"{kind}"%',))
            conn.execute("COMMIT")
        return value

    def grant(self, member_id: str, tool: str, data_types: list[str], max_cents: int, external_summary: bool = False) -> None:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            prior = conn.execute("SELECT data_types, max_cents, external_summary FROM grants WHERE member_id=? AND tool=?", (member_id, tool)).fetchone()
            conn.execute("""INSERT INTO grants(member_id, tool, data_types, max_cents, external_summary) VALUES(?,?,?,?,?)
                ON CONFLICT(member_id, tool) DO UPDATE SET data_types=excluded.data_types, max_cents=excluded.max_cents, external_summary=excluded.external_summary""",
                (member_id, tool, json.dumps(sorted(set(data_types))), max_cents, int(external_summary)))
            if prior is not None and (not set(json.loads(prior[0])) <= set(data_types) or max_cents < prior[1] or (prior[2] and not external_summary)):
                conn.execute("UPDATE requests SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND member_id=? AND tool=?", (member_id, tool))
                conn.execute("UPDATE budget_usage SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND request_id IN (SELECT id FROM requests WHERE member_id=? AND tool=?)", (member_id, tool))
            conn.execute("COMMIT")

    def list_grants(self) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT member_id, tool, data_types, max_cents, external_summary FROM grants ORDER BY member_id, tool").fetchall()
        return [{"memberId": row[0], "tool": row[1], "dataTypes": json.loads(row[2]), "maxCents": row[3], "externalSummary": bool(row[4])} for row in rows]

    def revoke_grant(self, member_id: str, tool: str) -> None:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM grants WHERE member_id=? AND tool=?", (member_id, tool))
            conn.execute("UPDATE requests SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND member_id=? AND tool=?", (member_id, tool))
            conn.execute("UPDATE budget_usage SET state='cancelled', reserved_cents=0 WHERE state='reserved' AND request_id IN (SELECT id FROM requests WHERE member_id=? AND tool=?)", (member_id, tool))
            conn.execute("COMMIT")

    def grant_for(self, member_id: str, tool: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT data_types, max_cents, external_summary FROM grants WHERE member_id=? AND tool=?", (member_id, tool)).fetchone()
        return None if row is None else {"dataTypes": json.loads(row[0]), "maxCents": row[1], "externalSummary": bool(row[2])}

    def reserve(self, request_id: str, member_id: str, tool: str, set_id: str, cap_cents: int, data_types: set[str], estimate_cents: int = ESTIMATE_CENTS, external: bool = False) -> dict:
        now = datetime.now(timezone.utc)
        month = now.strftime("%Y-%m")
        created = now.isoformat()
        with self.lock, self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            config = json.loads(conn.execute("SELECT body FROM config WHERE id=1").fetchone()[0])
            if not config["enabled"] or not config["tools"].get(tool, False):
                conn.execute("ROLLBACK")
                raise ValueError("Provider tool is disabled")
            grant_data = conn.execute("SELECT data_types, max_cents, external_summary FROM grants WHERE member_id=? AND tool=?", (member_id, tool)).fetchone()
            if (grant_data is None or grant_data[1] < max(estimate_cents, cap_cents) or not data_types <= set(json.loads(grant_data[0]))
                    or not all(config["dataPermissions"].get(kind, False) for kind in data_types)
                    or (external and (tool != "summary" or not config.get("externalSummaryEnabled") or not grant_data[2]))):
                conn.execute("ROLLBACK")
                raise ValueError("Coach grant or team data permission changed")
            scopes = [("match", "active-project", config["matchBudgetCents"]), ("tournament", "active-project", config["tournamentBudgetCents"]), ("month", month, config["monthlyBudgetCents"])]
            # These explicit identities are scoped by this database path.
            for kind, scope, cap in scopes:
                reserved, spent = conn.execute("SELECT COALESCE(SUM(CASE WHEN state IN ('reserved','in_flight','unresolved') THEN reserved_cents ELSE 0 END),0), COALESCE(SUM(CASE WHEN state='complete' THEN actual_cents ELSE 0 END),0) FROM budget_usage WHERE scope_kind=? AND scope_id=?", (kind, scope)).fetchone()
                if cap < estimate_cents or spent + reserved + estimate_cents > cap:
                    conn.execute("ROLLBACK")
                    raise ValueError("Budget limit reached")
            pending_receipt = json.dumps({"provider": "openai-responses", "model": EXTERNAL_MODEL, "mode": "external-pending"}) if external else None
            conn.execute("INSERT INTO requests(id,member_id,tool,set_id,state,reserved_cents,actual_cents,created_at,receipt,data_types) VALUES(?,?,?,?,?,?,NULL,?,?,?)", (request_id, member_id, tool, set_id, "reserved", estimate_cents, created, pending_receipt, json.dumps(sorted(data_types))))
            for kind, scope, _ in scopes:
                conn.execute("INSERT INTO budget_usage VALUES(?,?,?,?,NULL,'reserved')", (request_id, kind, scope, estimate_cents))
            conn.execute("COMMIT")
            return {"month": month, "reservedCents": estimate_cents}

    def dispatch(self, request_id: str, member_id: str, tool: str, data_types: set[str], external: bool = False) -> bool:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            config = json.loads(conn.execute("SELECT body FROM config WHERE id=1").fetchone()[0])
            grant = conn.execute("SELECT data_types, max_cents, external_summary FROM grants WHERE member_id=? AND tool=?", (member_id, tool)).fetchone()
            request = conn.execute("SELECT data_types, state, receipt FROM requests WHERE id=? AND member_id=? AND tool=?", (request_id, member_id, tool)).fetchone()
            permitted = bool(config["enabled"] and config["tools"].get(tool, False) and all(config["dataPermissions"].get(kind, False) for kind in data_types))
            reserved = conn.execute("SELECT reserved_cents FROM requests WHERE id=?", (request_id,)).fetchone()
            permitted = permitted and grant is not None and reserved is not None and grant[1] >= reserved[0] and data_types <= set(json.loads(grant[0]))
            permitted = permitted and (not external or (tool == "summary" and config.get("externalSummaryEnabled") and grant[2]))
            request_receipt = json.loads(request[2]) if request is not None and request[2] else None
            permitted = permitted and request is not None and ((isinstance(request_receipt, dict) and request_receipt.get("mode") == "external-pending") == external)
            limits = {"match": config["matchBudgetCents"], "tournament": config["tournamentBudgetCents"], "month": config["monthlyBudgetCents"]}
            usage_rows = conn.execute("SELECT scope_kind, scope_id FROM budget_usage WHERE request_id=? AND state='reserved'", (request_id,)).fetchall()
            for scope_kind, scope_id in usage_rows:
                reserved_cents, spent_cents = conn.execute(
                    "SELECT COALESCE(SUM(CASE WHEN state IN ('reserved','in_flight','unresolved') THEN reserved_cents ELSE 0 END),0), "
                    "COALESCE(SUM(CASE WHEN state='complete' THEN actual_cents ELSE 0 END),0) FROM budget_usage WHERE scope_kind=? AND scope_id=?",
                    (scope_kind, scope_id),
                ).fetchone()
                if spent_cents + reserved_cents > limits[scope_kind]:
                    permitted = False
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


def _external_estimate(config: dict) -> int:
    if config.get("model") != EXTERNAL_MODEL:
        raise ValueError("External provider model or pricing is not configured")
    return max(1, math.ceil((MAX_INPUT_TOKENS * INPUT_CACHE_WRITE_TENTH_CENTS_PER_MILLION
                             + MAX_OUTPUT_TOKENS * OUTPUT_TENTH_CENTS_PER_MILLION) / 10_000_000))


def _operator_external_config(club_id: str) -> dict | None:
    """Resolve a per-club key reference from operator environment configuration."""
    try:
        mapping = json.loads(os.environ.get("BEHIND6_OPENAI_KEY_REFS", "{}"))
    except (TypeError, json.JSONDecodeError):
        return None
    key_ref = mapping.get(club_id) if isinstance(mapping, dict) else None
    if not isinstance(key_ref, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", key_ref):
        return None
    api_key = os.environ.get(f"BEHIND6_SECRET_{key_ref}")
    if not api_key:
        return None
    return {"keyRef": key_ref, "apiKey": api_key, "model": EXTERNAL_MODEL}


class OpenAIResponsesProvider:
    """Fixed endpoint adapter. The caller supplies only anonymous summary counts."""

    def __init__(self, transport=None):
        self.transport = transport

    def check(self, payload: dict, config: dict) -> tuple[str, int]:
        if set(payload) != {"rallyCount", "contactCount"} or any(type(value) is not int or value < 0 for value in payload.values()):
            raise ValueError("Invalid aggregate summary payload")
        input_text = ("Summarize only what these anonymized aggregate counts show. Do not infer causes or add facts. "
                      + json.dumps({"rallies": payload["rallyCount"], "contacts": payload["contactCount"]}, separators=(",", ":")))
        body = {"model": EXTERNAL_MODEL, "input": input_text, "max_output_tokens": MAX_OUTPUT_TOKENS,
                "reasoning": {"effort": "none"}, "service_tier": "default", "store": False}
        headers = {"Authorization": f"Bearer {config['apiKey']}", "Content-Type": "application/json"}
        with httpx.Client(transport=self.transport, timeout=20.0, follow_redirects=False, trust_env=False) as client:
            response = client.post(OPENAI_ENDPOINT, headers=headers, json=body)
        if response.status_code < 200 or response.status_code >= 300:
            raise RuntimeError("External provider request failed")
        result = response.json()
        if not isinstance(result, dict):
            raise RuntimeError("External provider response is unavailable")
        usage = result.get("usage", {})
        if not isinstance(usage, dict):
            raise RuntimeError("External provider usage is unavailable")
        input_tokens, output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
        if (type(input_tokens) is not int or type(output_tokens) is not int or input_tokens < 0 or output_tokens < 0
                or input_tokens > MAX_INPUT_TOKENS or output_tokens > MAX_OUTPUT_TOKENS):
            raise RuntimeError("External provider usage is unavailable")
        output_items = result.get("output")
        if not isinstance(output_items, list) or any(not isinstance(item, dict) for item in output_items):
            raise RuntimeError("External provider response is unavailable")
        text_parts = []
        for item in output_items:
            if item.get("type") != "message":
                continue
            content = item.get("content")
            if not isinstance(content, list) or any(not isinstance(part, dict) for part in content):
                raise RuntimeError("External provider response is unavailable")
            text_parts.extend(part.get("text", "") for part in content if part.get("type") == "output_text" and isinstance(part.get("text", ""), str))
        output = " ".join(text_parts).strip()
        if not output:
            raise RuntimeError("External provider response is unavailable")
        charge = math.ceil((input_tokens * INPUT_CACHE_WRITE_TENTH_CENTS_PER_MILLION + output_tokens * OUTPUT_TENTH_CENTS_PER_MILLION) / 10_000_000)
        return output[:2000], charge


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
    return {**config, "provider": "simulated", "externalProvider": "openai-responses", "externalModel": EXTERNAL_MODEL}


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
        settings = _safe_settings(db.settings())
        get_external_config = getattr(app.state, "external_provider_config", _operator_external_config)
        try:
            provider_config = get_external_config(request.state.club["session"].get("clubId", "")) if callable(get_external_config) else None
            settings["externalEstimateCents"] = _external_estimate(provider_config) if isinstance(provider_config, dict) and provider_config.get("apiKey") and provider_config.get("keyRef") else None
        except (TypeError, ValueError):
            settings["externalEstimateCents"] = None
        return {"settings": settings, "grants": db.list_grants(), "receipts": db.receipts()}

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
        if body.externalSummary and body.tool != "summary":
            raise HTTPException(status_code=422, detail="External access is available only for match summaries")
        db.grant(body.memberId, body.tool, body.dataTypes, body.maxCents, body.externalSummary)
        return {"grant": {"memberId": body.memberId, "tool": body.tool, "dataTypes": sorted(set(body.dataTypes)), "maxCents": body.maxCents, "externalSummary": body.externalSummary}}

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
        if body.provider not in {"simulated", "openai"} or (body.provider == "openai" and body.tool != "summary"):
            raise HTTPException(status_code=422, detail="Unsupported provider for this tool")
        external = body.provider == "openai"
        config = db.settings()
        external_config = None
        estimate_cents = ESTIMATE_CENTS
        if external:
            if body.confirmedModel != EXTERNAL_MODEL:
                raise HTTPException(status_code=400, detail="Confirm the displayed external model before dispatch")
            get_external_config = getattr(app.state, "external_provider_config", _operator_external_config)
            try:
                club_id = request.state.club["session"].get("clubId", "")
                external_config = get_external_config(club_id) if callable(get_external_config) else None
                if not isinstance(external_config, dict) or not external_config.get("keyRef") or not external_config.get("apiKey"):
                    raise ValueError("External provider key reference is not configured")
                estimate_cents = _external_estimate(external_config)
            except (KeyError, TypeError, ValueError) as exc:
                raise HTTPException(status_code=503, detail="External provider is not configured") from exc
            if body.confirmedMaxCents != estimate_cents:
                raise HTTPException(status_code=409, detail="External estimate changed. Review and confirm the current estimate")
        grant = db.grant_for(member_id, body.tool)
        if grant is None:
            raise HTTPException(status_code=403, detail="An administrator must grant this coach access")
        allowed_types = set(grant["dataTypes"])
        if external and not grant.get("externalSummary"):
            raise HTTPException(status_code=403, detail="An administrator must grant external summary access")
        required = TOOL_DATA[body.tool]
        if not required.intersection(allowed_types) or not all(config["dataPermissions"].get(kind, False) for kind in required.intersection(allowed_types)):
            raise HTTPException(status_code=403, detail="Required data permission is disabled")
        try:
            payload = _project_payload(db_project(resolve_store(request)), body.setId, body.tool, body.rallyId)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        request_id = f"prv-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}-{member_id[:8]}"
        try:
            reserved = db.reserve(request_id, member_id, body.tool, body.setId, estimate_cents, required.intersection(allowed_types), estimate_cents, external)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        data_types = required.intersection(allowed_types)
        try:
            latest_db, latest_member_id = identity(request)
        except HTTPException:
            db.cancel(request_id, member_id)
            raise
        if latest_db.path != db.path or latest_member_id != member_id:
            db.cancel(request_id, member_id)
            raise HTTPException(status_code=401, detail="Club session changed before dispatch")
        if not db.dispatch(request_id, member_id, body.tool, data_types, external):
            raise HTTPException(status_code=409, detail="Provider access changed before dispatch")
        try:
            if external:
                result_text, actual_cents = OpenAIResponsesProvider(getattr(app.state, "openai_transport", None)).check(payload, external_config)
                response = {"result": result_text}
            else:
                response = SimulatedProvider().check(body.tool, payload)
                actual_cents = SIMULATED_ACTUAL_CENTS
        except (TimeoutError, httpx.HTTPError, RuntimeError, ValueError):
            db.timeout(request_id)
            raise HTTPException(status_code=504, detail="Provider result is unresolved. Reserved funds remain held for review")
        provider_name = "openai-responses" if external else "simulated"
        receipt = {"provider": provider_name, "model": external_config["model"] if external else None,
                   "estimatedCents": estimate_cents, "actualCents": actual_cents, "dataTypes": sorted(required.intersection(allowed_types))}
        db.finish(request_id, actual_cents, receipt)
        return {"requestId": request_id, "provider": provider_name, "model": external_config["model"] if external else None,
                "result": response["result"], "details": response, "receipt": receipt, "reservedCents": reserved["reservedCents"]}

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
