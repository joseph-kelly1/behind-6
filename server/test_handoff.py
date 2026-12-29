"""Automated synthetic-data check for a club's computer handoff."""

import csv
import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from scoring.match_stats import match_stats
from scoring.season import season_report
from server.auth import COOKIE_NAME
from server.providers import ProviderDB
from server.store import Store
from server.vision_bridge import process_sample_dir
from e2e.make_synthetic import write_cfr

ORIGIN = {"Origin": "http://testserver"}
SEASON_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "season"


def _new_club(path: Path, name: str) -> tuple[TestClient, Store, dict]:
    store = Store(path, sample_dir=process_sample_dir())
    from server.main import create_app

    client = TestClient(create_app(store))
    response = client.post(
        "/api/club/setup",
        json={"clubName": name, "name": "Admin", "password": "synthetic-pass-1"},
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    assert response.cookies.get(COOKIE_NAME)
    return client, store, response.json()


def _csv_sections(text: str) -> dict[str, list[dict[str, str]]]:
    result: dict[str, list[dict[str, str]]] = {}
    header = None
    for row in csv.reader(io.StringIO(text)):
        if not row:
            header = None
        elif row[0] == "recordType":
            header = row
        elif header is not None:
            record = dict(zip(header, row))
            result.setdefault(record.get("recordType", row[0]), []).append(record)
    return result


def _corrupt_project_member(archive_bytes: bytes) -> bytes:
    source = zipfile.ZipFile(io.BytesIO(archive_bytes))
    output = io.BytesIO()
    with source, zipfile.ZipFile(output, "w") as target:
        for info in source.infolist():
            payload = source.read(info)
            if info.filename.endswith("project.json"):
                payload = payload.replace(b"Harbor source", b"Damaged source", 1)
            target.writestr(info, payload)
    return output.getvalue()


def test_synthetic_computer_handoff_roundtrip(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BEHIND6_DATA", str(tmp_path / "unused-import-safe-default"))
    source, source_store, _source_session = _new_club(tmp_path / "source-data", "Harbor source")
    destination, destination_store, destination_session = _new_club(
        tmp_path / "destination-data", "Lakeside destination"
    )
    assert source_store.data_dir != destination_store.data_dir
    assert source_store.db_path != destination_store.db_path
    generated_clip = tmp_path / "distinct-synthetic-clip.mp4"
    write_cfr(generated_clip, seconds=2.0, fps=12)
    uploaded = source.post(
        "/api/video", files={"file": (generated_clip.name, generated_clip.read_bytes(), "video/mp4")}
    )
    assert uploaded.status_code == 200, uploaded.text
    uploaded_video_id = uploaded.json()["videoId"]

    # Give the source its own members, policy and provider grant. Restore must not
    # replace the destination's club database or copy provider state.
    source_coach = source.post(
        "/api/members",
        json={"name": "Source Coach", "password": "synthetic-pass-2", "role": "coach"},
        headers=ORIGIN,
    )
    assert source_coach.status_code == 200, source_coach.text
    coach_id = source_coach.json()["id"]
    provider_settings = {
        "enabled": True,
        "tools": {"summary": True},
        "dataPermissions": {"aggregate_stats": True},
        "matchBudgetCents": 50,
        "tournamentBudgetCents": 50,
        "monthlyBudgetCents": 50,
        "externalSummaryEnabled": False,
    }
    assert source.put("/api/providers/settings", json=provider_settings, headers=ORIGIN).status_code == 200
    grant = source.put(
        "/api/providers/grants",
        json={"memberId": coach_id, "tool": "summary", "dataTypes": ["aggregate_stats"], "maxCents": 30},
        headers=ORIGIN,
    )
    assert grant.status_code == 200, grant.text

    destination_player = destination.post(
        "/api/members",
        json={"name": "Destination Player", "password": "synthetic-pass-3", "role": "player"},
        headers=ORIGIN,
    )
    assert destination_player.status_code == 200, destination_player.text

    project = source.get("/api/project").json()
    project["name"] = "Harbor source synthetic match"
    project["sets"][0]["rallies"][0]["contacts"][1]["grade"] = "3"
    saved = source.put("/api/project", json=project, headers=ORIGIN)
    assert saved.status_code == 200, saved.text
    saved_project = saved.json()
    source_history = source.get("/api/history").json()
    with_video = dict(saved_project)
    with_video["sets"] = [dict(set_obj) for set_obj in saved_project["sets"]]
    with_video["sets"][0]["videoId"] = uploaded_video_id
    video_saved = source.put("/api/project", json=with_video, headers=ORIGIN)
    assert video_saved.status_code == 200, video_saved.text
    saved_project = video_saved.json()

    # Import both checked-in sample matches through the actual season endpoint.
    imports = []
    for filename, match_key in (
        ("tournament-match-a.json", "handoff-game-a"),
        ("tournament-match-b.json", "handoff-game-b"),
    ):
        imports.append({
            "project": json.loads((SEASON_DIR / filename).read_text(encoding="utf-8")),
            "sourceName": filename,
            "matchKey": match_key,
        })
    season_import = source.post(
        "/api/season/import",
        json={"tournament": "Synthetic Handoff Invitational", "imports": imports},
        headers=ORIGIN,
    )
    assert season_import.status_code == 200, season_import.text
    assert season_import.json()["matchCount"] == 2
    season_bundle_response = source.post("/api/season/export", headers=ORIGIN)
    assert season_bundle_response.status_code == 200, season_bundle_response.text
    season_bundle = season_bundle_response.json()
    expected_season = season_report(season_bundle["entries"], season_bundle["aliases"])

    backup = source.get("/api/backup", params={"includeMedia": "true"}, headers=ORIGIN)
    assert backup.status_code == 200, backup.text
    assert backup.content[:2] == b"PK"
    assert b"providers.sqlite" not in backup.content
    assert b"providerKey" not in backup.content

    destination_members_before = destination.get("/api/members", headers=ORIGIN).json()["members"]
    destination_policy_before = destination.get("/api/session", headers=ORIGIN).json()["policy"]
    destination_project_before = destination.get("/api/project").json()

    damaged = destination.post(
        "/api/restore",
        data={"revision": str(destination_project_before["revision"])},
        files={"file": ("damaged.zip", _corrupt_project_member(backup.content), "application/zip")},
        headers=ORIGIN,
    )
    assert damaged.status_code == 400
    assert destination.get("/api/project").json() == destination_project_before

    restored = destination.post(
        "/api/restore",
        data={"revision": str(destination_project_before["revision"])},
        files={"file": ("handoff.zip", backup.content, "application/zip")},
        headers=ORIGIN,
    )
    assert restored.status_code == 200, restored.text
    restored_project = restored.json()
    assert restored_project["revision"] == destination_project_before["revision"] + 1
    assert restored_project["name"] == saved_project["name"]
    assert restored_project["sets"] == saved_project["sets"]
    assert restored_project["sets"][0]["rallies"][0]["contacts"][1]["grade"] == "3"
    assert destination.get("/api/history").json()
    assert source_history
    assert any(
        (snapshot := destination.get(f"/api/history/{entry['revision']}", headers=ORIGIN)).status_code == 200
        and snapshot.json().get("name") == "Harbor source synthetic match"
        for entry in destination.get("/api/history", headers=ORIGIN).json()["revisions"]
    )

    exported_csv = destination.get("/api/export.csv", params={"setId": "set-1"}, headers=ORIGIN)
    assert exported_csv.status_code == 200, exported_csv.text
    sections = _csv_sections(exported_csv.text)
    expected_stats = match_stats(restored_project, set_id="set-1")
    team_row = next(row for row in sections["team"] if row["team"] == "home")
    expected_home = next(row for row in expected_stats["teams"] if row["team"] == "home")
    assert int(team_row["pointsScored"]) == expected_home["pointsScored"]
    assert sections["walk"]

    season_restored = destination.post("/api/season/restore", json=season_bundle, headers=ORIGIN)
    assert season_restored.status_code == 200, season_restored.text
    assert season_restored.json()["matchCount"] == 2
    assert season_restored.json()["report"] == expected_season
    destination_season_export = destination.post("/api/season/export", headers=ORIGIN).json()
    assert destination_season_export["entries"] == season_bundle["entries"]
    assert destination_season_export["aliases"] == season_bundle["aliases"]

    video_id = restored_project["sets"][0]["videoId"]
    ranged = destination.get(f"/api/video/{video_id}", headers={**ORIGIN, "Range": "bytes=0-31"})
    assert ranged.status_code == 206
    assert len(ranged.content) == 32
    source_playback = source.get(f"/api/video/{uploaded_video_id}")
    assert source_playback.status_code == 200
    source_bytes = source_playback.content
    restored_bytes = destination.get(f"/api/video/{video_id}").content
    assert source_bytes == restored_bytes

    # A new app and Store instance prove the destination media survived restart.
    restarted_store = Store(tmp_path / "destination-data", sample_dir=process_sample_dir())
    from server.main import create_app

    restarted = TestClient(create_app(restarted_store))
    login = restarted.post(
        "/api/login",
        json={"clubId": destination_session["club"]["id"], "name": "Admin", "password": "synthetic-pass-1"},
        headers=ORIGIN,
    )
    assert login.status_code == 200, login.text
    restarted_range = restarted.get(f"/api/video/{video_id}", headers={**ORIGIN, "Range": "bytes=0-31"})
    assert restarted_range.status_code == 206
    assert restarted_range.content == ranged.content
    restarted_bytes = restarted.get(f"/api/video/{video_id}").content
    assert restarted_bytes == source_bytes

    members_after = restarted.get("/api/members", headers=ORIGIN).json()["members"]
    assert members_after == destination_members_before
    assert restarted.get("/api/session", headers=ORIGIN).json()["club"]["name"] == "Lakeside destination"
    assert restarted.get("/api/session", headers=ORIGIN).json()["policy"] == destination_policy_before
    assert restarted.get("/api/providers/settings", headers=ORIGIN).json()["grants"] == []
    assert ProviderDB(destination_store.data_dir).list_grants() == []
    assert not any("api_key" in key.casefold() for key in ProviderDB(destination_store.data_dir).settings())

    destination_player_client = TestClient(restarted.app)
    player_login = destination_player_client.post(
        "/api/login",
        json={
            "clubId": destination_session["club"]["id"],
            "name": "Destination Player",
            "password": "synthetic-pass-3",
        },
        headers=ORIGIN,
    )
    assert player_login.status_code == 200, player_login.text
    assert destination_player_client.get("/api/export.csv").status_code == 403

    # Source-only admin and coach identities do not appear in the destination.
    assert all(member["name"] != "Source Coach" for member in members_after)
    assert coach_id not in {member["id"] for member in members_after}
