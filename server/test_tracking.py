from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from server.store import Store
from server.tracking import register_tracking_routes
from server.main import create_app
from vision.tracking_fixtures import fixtures


def client(tmp_path, role="coach"):
    app = FastAPI()
    store = Store(tmp_path, seed_sample=False)

    def resolve_store(_request):
        return store

    def require_access(_request: Request, action: str):
        if action == "admin" and role != "admin":
            raise HTTPException(403)
        if action == "review" and role not in {"admin", "coach"}:
            raise HTTPException(403)

    register_tracking_routes(app, resolve_store, require_access)
    return TestClient(app)


def test_settings_are_per_store_and_admin_only(tmp_path):
    a = client(tmp_path / "a")
    b = client(tmp_path / "b")
    assert a.get("/api/tracking/settings").json()["enabled"] == {
        "playerTracking": False, "jerseyReading": False, "skillSuggestions": False,
    }
    assert a.patch("/api/tracking/settings", json={"enabled": {"playerTracking": True}}).status_code == 403
    admin = client(tmp_path / "a", role="admin")
    assert admin.patch("/api/tracking/settings", json={"enabled": {"playerTracking": True, "jerseyReading": True}}).status_code == 200
    assert a.get("/api/tracking/settings").json()["enabled"]["playerTracking"] is True
    assert b.get("/api/tracking/settings").json()["enabled"]["playerTracking"] is False


def test_fixture_analysis_uses_observations_and_keeps_labels_out(tmp_path):
    http = client(tmp_path, role="admin")
    http.patch("/api/tracking/settings", json={"enabled": {
        "playerTracking": True, "jerseyReading": True, "skillSuggestions": True,
    }})
    fixture = fixtures()[0]
    result = http.post("/api/tracking/evaluate", json=fixture).json()
    assert result["reviewOnly"] is True
    assert [item["playerId"] for item in result["suggestions"]] == ["p1", "p2"]
    assert all("label" not in item and "truthPlayerId" not in item for item in result["suggestions"])
    assert result["evaluation"]["perSkill"]["attack"] == {
        "suggested": 1, "truePositive": 1, "falsePositive": 0, "labeledEvents": 1,
        "precision": 1.0, "coverage": 1.0, "misses": 0,
    }
    assert result["evaluation"]["perSkill"]["block"]["misses"] == 1
    assert result["identityEvaluation"] == {
        "labeledTracks": 2, "identified": 2, "truePositive": 2, "falsePositive": 0,
        "precision": 1.0, "coverage": 1.0, "misses": 0,
    }
    assert all("truthPlayerId" not in track for track in result["tracks"])


def test_labels_do_not_change_suggestions_and_switches_apply_before_work(tmp_path):
    http = client(tmp_path, role="admin")
    http.patch("/api/tracking/settings", json={"enabled": {
        "playerTracking": True, "jerseyReading": True, "skillSuggestions": True,
    }})
    fixture = fixtures()[0]
    first = http.post("/api/tracking/evaluate", json=fixture).json()
    fixture["labels"] = [{"eventId": "e1", "skill": "serve", "playerId": "p2"}]
    second = http.post("/api/tracking/evaluate", json=fixture).json()
    assert first["suggestions"] == second["suggestions"]
    http.patch("/api/tracking/settings", json={"enabled": {"jerseyReading": False}})
    no_jersey = http.post("/api/tracking/evaluate", json=fixtures()[0]).json()
    assert no_jersey["tracks"][0]["jerseyEvidence"] == {}
    assert no_jersey["suggestions"] == []

    http.patch("/api/tracking/settings", json={"enabled": {"jerseyReading": True, "playerTracking": False}})
    disabled_tracking = http.post("/api/tracking/evaluate", json=fixtures()[0]).json()
    assert disabled_tracking["tracks"] == []
    assert disabled_tracking["suggestions"] == []
    assert disabled_tracking["notices"] == ["Player tracking is off. Skill suggestions are unavailable."]


def test_conflicting_votes_follow_lineup_and_report_obstruction_reset(tmp_path):
    http = client(tmp_path, role="admin")
    http.patch("/api/tracking/settings", json={"enabled": {
        "playerTracking": True, "jerseyReading": True, "skillSuggestions": True,
    }})
    result = http.post("/api/tracking/evaluate", json=fixtures()[1]).json()
    assert any(track["jersey"] is None for track in result["tracks"])
    assert result["resets"][0]["reason"] == "observation_gap"
    assert result["evaluation"]["perSkill"]["serve"]["misses"] == 1


def test_equal_jersey_votes_stay_unknown_and_unlabeled_identity_is_unavailable(tmp_path):
    http = client(tmp_path, role="admin")
    http.patch("/api/tracking/settings", json={"enabled": {"playerTracking": True, "jerseyReading": True}})
    fixture = {
        "lineup": [{"id": "p1", "jersey": "7"}, {"id": "p2", "jersey": "8"}],
        "frames": [
            {"time": 0, "detections": [{"box": [0, 0, 20, 20], "jersey": "7", "jerseyConfidence": .8, "truthPlayerId": "p1"}]},
            {"time": .1, "detections": [{"box": [1, 0, 21, 20], "jersey": "8", "jerseyConfidence": .8, "truthPlayerId": "p1"}]},
        ],
        "events": [], "labels": [],
    }
    result = http.post("/api/tracking/evaluate", json=fixture).json()
    assert result["tracks"][0]["jersey"] is None
    assert result["identityEvaluation"]["precision"] is None
    assert result["identityEvaluation"]["coverage"] == 0
    fixture["frames"][0]["detections"][0].pop("truthPlayerId")
    fixture["frames"][1]["detections"][0].pop("truthPlayerId")
    result = http.post("/api/tracking/evaluate", json=fixture).json()
    assert result["identityEvaluation"]["precision"] is None
    assert result["identityEvaluation"]["coverage"] is None


def test_bad_inputs_return_400(tmp_path):
    http = client(tmp_path, role="admin")
    http.patch("/api/tracking/settings", json={"enabled": {"playerTracking": True}})
    for body in ([], {"frames": []}, {"frames": [{"detections": [1]}]},
                 {"frames": [{"detections": []}], "labels": ["bad"]}):
        assert http.post("/api/tracking/evaluate", json=body).status_code == 400
    assert http.post("/api/tracking/evaluate", content='{"frames":[{"detections":[{"box":[0,0,Infinity,1]}]}]}').status_code == 400
    assert http.post("/api/tracking/evaluate", content='{"frames":[{"detections":[]}],"events":[{"id":"x","radius":NaN}]}').status_code == 400
    assert http.post("/api/tracking/evaluate", json={"frames": [{"detections": []}], "events": [{"id": "x"}, {"id": "x"}]}).status_code == 400
    assert http.post("/api/tracking/evaluate", content="{").status_code == 400
    assert http.patch("/api/tracking/settings", content="{").status_code == 400


def test_main_app_registers_tracking_and_rejects_malformed_json(tmp_path):
    http = TestClient(create_app(Store(tmp_path, seed_sample=False)), raise_server_exceptions=False)
    assert http.get("/api/tracking/settings").status_code == 200
    assert http.post("/api/tracking/evaluate", content="{").status_code == 400
    assert http.patch("/api/tracking/settings", content="{").status_code == 400
