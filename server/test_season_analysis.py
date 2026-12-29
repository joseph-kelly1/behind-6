import csv
import io
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from scoring.match_stats import match_stats
from scoring.season_analysis import analysis, contributing_plays
from server.season import register_season_routes
from server.store import Store

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "season"
PLAYER_IDS = [f"p{number}" for number in range(1, 7)]


def contact(team, player, skill, outcome="", **extra):
    return {"team": team, "playerId": player, "skill": skill, "outcome": outcome, "grade": "", "phase": "",
            "origin": None, "end": None, "nextId": None, **extra}


def project(name, home, away, rallies, **extra):
    def roster(label):
        return [{"id": pid, "name": f"{label} {pid}", "number": pid[1:]} for pid in PLAYER_IDS]

    built = []
    for index, (winner, cause, contacts) in enumerate(rallies, 1):
        built.append({"id": f"r{index}", "start": index * 10, "end": index * 10 + 9, "winner": winner,
                      "confirmed": True, "cause": cause,
                      "contacts": [{**item, "id": f"r{index}c{step}", "time": index * 10 + step}
                                   for step, item in enumerate(contacts)]})
    return {"version": 1, "revision": 1, "name": name, "filters": [],
            "home": {"name": home, "players": roster("Ada" if home.strip().lower().startswith("north") else "Rival")},
            "away": {"name": away, "players": roster("Ada" if "north" in away.lower() else "Rival")},
            "sets": [{"id": "set-1", "name": "Set 1", "videoId": None, "duration": 600, "fps": 30, "near": "home",
                      "firstServer": "home", "homeLineup": PLAYER_IDS, "awayLineup": PLAYER_IDS,
                      "homeRotation": 1, "awayRotation": 1, "complete": True, "rallies": built}], **extra}


def match_home():
    """North Shore at home. Side-out 1/1, break-point 2/3."""
    mapped = {"origin": {"x": 4, "y": 7}, "end": {"x": 4, "y": 14}}
    return project("Home match", "North Shore", "Pine Ridge", [
        ("home", "ace", [contact("home", "p1", "serve", "ace", **mapped)]),
        ("home", "kill", [contact("home", "p1", "serve", "play"),
                          contact("home", "p4", "block", "play", blockCredit="solo"),
                          contact("home", "p2", "dig", "dig", opportunity=True),
                          contact("home", "p3", "attack", "kill", phase="transition", **mapped)]),
        ("away", "serveError", [contact("home", "p1", "serve", "error")]),
        ("home", "kill", [contact("away", "p1", "serve", "play"),
                          contact("home", "p2", "reception", "play", grade="3"),
                          contact("home", "p1", "set", "play", assist=True),
                          contact("home", "p3", "attack", "kill")]),
    ])


def match_away():
    """North Shore away. Side-out 2/4, break-point 0/1."""
    return project("Away match", "Cedar Vale", " north  SHORE ", [
        ("home", "attackError", [contact("home", "p1", "serve", "play"),
                                 contact("away", "p2", "reception", "play", grade="1"),
                                 contact("away", "p3", "attack", "error",
                                         origin={"x": 2, "y": 11}, end={"x": 2, "y": 9})]),
        ("home", "ace", [contact("home", "p1", "serve", "ace"),
                         contact("away", "p2", "reception", "error")]),
        ("away", "otherError", [contact("home", "p1", "serve", "play"),
                                contact("away", "p2", "reception", "play", grade="2")]),
        ("home", "kill", [contact("away", "p1", "serve", "play"),
                          contact("away", "p4", "block", "play", blockCredit="assist"),
                          contact("away", "p5", "dig", "miss", opportunity=True),
                          contact("home", "p3", "attack", "kill")]),
        ("away", "kill", [contact("home", "p1", "serve", "play"),
                          contact("away", "p2", "reception", "play", grade="3"),
                          contact("away", "p3", "attack", "play"),
                          contact("away", "p2", "dig", "dig", opportunity=True, controlled=True),
                          contact("away", "p3", "attack", "play", phase="transition"),
                          contact("away", "p3", "attack", "kill", phase="transition")]),
    ])


def entries(*projects):
    dates = ["2026-10-03", "2026-11-14", None]
    return [{"id": f"m{index}", "matchKey": f"game-{index}", "tournament": f"Cup {index}",
             "playedAt": dates[index - 1], "digest": "x", "project": item}
            for index, item in enumerate(projects, 1)]


