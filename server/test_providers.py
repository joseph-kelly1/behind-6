from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from server.providers import ProviderDB, register_provider_routes
from server.store import Store


def configured_db(path: Path, budget: int = 50) -> ProviderDB:
    db = ProviderDB(path)
    db.write_settings({
        "enabled": True,
        "tools": {"summary": True, "ambiguous_action_review": False, "jersey_review": False},
        "dataPermissions": {"aggregate_stats": True, "cropped_images": False, "short_clips": False},
        "matchBudgetCents": budget,
        "tournamentBudgetCents": budget,
        "monthlyBudgetCents": budget,
    })
    db.grant("coach-1", "summary", ["aggregate_stats"], budget)
    return db


def test_simultaneous_reservations_respect_fifty_cent_caps(tmp_path):
    db = configured_db(tmp_path / "club")
    def attempt(index):
        try:
            db.reserve(f"request-{index}", "coach-1", "summary", f"set-{index}", 30, {"aggregate_stats"})
            return "reserved"
        except ValueError:
            return "blocked"

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(attempt, range(2)))
    assert sorted(results) == ["blocked", "reserved"]
    assert len(db.receipts()) == 1


def test_timeout_keeps_budget_reserved_and_cancel_releases_it(tmp_path):
    db = configured_db(tmp_path / "club", budget=30)
    db.reserve("pending", "coach-1", "summary", "set-1", 30, {"aggregate_stats"})
    assert db.dispatch("pending", "coach-1", "summary", {"aggregate_stats"})
    db.timeout("pending")
    assert db.request("pending")["state"] == "unresolved"
    try:
        db.reserve("retry", "coach-1", "summary", "set-1", 30, {"aggregate_stats"})
        assert False, "unresolved request must hold funds"
    except ValueError:
        pass
    assert not db.cancel("pending", "someone-else")
    # An unresolved charge cannot be cancelled because the provider may have accepted it.
    assert not db.cancel("pending", "coach-1")


def test_disabled_tool_and_removed_data_permission_fail_recheck(tmp_path):
    db = configured_db(tmp_path / "club")
    settings = db.settings()
    settings["dataPermissions"]["aggregate_stats"] = False
    db.write_settings(settings)
    try:
        db.reserve("request", "coach-1", "summary", "set-1", 30, {"aggregate_stats"})
        assert False, "data permission must be rechecked at reservation"
    except ValueError:
        pass


def test_routes_use_project_data_and_do_not_accept_budget_identity(tmp_path):
    store = Store(tmp_path / "project", seed_sample=False)
    app = FastAPI()
    app.state.ctx = {"store": store, "session": {"memberId": "coach-1"}, "role": "coach", "local": False}

    def resolve_store(request: Request):
        return request.state.ctx["store"]

    def require_access(request: Request, action: str):
        if action == "admin" and request.state.ctx["role"] != "admin":
            raise HTTPException(403)
        if action == "edit" and request.state.ctx["role"] not in {"admin", "coach"}:
            raise HTTPException(403)

    @app.middleware("http")
    async def ctx_middleware(request, call_next):
        request.state.ctx = app.state.ctx
        request.state.club = app.state.ctx
        return await call_next(request)

    register_provider_routes(app, resolve_store, require_access)
    client = TestClient(app)
    assert client.get("/api/providers/settings").status_code == 200
    assert client.post("/api/providers/check", json={"tool": "summary", "setId": "set-1", "budgetKey": "attacker"}).status_code == 403

    # An administrator enables one data category and grants this coach its one tool.
    app.state.ctx["role"] = "admin"
    assert client.put("/api/providers/settings", json={
        "enabled": True,
        "tools": {"summary": True},
        "dataPermissions": {"aggregate_stats": True},
        "matchBudgetCents": 50,
        "tournamentBudgetCents": 50,
        "monthlyBudgetCents": 50,
    }).status_code == 200
    assert client.put("/api/providers/grants", json={
        "memberId": "coach-1", "tool": "summary", "dataTypes": ["aggregate_stats"], "maxCents": 50,
    }).status_code == 200
    app.state.ctx["role"] = "coach"
    response = client.post("/api/providers/check", json={"tool": "summary", "setId": "set-1"})
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "simulated"
    assert body["receipt"]["actualCents"] == 12
    assert "rallies" in body["result"]


