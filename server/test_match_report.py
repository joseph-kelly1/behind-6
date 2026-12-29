from pathlib import Path

from fastapi.testclient import TestClient

from scoring.match_stats import match_stats
from scoring.rotations import walk_set
from server.main import create_app
from server.store import Store
from server.vision_bridge import process_sample_dir


def make_client(tmp_path: Path) -> TestClient:
    store = Store(tmp_path / "data", sample_dir=process_sample_dir())
    return TestClient(create_app(store))


def test_old_report_stays_compatible_and_rows_gain_walk_fields(tmp_path):
    client = make_client(tmp_path)
    project = client.get("/api/project").json()
    report = client.get("/api/report", params={"setId": "set-1"}).json()
    walked = walk_set(project["sets"][0], project)
    assert report["homeScore"] == walked["homeScore"]
    assert report["awayScore"] == walked["awayScore"]
    assert report["rows"][0]["rallyId"] == "r1"
    assert report["rows"][0]["homeScore"] == 0
    assert report["rows"][0]["server"] == "home"
    assert report["rows"][0]["homeLineup"] == project["sets"][0]["homeLineup"]
    assert report["rows"][0]["serverPlayerId"] == project["sets"][0]["homeLineup"][0]
    assert "stats" in report
    assert isinstance(report["stats"], list)


def test_match_report_keeps_full_scores_and_returns_stats_unchanged(tmp_path):
    client = make_client(tmp_path)
    project = client.get("/api/project").json()
    full = client.get("/api/match-report").json()
    assert [item["id"] for item in full["sets"]] == ["set-1", "set-2"]
    walked = walk_set(project["sets"][0], project)
    assert full["sets"][0]["homeScore"] == walked["homeScore"]
    assert full["sets"][0]["awayScore"] == walked["awayScore"]
    assert full["sets"][0]["complete"] is False
    assert full["sets"][0]["conflicts"] == []
    assert len(full["sets"][0]["rows"]) == 10
    assert full["stats"] == match_stats(
        project, set_id=None, rotation_team="home", rotation=None
    )
    assert [row["rotation"] for row in full["stats"]["rotationRows"]] == [1, 2, 3, 4, 5, 6]
    for team in full["stats"]["teams"]:
        if team["attackAttempts"] == 0:
            assert team["attackHittingPct"] is None

    one = client.get("/api/match-report", params={"setId": "set-1"}).json()
    assert [item["id"] for item in one["sets"]] == ["set-1"]
    assert one["stats"] == match_stats(
        project, set_id="set-1", rotation_team="home", rotation=None
    )
    missing = client.get("/api/match-report", params={"setId": "nope"})
    assert missing.status_code == 404


def test_match_report_filters_stats_by_reference_rotation_and_keeps_rows(tmp_path):
    client = make_client(tmp_path)
    project = client.get("/api/project").json()
    filtered = client.get(
        "/api/match-report",
        params={"rotationTeam": "home", "rotation": 4},
    ).json()
    unfiltered = client.get("/api/match-report").json()
    assert filtered["sets"][0]["homeScore"] == unfiltered["sets"][0]["homeScore"]
    assert filtered["sets"][0]["rows"] == unfiltered["sets"][0]["rows"]
    assert filtered["stats"] == match_stats(
        project, set_id=None, rotation_team="home", rotation=4
    )
    assert filtered["stats"]["rotation"] == 4
    assert filtered["stats"]["rotationTeam"] == "home"
    assert filtered["stats"]["rotationRows"] == unfiltered["stats"]["rotationRows"]
    home_four = next(row for row in filtered["stats"]["rotationRows"] if row["rotation"] == 4)
    assert filtered["stats"]["players"] == home_four["players"]
    assert filtered["stats"]["teams"] == home_four["teams"]

    away_ref = client.get(
        "/api/match-report",
        params={"setId": "set-1", "rotationTeam": "away", "rotation": 2},
    ).json()
    assert away_ref["stats"] == match_stats(
        project, set_id="set-1", rotation_team="away", rotation=2
    )
    assert away_ref["stats"]["rotationTeam"] == "away"
    assert [item["id"] for item in away_ref["sets"]] == ["set-1"]

    bad_team = client.get("/api/match-report", params={"rotationTeam": "near"})
    assert bad_team.status_code == 400
    bad_rotation = client.get("/api/match-report", params={"rotation": 7})
    assert bad_rotation.status_code == 400


def test_web_stage_two_edits_save_and_recompute_conflicts(tmp_path):
    client = make_client(tmp_path)
    project = client.get("/api/project").json()
    project["rubricVersion"] = "club-2026"
    project["sets"][0]["homeSetters"] = [3]
    project["sets"][0]["changes"] = [
        {"id": "sw-1", "rallyId": "r8", "kind": "switch"},
        {
            "id": "cp-1",
            "rallyId": "r8",
            "kind": "checkpoint",
            "homeScore": 1,
            "awayScore": 0,
        },
        {
            "id": "sub-keep",
            "rallyId": "r1",
            "kind": "substitution",
            "team": "home",
            "slot": 1,
            "playerId": "h7",
        },
    ]
    project["sets"][0]["rallies"][0]["cause"] = "attackError"
    project["sets"][0]["rallies"][0]["contacts"][0]["type"] = "jump"
    saved = client.put("/api/project", json=project)
    assert saved.status_code == 200
    body = saved.json()
    assert body["sets"][0]["changes"][2]["playerId"] == "h7"
    assert body["sets"][0]["rallies"][0]["id"] == "r1"
    report = client.get("/api/match-report", params={"setId": "set-1"}).json()
    replay_row = next(row for row in report["sets"][0]["rows"] if row["rallyId"] == "r8")
    assert replay_row["near"] == "away"
    assert replay_row["homeLineup"][0] == body["sets"][0]["homeLineup"][0]
    assert report["sets"][0]["conflicts"]
    assert report["stats"]["rubricVersion"] == "club-2026"


def test_match_report_returns_rules_warnings_without_changing_scores(tmp_path):
    client = make_client(tmp_path)
    project = client.get("/api/project").json()
    before = client.get("/api/match-report").json()
    assert before["warnings"] == []
    project["sets"][0]["complete"] = True
    project["rules"] = {"pointsToWinSet": 25, "winBy": 2}
    assert client.put("/api/project", json=project).status_code == 200
    report = client.get("/api/match-report", params={"setId": "set-1"}).json()
    assert [row["code"] for row in report["warnings"]] == ["setEndedEarly"]
    assert report["sets"][0]["homeScore"] == before["sets"][0]["homeScore"]
    project = client.get("/api/project").json()
    project["rules"] = {"winBy": "two"}
    assert client.put("/api/project", json=project).status_code == 400