def both():
    return entries(match_home(), match_away())


def values(rows):
    return {row["key"]: (row["numerator"], row["denominator"], row["display"]) for row in rows}


def make_client(tmp_path, season, require_access=lambda request, action: None):
    store = Store(tmp_path / "data", seed_sample=False)
    app = FastAPI()
    register_season_routes(app, lambda request: store, require_access)
    client = TestClient(app)
    with store.connect() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS season_data (id INTEGER PRIMARY KEY CHECK (id = 1), body TEXT NOT NULL)")
        conn.execute("INSERT INTO season_data (id, body) VALUES (1, ?)",
                     (json.dumps({"version": 1, "entries": season, "aliases": {}}),))
    return client


def test_two_match_totals_sum_numerators_and_denominators():
    report = analysis(both(), {}, {"team": "north shore"})
    assert values(report["team"]) == {
        "sideOutRate": (3, 5, "0.600"),  # the average of 1.000 and 0.500 would be 0.750
        "breakPointRate": (2, 4, "0.500"),  # average 0.333
        "firstAttackConversion": (1, 3, "0.333"),  # average 0.500
        "firstAttackNoAttack": (2, None, "2"),
        "transitionKillRate": (2, 3, "0.667"),  # average 0.750
        "pointsConceded": (4, None, "4"),
        "conceded:kill": (1, None, "1"), "conceded:ace": (1, None, "1"), "conceded:block": (0, None, "0"),
        "conceded:attackError": (1, None, "1"), "conceded:serveError": (1, None, "1"),
        "conceded:receptionError": (0, None, "0"), "conceded:blockError": (0, None, "0"),
        "conceded:otherError": (0, None, "0"), "conceded:unknown": (0, None, "0"),
        "attackAttempts": (6, None, "6"), "attackKills": (3, None, "3"), "attackErrors": (1, None, "1"),
        "hittingPct": (2, 6, ".333"),  # average .500
        "serveInRate": (3, 4, "0.750"),  # average 0.833
        "serveAces": (1, None, "1"), "serveErrors": (1, None, "1"),
        "receptionAttempts": (5, None, "5"), "receptionGrade3": (2, None, "2"), "receptionGrade2": (1, None, "1"),
        "receptionGrade1": (1, None, "1"), "receptionGrade0": (1, None, "1"), "receptionUnknownGrade": (0, None, "0"),
        "receptionPositiveRate": (3, 5, "0.600"),  # average 0.750
        "receptionAverageGrade": (9, 5, "1.800"),  # average 2.250
        "digs": (2, None, "2"), "controlledDigs": (1, None, "1"),
        "digRate": (2, 3, "0.667"),  # average 0.750
        "setAssists": (1, None, "1"), "blockSolos": (1, None, "1"), "blockAssists": (1, None, "1"),
    }
    assert [match["side"] for match in report["matches"]] == ["home", "away"]
    assert [match["opponent"] for match in report["matches"]] == ["Pine Ridge", "Cedar Vale"]
    assert report["counts"] == {"matches": 2, "sets": 2, "rallies": 9, "unknownDates": 0}
    assert report["teams"][1]["names"] == [" north  SHORE ", "North Shore"]
    by_match = [values(row["measures"])["sideOutRate"][:2] for row in report["matchRows"]]
    assert by_match == [(1, 1), (2, 4)]


def test_one_match_agrees_with_match_stats():
    for item, side in ((match_home(), "home"), (match_away(), "away")):
        scored = next(row for row in match_stats(item)["teams"] if row["team"] == side)
        mine = values(analysis(entries(item), {}, {"team": "North Shore"})["team"])
        for key in ("sideOutRate", "breakPointRate", "firstAttackConversion", "transitionKillRate",
                    "serveInRate", "receptionPositiveRate", "receptionAverageGrade"):
            assert mine[key][2] == scored[f"{key}Display"]
        assert mine["hittingPct"][2] == scored["attackHittingPctDisplay"]
        assert mine["digRate"][2] == scored["defensiveSuccessRateDisplay"]


