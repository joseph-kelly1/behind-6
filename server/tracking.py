"""Review-only local player tracking and skill evaluation routes."""

from __future__ import annotations

import json

from fastapi import FastAPI, HTTPException, Request

from vision.tracking import analyze

DEFAULT_SWITCHES = {"playerTracking": False, "jerseyReading": False, "skillSuggestions": False}
SETTINGS_KEY = "local_tracking_switches"


def _settings(store) -> dict:
    with store.connect() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (SETTINGS_KEY,)).fetchone()
    if row is None:
        return dict(DEFAULT_SWITCHES)
    try:
        value = json.loads(row["value"])
    except (TypeError, ValueError):
        return dict(DEFAULT_SWITCHES)
    return {key: bool(value.get(key, False)) for key in DEFAULT_SWITCHES}


def _save_settings(store, value: dict) -> dict:
    with store.connect() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)",
                     (SETTINGS_KEY, json.dumps(value, sort_keys=True)))
    return value


async def _read_json(request: Request) -> dict:
    try:
        return await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Request body must be valid JSON") from exc


def register_tracking_routes(app: FastAPI, resolve_store, require_access) -> None:
    @app.get("/api/tracking/settings")
    def tracking_settings(request: Request):
        require_access(request, "read")
        return {"enabled": _settings(resolve_store(request)), "reviewOnly": True}

    @app.patch("/api/tracking/settings")
    async def update_tracking_settings(request: Request):
        require_access(request, "admin")
        body = await _read_json(request)
        values = body.get("enabled") if isinstance(body, dict) else None
        if not isinstance(values, dict) or set(values) - set(DEFAULT_SWITCHES) or any(type(v) is not bool for v in values.values()):
            raise HTTPException(status_code=400, detail="enabled must contain tracking switch booleans")
        current = _settings(resolve_store(request))
        current.update(values)
        return {"enabled": _save_settings(resolve_store(request), current), "reviewOnly": True}

    @app.post("/api/tracking/evaluate")
    async def tracking_evaluate(request: Request):
        require_access(request, "review")
        body = await _read_json(request)
        enabled = _settings(resolve_store(request))
        if not any(enabled.values()):
            raise HTTPException(status_code=409, detail="Enable a local tracking switch before analysis")
        try:
            result = analyze(body, enabled)
        except (AttributeError, TypeError, ValueError, KeyError, OverflowError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if enabled["skillSuggestions"] and not enabled["playerTracking"]:
            result["notices"] = ["Player tracking is off. Skill suggestions are unavailable."]
        return result

    @app.get("/api/tracking/fixtures")
    def tracking_fixtures(request: Request):
        require_access(request, "read")
        from vision.tracking_fixtures import fixtures
        return {"fixtures": fixtures()}