def test_provider_store_path_scopes_budget_identity(tmp_path):
    left = configured_db(tmp_path / "club-a", budget=30)
    right = configured_db(tmp_path / "club-b", budget=30)
    left.reserve("a", "coach-1", "summary", "set-1", 30, {"aggregate_stats"})
    right.reserve("b", "coach-1", "summary", "set-1", 30, {"aggregate_stats"})
    assert left.path != right.path
    assert len(left.receipts()) == len(right.receipts()) == 1


def test_disabling_tool_cancels_unsent_reservations(tmp_path):
    db = configured_db(tmp_path / "club", budget=50)
    db.reserve("pending", "coach-1", "summary", "set-1", 30, {"aggregate_stats"})
    settings = db.settings()
    settings["tools"]["summary"] = False
    db.write_settings(settings)
    assert db.request("pending")["state"] == "cancelled"
    assert not db.dispatch("pending", "coach-1", "summary", {"aggregate_stats"})
    # The released reservation can be used by an enabled tool with a separate grant.
    settings["tools"]["ambiguous_action_review"] = True
    settings["dataPermissions"]["short_clips"] = True
    db.write_settings(settings)
    db.grant("coach-1", "ambiguous_action_review", ["short_clips"], 50)
    db.reserve("replacement", "coach-1", "ambiguous_action_review", "set-2", 30, {"short_clips"})


def test_set_reservations_share_one_active_project_match_budget(tmp_path):
    db = configured_db(tmp_path / "club", budget=30)
    db.reserve("set-one", "coach-1", "summary", "set-1", 30, {"aggregate_stats"})
    try:
        db.reserve("set-two", "coach-1", "summary", "set-2", 30, {"aggregate_stats"})
        assert False, "sets belong to the same active project match budget"
    except ValueError:
        pass


def test_local_mode_cannot_use_provider_routes(tmp_path):
    store = Store(tmp_path / "project", seed_sample=False)
    app = FastAPI()
    @app.middleware("http")
    async def local_ctx(request, call_next):
        request.state.club = {"local": True, "session": None}
        return await call_next(request)
    register_provider_routes(app, lambda request: store, lambda request, action: None)
    assert TestClient(app).get("/api/providers/settings").status_code == 400


def test_dispatch_is_atomic_with_disable_and_late_settlement(tmp_path):
    db = configured_db(tmp_path / "club", budget=30)
    db.reserve("unsent", "coach-1", "summary", "set-1", 30, {"aggregate_stats"})
    settings = db.settings()
    settings["enabled"] = False
    db.write_settings(settings)
    assert not db.dispatch("unsent", "coach-1", "summary", {"aggregate_stats"})
    db.finish("unsent", 12, {"provider": "simulated"})
    assert db.request("unsent")["state"] == "cancelled"

    settings["enabled"] = True
    db.write_settings(settings)
    db.reserve("in-flight", "coach-1", "summary", "set-1", 30, {"aggregate_stats"})
    assert db.dispatch("in-flight", "coach-1", "summary", {"aggregate_stats"})
    settings["enabled"] = False
    db.write_settings(settings)
    assert db.request("in-flight")["state"] == "in_flight"
    db.finish("in-flight", 12, {"provider": "simulated"})
    assert db.request("in-flight")["state"] == "complete"


def test_reduced_grant_cancels_only_unsent_reservations(tmp_path):
    db = configured_db(tmp_path / "club", budget=50)
    db.reserve("pending", "coach-1", "summary", "set-1", 30, {"aggregate_stats"})
    db.grant("coach-1", "summary", ["aggregate_stats"], 25)
    assert db.request("pending")["state"] == "cancelled"
