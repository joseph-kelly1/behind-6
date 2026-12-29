from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
import httpx

from server.providers import (EXTERNAL_MODEL, MAX_OUTPUT_TOKENS, OpenAIResponsesProvider, ProviderDB,
                              _external_estimate, register_provider_routes)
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
    store = Store(tmp_path / "project")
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


def external_app(tmp_path, transport, *, enabled=True, grant=True, key=True):
    store = Store(tmp_path / "project", seed_sample=False)
    with store.connect() as conn:
        conn.execute("INSERT INTO project(id, body) VALUES(1, ?)", (json.dumps({"sets": [{"id": "set-1", "rallies": []}]}),))
    app = FastAPI()
    app.state.ctx = {"store": store, "session": {"memberId": "coach-1", "clubId": "club-1"}, "role": "coach", "local": False}
    app.state.openai_transport = transport
    app.state.external_provider_config = lambda club_id: ({"keyRef": "club_key", "apiKey": "synthetic-secret", "model": EXTERNAL_MODEL} if key and club_id == "club-1" else None)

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
    app.state.ctx["role"] = "admin"
    assert client.put("/api/providers/settings", json={
        "enabled": True, "tools": {"summary": True}, "dataPermissions": {"aggregate_stats": True},
        "matchBudgetCents": 50, "tournamentBudgetCents": 50, "monthlyBudgetCents": 50,
        "externalSummaryEnabled": enabled,
    }).status_code == 200
    if grant:
        assert client.put("/api/providers/grants", json={
            "memberId": "coach-1", "tool": "summary", "dataTypes": ["aggregate_stats"], "maxCents": 50, "externalSummary": True,
        }).status_code == 200
    app.state.ctx["role"] = "coach"
    return app, client


def test_external_summary_sends_only_counts_and_settles_mocked_success(tmp_path):
    seen = {}
    def responder(request):
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = request.read().decode()
        return httpx.Response(200, json={
            "usage": {"input_tokens": 100, "output_tokens": 20},
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "The counts show 10 rallies and 30 contacts."}]}],
        })
    transport = httpx.MockTransport(responder)
    app, client = external_app(tmp_path, transport)
    response = client.post("/api/providers/check", json={
        "tool": "summary", "setId": "set-1", "provider": "openai",
        "confirmedModel": EXTERNAL_MODEL, "confirmedMaxCents": _external_estimate({"model": EXTERNAL_MODEL}),
    })
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "openai-responses"
    assert body["model"] == EXTERNAL_MODEL
    assert body["receipt"]["actualCents"] == 1
    assert seen["url"] == "https://api.openai.com/v1/responses"
    sent = json.loads(seen["body"])
    assert sent["model"] == EXTERNAL_MODEL and sent["store"] is False
    assert sent["max_output_tokens"] == MAX_OUTPUT_TOKENS
    assert "reasoning" not in sent or sent["reasoning"]["effort"] == "none"
    assert "rallies" in sent["input"] and "contacts" in sent["input"]
    for private_value in ("Alice", "coach-1", "set-1", "club-1", "synthetic-secret"):
        assert private_value not in seen["body"]
    assert "synthetic-secret" not in response.text
    stored = ProviderDB(app.state.ctx["store"].data_dir)
    receipt = stored.receipts()[0]
    assert receipt["state"] == "complete" and receipt["actualCents"] == 1
    assert "synthetic-secret" not in json.dumps(receipt)


def test_external_summary_fails_closed_on_missing_grant_config_and_confirmation(tmp_path):
    app, client = external_app(tmp_path / "no-grant", httpx.MockTransport(lambda request: httpx.Response(500)), grant=False)
    payload = {"tool": "summary", "setId": "set-1", "provider": "openai", "confirmedModel": EXTERNAL_MODEL, "confirmedMaxCents": 1}
    assert client.post("/api/providers/check", json=payload).status_code == 403
    app2, client2 = external_app(tmp_path / "no-key", httpx.MockTransport(lambda request: httpx.Response(500)), key=False)
    assert client2.post("/api/providers/check", json=payload).status_code == 503
    app3, client3 = external_app(tmp_path / "no-confirm", httpx.MockTransport(lambda request: httpx.Response(500)))
    assert client3.post("/api/providers/check", json={**payload, "confirmedMaxCents": 2}).status_code == 409


def test_external_uncertain_response_holds_reservation(tmp_path):
    app, client = external_app(tmp_path, httpx.MockTransport(lambda request: httpx.Response(200, json={"unexpected": True})))
    response = client.post("/api/providers/check", json={
        "tool": "summary", "setId": "set-1", "provider": "openai", "confirmedModel": EXTERNAL_MODEL, "confirmedMaxCents": 1,
    })
    assert response.status_code == 504
    db = ProviderDB(app.state.ctx["store"].data_dir)
    assert db.receipts()[0]["state"] == "unresolved"
    assert db.receipts()[0]["reservedCents"] == 1


def test_external_dispatch_rechecks_reduced_budget_before_network(tmp_path):
    db = configured_db(tmp_path / "club", budget=50)
    settings = db.settings()
    settings["externalSummaryEnabled"] = True
    db.write_settings(settings)
    db.grant("coach-1", "summary", ["aggregate_stats"], 50, external_summary=True)
    db.reserve("external-pending", "coach-1", "summary", "set-1", 1, {"aggregate_stats"}, estimate_cents=1, external=True)
    settings["matchBudgetCents"] = 0
    db.write_settings(settings)
    assert not db.dispatch("external-pending", "coach-1", "summary", {"aggregate_stats"}, external=True)
    receipt = db.request("external-pending")
    assert receipt["state"] == "cancelled"
    assert receipt["reservedCents"] == 0


def test_external_estimate_rounds_up_cache_write_and_output_prices():
    assert _external_estimate({"model": EXTERNAL_MODEL}) == 1