def test_empty_denominators_are_unavailable_and_no_team_means_no_totals():
    empty = project("Empty", "North Shore", "Pine Ridge", [])
    report = analysis(entries(empty), {}, {"team": "North Shore"})
    assert values(report["team"])["sideOutRate"] == (0, 0, None)
    assert values(report["team"])["hittingPct"] == (0, 0, None)
    unchosen = analysis(both(), {}, {})
    assert unchosen["team"] is None and unchosen["players"] == [] and unchosen["court"]["paths"] == []


def test_two_teams_with_the_same_player_ids_stay_apart_and_aliases_merge():
    season = both()
    report = analysis(season, {}, {"team": "North Shore"})
    hitters = [row for row in report["players"] if row["name"] == "Ada p3"]
    assert [values(row["measures"])["attackAttempts"][0] for row in hitters] == [2, 4]
    assert not any(row["name"].startswith("Rival") for row in report["players"])
    assert [row["label"] for row in hitters] == ["Ada p3 (Home match)", "Ada p3 (Away match)"]
    aliases = {"game-1:home:p3": "club-3", "game-2:away:p3": "club-3"}
    merged = analysis(season, aliases, {"team": "North Shore", "player": "club-3"})
    assert len(merged["players"]) == 1
    row = merged["players"][0]
    assert row["matches"] == 2
    assert values(row["measures"])["hittingPct"] == (2, 6, ".333")
    assert [values(item["measures"])["attackAttempts"][0] for item in merged["matchRows"]] == [2, 4]


def test_filters_combine():
    third = project("Undated", "North Shore", "", [("home", "kill", [contact("home", "p3", "attack", "kill")])])
    third["sets"][0]["complete"] = False
    season = entries(match_home(), match_away(), third)

    def names(**filters):
        return [match["name"] for match in analysis(season, {}, {"team": "North Shore", **filters})["matches"]]

    assert names() == ["Undated", "Home match", "Away match"]
    assert names(dateFrom="2026-11-01", dateTo="2026-11-30") == ["Away match"]
    assert names(dateFrom="2026-10-01", opponent="pine ridge", tournament="Cup 1") == ["Home match"]
    assert names(dateFrom="2026-10-01", opponent="pine ridge", tournament="Cup 2") == []
    assert names(opponent="?unknown") == ["Undated"]
    dated = analysis(season, {}, {"team": "North Shore", "dateTo": "2026-12-31"})
    assert dated["counts"]["unknownDates"] == 1
    complete = analysis(season, {}, {"team": "North Shore", "opponent": "?unknown", "sets": "complete"})
    assert complete["counts"] == {"matches": 1, "sets": 0, "rallies": 0, "unknownDates": 0}
    assert values(complete["team"])["attackKills"][0] == 0
    partial = analysis(season, {}, {"team": "North Shore", "opponent": "?unknown"})
    assert values(partial["team"])["attackKills"][0] == 1


def test_mixed_rubric_versions_warn():
    other = match_away()
    other["rubricVersion"] = "club-2"
    report = analysis(entries(match_home(), other), {}, {"team": "North Shore"})
    assert report["rubricVersions"] == ["club-1", "club-2"]
    assert "different rubric versions" in report["warnings"][0]
    assert analysis(both(), {}, {"team": "North Shore"})["warnings"] == []


def test_plays_add_up_to_the_total():
    found = contributing_plays(both(), {}, {"team": "North Shore"}, "sideOutRate", "")
    rallies = [(match["name"], rally["rallyId"], rally["numerator"], rally["denominator"])
               for match in found["matches"] for rally in match["rallies"]]
    assert rallies == [("Home match", "r4", 1, 1), ("Away match", "r1", 0, 1), ("Away match", "r2", 0, 1),
                       ("Away match", "r3", 1, 1), ("Away match", "r5", 1, 1)]
    assert all(match["needsBackup"] for match in found["matches"])
    mine = contributing_plays(both(), {"game-1:home:p3": "club-3"}, {"team": "North Shore"}, "attackKills", "club-3")
    assert [rally["rallyId"] for rally in mine["matches"][0]["rallies"]] == ["r2", "r4"]
    assert contributing_plays(both(), {}, {"team": "North Shore"}, "nope", "") is None


def test_court_keeps_our_team_on_one_side_and_counts_unmapped():
    court = analysis(both(), {}, {"team": "North Shore"})["court"]
    assert court["counts"] == {"attack": {"mapped": 2, "unmapped": 4}, "serve": {"mapped": 1, "unmapped": 3}}
    # near == "home" draws as is. "away" tells the court to turn the point around.
    mapped = {(path["matchId"], path["skill"], path["near"]) for path in court["paths"] if path["origin"]}
    assert mapped == {("m1", "attack", "home"), ("m1", "serve", "home"), ("m2", "attack", "away")}


