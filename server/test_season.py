import copy
import json
import os
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.testclient import TestClient

from scoring.match_stats import match_stats
from scoring.season import season_report
from server.season import register_season_routes
from server.store import Store

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "season"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_client(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("BEHIND6_DATA", str(data_dir))
    store = Store(Path(os.environ["BEHIND6_DATA"]), seed_sample=False)
    app = FastAPI()
    app.state.store = store
    register_season_routes(app, lambda request: request.app.state.store, lambda request, action: None)
    return TestClient(app), store


def test_multi_import_is_idempotent_tournament_scoped_and_never_changes_active_project(tmp_path, monkeypatch):
    client, store = make_client(tmp_path, monkeypatch)
    original = store.get_project()
    first, second = fixture("tournament-match-a.json"), fixture("tournament-match-b.json")
    for project in (first, second):
        for set_obj in project["sets"]:
            assert set(set_obj["homeLineup"]) <= {player["id"] for player in project["home"]["players"]}
            assert set(set_obj["awayLineup"]) <= {player["id"] for player in project["away"]["players"]}
    payload = {"tournament": "North Shore Invitational", "imports": [
        {"project": first, "sourceName": "match-a.json", "matchKey": "game-a"},
        {"project": second, "sourceName": "match-b.json", "matchKey": "game-b"},
    ]}
    imported = client.post("/api/season/import", json=payload)
    assert imported.status_code == 200
    assert imported.json()["imported"] == ["game-a", "game-b"]
    assert imported.json()["matchCount"] == 2
    assert imported.json()["tournaments"][0]["name"] == "North Shore Invitational"
    assert client.post("/api/season/import", json=payload).json()["skipped"] == ["game-a", "game-b"]
    assert store.get_project() == original
    exported = client.post("/api/season/export").json()
    restored = client.post("/api/season/restore", json=exported)
    assert restored.status_code == 200
    assert restored.json()["matchCount"] == 2
    assert all(item["project"]["sets"][0]["videoId"] is None for item in exported["entries"])


def test_import_same_key_updates_snapshot_without_double_counting(tmp_path, monkeypatch):
    client, _store = make_client(tmp_path, monkeypatch)
    project = fixture("tournament-match-a.json")
    body = {"tournament": "Invitational", "imports": [{"project": project, "matchKey": "game-a"}]}
    client.post("/api/season/import", json=body)
    original_id = client.post("/api/season/export").json()["entries"][0]["id"]
    changed = copy.deepcopy(project)
    changed["name"] = "Reviewed name"
    response = client.post("/api/season/import", json={**body, "imports": [{"project": changed, "matchKey": "game-a"}]})
    assert response.json()["updated"] == ["game-a"]
    assert response.json()["matchCount"] == 1
    assert response.json()["report"]["matches"][0]["name"] == "Reviewed name"
    assert client.post("/api/season/export").json()["entries"][0]["id"] == original_id


def test_current_project_is_included_and_updated_by_fixed_key(tmp_path, monkeypatch):
    client, store = make_client(tmp_path, monkeypatch)
    project = fixture("tournament-match-a.json")
    with store.connect() as conn:
        conn.execute("INSERT INTO project (id, body) VALUES (1, ?)", (json.dumps(project),))
    body = {"tournament": "Current", "imports": [], "updateCurrentProject": True}
    first = client.post("/api/season/import", json=body).json()
    assert first["matchCount"] == 1
    project = store.get_project()
    project["name"] = "Current changed"
    with store.connect() as conn:
        conn.execute("UPDATE project SET body = ? WHERE id = 1", (json.dumps(project),))
    updated = client.post("/api/season/import", json=body).json()
    assert updated["updated"] == ["current-project"]
    assert updated["matchCount"] == 1


def test_stats_use_verified_match_stats_and_keep_ambiguous_names_separate(tmp_path):
    first, second = fixture("tournament-match-a.json"), fixture("tournament-match-b.json")
    # Non Latin names stay intact. Same names do not merge unless an identity is explicit.
    first["home"]["players"][1]["name"] = "山田 花子"
    second["home"]["players"][1]["name"] = "山田 花子"
    entries = [{"id": "one", "matchKey": "one", "project": first}, {"id": "two", "matchKey": "two", "project": second}]
    report = season_report(entries)
    matching = [row for row in report["players"] if row["name"] == "山田 花子"]
    assert len(matching) == 2
    assert first["home"]["players"][0]["id"] == first["away"]["players"][0]["id"]
    first["home"]["name"], first["away"]["name"] = "東京", "大阪"
    non_latin = season_report([{"id": "one", "matchKey": "one", "project": first}])
    same_ids = [row for row in non_latin["players"] if "same-id" in row["playerKey"]]
    assert len(same_ids) == 2
    assert same_ids[0]["playerKey"] != same_ids[1]["playerKey"]
    # The same local roster ID exists on opposite sides and stays team scoped.
    same_ids = [row for row in report["players"] if "same-id" in row["playerKey"]]
    assert len(same_ids) == 4  # Same IDs stay separate by side and match.
    for match, project in zip(report["matches"], (first, second)):
        assert match["stats"]["players"] == match_stats(project)["players"]


def test_aliases_merge_players_only_when_explicit_and_unknown_contact_stays_unknown():
    first = fixture("tournament-match-a.json")
    second = fixture("tournament-match-b.json")
    first["home"]["players"][1]["identityId"] = "id:hana"
    second["home"]["players"][1]["identityId"] = "id:hana"
    first["sets"][0]["rallies"][0]["contacts"].append({
        "id": "unknown-extra", "time": 2.4, "team": "home", "playerId": None,
        "skill": "attack", "outcome": "kill", "grade": "", "phase": "", "origin": None, "end": None, "nextId": None,
    })
    entries = [{"id": "one", "matchKey": "one", "project": first}, {"id": "two", "matchKey": "two", "project": second}]
    report = season_report(entries)
    hana = next(row for row in report["players"] if row["playerKey"] == "identity:id:hana")
    assert hana["matches"] == 2
    home_unknown = [row for row in report["players"] if row["name"] == "Unknown" and row["team"] == "North Shore"]
    assert any(row["stats"].get("attackAttempts", 0) > 0 for row in home_unknown)
    assert hana["stats"]["attackAttempts"] == sum(
        next(row for row in match_stats(project)["players"] if row["playerId"] == "h2")["attackAttempts"]
        for project in (first, second)
    )


def test_invalid_project_and_role_fail_closed(tmp_path, monkeypatch):
    client, _store = make_client(tmp_path, monkeypatch)
    denied = FastAPI()
    store = Store(tmp_path / "denied", seed_sample=False)
    register_season_routes(denied, lambda _request: store, lambda _request, action: (_raise_for_edit(action)))
    bad = client.post("/api/season/import", json={"imports": [{"project": {}}]})
    assert bad.status_code == 400
    response = TestClient(denied).post("/api/season/import", json={"imports": []})
    assert response.status_code == 403


def test_distinct_match_keys_for_same_project_get_unique_ids_and_restore(tmp_path, monkeypatch):
    client, _store = make_client(tmp_path, monkeypatch)
    project = fixture("tournament-match-a.json")
    result = client.post("/api/season/import", json={
        "tournament": "Invitational",
        "imports": [
            {"project": project, "matchKey": "one"},
            {"project": project, "matchKey": "two"},
        ],
    })
    assert result.status_code == 200
    bundle = client.post("/api/season/export").json()
    assert len({entry["id"] for entry in bundle["entries"]}) == 2
    assert client.post("/api/season/restore", json=bundle).status_code == 200


def test_player_aliases_can_be_saved_and_unlinked_without_unknown_credit(tmp_path, monkeypatch):
    client, _store = make_client(tmp_path, monkeypatch)
    project = fixture("tournament-match-a.json")
    client.post("/api/season/import", json={"tournament": "Invitational", "imports": [{"project": project, "matchKey": "game-a"}]})
    alias_key = "game-a:home:h2"
    linked = client.post("/api/season/import", json={"tournament": "Invitational", "imports": [], "playerAliases": {alias_key: "club-player-17"}})
    assert any(row["playerKey"] == "club-player-17" for row in linked.json()["report"]["players"])
    unlinked = client.post("/api/season/import", json={"tournament": "Invitational", "imports": [], "playerAliases": {alias_key: None}})
    assert not any(row["playerKey"] == "club-player-17" for row in unlinked.json()["report"]["players"])


def test_report_sorts_mixed_dates_and_preserves_fractional_block_shares():
    project = fixture("tournament-match-a.json")
    fake_stats = {"players": [{"team": "home", "playerId": "h1", "blockShares": 0.5,
                                "attackAttempts": 0, "attackKills": 0, "attackErrors": 0}]}
    entry = {"id": "one", "matchKey": "one", "project": project, "playedAt": None}
    with patch("scoring.season.match_stats", return_value=fake_stats):
        report = season_report([
            entry,
            {**entry, "id": "two", "matchKey": "two", "playedAt": "2026-12-20"},
        ])
    assert [match["id"] for match in report["matches"]] == ["one", "two"]
    assert sum(player["stats"].get("blockShares", 0) for player in report["players"]) == 1.0


def test_restore_rejects_bad_identity_and_mixed_played_at_before_writing(tmp_path, monkeypatch):
    client, _store = make_client(tmp_path, monkeypatch)
    project = fixture("tournament-match-a.json")
    entry = {"id": "game-one", "matchKey": "game-one", "tournament": "Invitational", "playedAt": None,
             "digest": "stale", "project": project}
    base = {"format": "behind6-season", "version": 1, "entries": [entry], "aliases": {}}
    assert client.post("/api/season/restore", json=base).status_code == 200
    for bad in (
        {**base, "entries": [{**entry, "id": None}]},
        {**base, "entries": [entry, {**entry, "matchKey": "game-two"}]},
        {**base, "entries": [{**entry, "playedAt": 3}]},
        {**base, "entries": [entry, entry]},
        {**base, "entries": [{**entry, "tournament": " "}]},
        {**base, "aliases": None},
    ):
        assert client.post("/api/season/restore", json=bad).status_code == 400
        assert client.get("/api/season").json()["matchCount"] == 1
    mixed = {**base, "entries": [entry, {**entry, "id": "game-two", "matchKey": "game-two", "playedAt": "2026-12-20"}]}
    assert client.post("/api/season/restore", json=mixed).status_code == 200


def _raise_for_edit(action):
    if action == "edit":
        raise HTTPException(status_code=403, detail="Coach required")
