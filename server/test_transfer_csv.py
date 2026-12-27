import csv
import io
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from fixtures.sample import sample_project
from scoring.match_stats import match_stats
from server.store import Store
from server.transfer import register_transfer_routes
from server.transfer_csv import build_export_csv, csv_safe
from server.vision_bridge import process_sample_dir


def make_store(tmp_path: Path) -> Store:
    return Store(tmp_path / "data", sample_dir=process_sample_dir())


def make_client(store: Store, allowed: set[str] | None = None) -> TestClient:
    app = FastAPI()
    rights = {"export", "admin"} if allowed is None else allowed

    def resolve_store(request: Request):
        return store

    def require_access(request: Request, action: str):
        if action not in rights:
            raise HTTPException(status_code=403, detail="Forbidden")

    register_transfer_routes(app, resolve_store, require_access)
    return TestClient(app)


def _parse_sections(text: str) -> dict[str, list[dict]]:
    sections: dict[str, list[dict]] = {}
    current = None
    header = None
    reader = csv.reader(io.StringIO(text))
    for row in reader:
        if not row:
            current = None
            header = None
            continue
        if row[0] == "recordType":
            header = row
            current = None
            continue
        if header is None:
            continue
        record = dict(zip(header, row))
        kind = record.get("recordType") or row[0]
        sections.setdefault(kind, []).append(record)
    return sections


def test_csv_safe_blocks_formulas_and_keeps_negative_numbers():
    assert csv_safe("=1+1") == "'=1+1"
    assert csv_safe("+cmd") == "'+cmd"
    assert csv_safe("@SUM(A1)") == "'@SUM(A1)"
    assert csv_safe("-2+3") == "'-2+3"
    assert csv_safe("-0.125") == "-0.125"
    assert csv_safe(".313") == ".313"
    assert csv_safe("Maya Chen") == "Maya Chen"


def test_csv_matches_match_stats_and_includes_rotation_rows(tmp_path):
    store = make_store(tmp_path)
    project = store.get_project()
    text = build_export_csv(project, set_id="set-1", rotation_team="home", rotation=4)
    sections = _parse_sections(text)
    stats = match_stats(project, set_id="set-1", rotation_team="home", rotation=4)
    home = next(row for row in stats["teams"] if row["team"] == "home")
    exported_home = next(row for row in sections["team"] if row["team"] == "home")
    assert int(exported_home["attackAttempts"]) == home["attackAttempts"]
    assert int(exported_home["digs"]) == home["digs"]
    assert exported_home["attackHittingPctDisplay"] == (home["attackHittingPctDisplay"] or "")
    player = next(row for row in stats["players"] if row["playerId"] == "h1")
    exported_player = next(row for row in sections["player"] if row["playerId"] == "h1")
    assert int(exported_player["serveAttempts"]) == player["serveAttempts"]
    assert exported_player["playerName"] == "Maya Chen"
    assert {int(row["rotation"]) for row in sections["rotationTeam"]} == {1, 2, 3, 4, 5, 6}
    assert sections["walk"]
    assert sections["walk"][0]["rallyId"] == "r1"
    assert sections["walk"][0]["homeRotation"]
    meta = {row["field"]: row["value"] for row in sections["meta"]}
    assert meta["rotation"] == "4"
    assert meta["setId"] == "set-1"


def test_export_route_filters_permissions_and_formula_names(tmp_path):
    store = make_store(tmp_path)
    client = make_client(store)
    project = store.get_project()
    project["home"]["players"][0]["name"] = "=HACK"
    saved = store.put_project(project)
    response = client.get("/api/export.csv", params={"setId": "set-1", "rotationTeam": "away"})
    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "'=HACK" in response.text
    stats = match_stats(saved, set_id="set-1", rotation_team="away", rotation=None)
    sections = _parse_sections(response.text)
    home = next(row for row in stats["teams"] if row["team"] == "home")
    exported = next(row for row in sections["team"] if row["team"] == "home")
    assert int(exported["pointsScored"]) == home["pointsScored"]
    missing = client.get("/api/export.csv", params={"setId": "nope"})
    assert missing.status_code == 404
    bad_team = client.get("/api/export.csv", params={"rotationTeam": "near"})
    assert bad_team.status_code == 400
    bad_rotation = client.get("/api/export.csv", params={"rotation": 9})
    assert bad_rotation.status_code == 400
    denied = make_client(store, allowed=set())
    blocked = denied.get("/api/export.csv")
    assert blocked.status_code == 403


def test_sample_project_csv_covers_six_skills():
    project = sample_project({"set-1": "vid_sample", "set-2": "vid_sample"})
    text = build_export_csv(project)
    sections = _parse_sections(text)
    player = next(row for row in sections["player"] if row["playerId"] == "h1")
    for key in (
        "attackAttempts",
        "serveAttempts",
        "receptionAttempts",
        "setAttempts",
        "digs",
        "blockSolos",
    ):
        assert key in player