def test_csv_has_one_row_per_player_one_table_per_measure_and_safe_cells(tmp_path):
    home = match_home()
    home["name"] = "=HYPERLINK(\"x\")"
    home["home"]["players"][2]["name"] = "@Ada"
    client = make_client(tmp_path, entries(home, match_away()))
    assert client.get("/api/season/export.csv").status_code == 400
    response = client.get("/api/season/export.csv", params={"team": "North Shore"})
    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.text)))
    cells = [cell for row in rows for cell in row]
    assert not any(cell.startswith(("=", "@", "+")) for cell in cells)
    assert "'@Ada" in cells and "'=HYPERLINK(\"x\")" in cells
    header = next(row for row in rows if row and row[0] == "playerName")
    hitter = next(row for row in rows if row and row[0] == "'@Ada")
    assert hitter[header.index("Hitting percentage numerator")] == "2"
    start = rows.index(["teamMeasure", "Side-out rate"])
    assert rows[start + 2][-3:] == ["1", "1", "1.000"]
    assert rows[start + 3][-3:] == ["2", "4", "0.500"]
    assert rows[start + 4] == ["Total", "", "", "3", "5", "0.600"]
    assert sum(1 for row in rows if row and row[0] == "teamMeasure") == 36


def test_dates_can_be_set_and_player_role_is_limited(tmp_path):
    def player_only_reads(request, action):
        if action != "read":
            raise HTTPException(status_code=403, detail="Coach or admin required")

    season = entries(match_home())
    reader = make_client(tmp_path / "player", season, player_only_reads)
    query = {"team": "North Shore"}
    assert reader.get("/api/season/analysis", params=query).status_code == 200
    assert reader.get("/api/season/plays", params={**query, "measure": "sideOutRate"}).status_code == 200
    assert reader.get("/api/season/export.csv", params=query).status_code == 403
    assert reader.post("/api/season/date", json={"matchKey": "game-1", "playedAt": "2026-01-02"}).status_code == 403

    officer = make_client(tmp_path / "officer", season)
    assert officer.post("/api/season/date", json={"matchKey": "game-1", "playedAt": "soon"}).status_code == 400
    assert officer.post("/api/season/date", json={"matchKey": "nope", "playedAt": None}).status_code == 404
    assert officer.post("/api/season/date", json={"matchKey": "game-1", "playedAt": "2026-01-02"}).status_code == 200
    assert officer.get("/api/season/analysis", params=query).json()["matches"][0]["playedAt"] == "2026-01-02"
    assert officer.get("/api/season/analysis", params={**query, "dateFrom": "x"}).status_code == 400
    assert officer.get("/api/season/plays", params={**query, "measure": "nope"}).status_code == 400


def test_old_bundle_without_dates_restores_and_reports(tmp_path):
    client = make_client(tmp_path, [])
    old = json.loads((FIXTURES / "tournament-match-a.json").read_text(encoding="utf-8"))
    bundle = {"format": "behind6-season", "version": 1, "aliases": {},
              "entries": [{"id": "old", "matchKey": "old", "tournament": "Cup", "project": old}]}
    assert client.post("/api/season/restore", json=bundle).status_code == 200
    report = client.get("/api/season/analysis", params={"team": "North Shore"}).json()
    assert report["matches"][0]["playedAt"] is None
    assert report["counts"]["matches"] == 1
    assert client.post("/api/season/export").json()["format"] == "behind6-season"


def test_an_attack_off_the_block_ends_at_the_block_on_the_court_map_as_in_the_court_report():
    blocked = project("Blocked", "North Shore", "Pine Ridge", [
        ("away", "block", [contact("home", "p1", "attack", "block", origin={"x": 1, "y": 8}),
                           contact("away", "p2", "block", "kill", origin={"x": 1, "y": 9.2})]),
    ])
    court = analysis(entries(blocked), {}, {"team": "North Shore"})["court"]
    assert court["counts"]["attack"] == {"mapped": 1, "unmapped": 0}
    assert court["paths"][0]["end"] == {"x": 1, "y": 9.2}
