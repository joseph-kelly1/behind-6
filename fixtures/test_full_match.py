import json
from copy import deepcopy

from fixtures.full_match import full_match_project
from fixtures.full_match_expected import (
    MATCH_SETS,
    SET_SCORES,
    scorebook_scores,
    verified_skill_counts,
)
from fixtures.sample import sample_project
from scoring.match_stats import match_stats
from scoring.rotations import walk_set
from scoring.stats import verified_stats


def _team(stats, side):
    return next(row for row in stats["teams"] if row["team"] == side)


def _player(stats, team, player_id):
    return next(row for row in stats["players"] if row["team"] == team and row["playerId"] == player_id)


def test_full_match_is_importable_and_keeps_the_mvp_sample():
    project = full_match_project()
    encoded = json.dumps(project)
    restored = json.loads(encoded)
    assert restored["name"] == "Northline vs Redcedar full match"
    assert restored["version"] == 1
    assert len(restored["home"]["players"]) >= 6
    assert len(restored["sets"]) == 3
    assert restored["sets"][0]["near"] != restored["sets"][1]["near"]
    sample = sample_project()
    assert len(sample["sets"][0]["rallies"]) == 10
    assert verified_stats(sample, set_id="set-1")


def test_scorebook_set_scores_reconcile_with_the_walk():
    project = full_match_project()
    walked_scores = []
    home_sets = 0
    away_sets = 0
    for set_obj, expected in zip(project["sets"], SET_SCORES):
        walked = walk_set(set_obj, project)
        walked_scores.append(
            {"id": set_obj["id"], "homeScore": walked["homeScore"], "awayScore": walked["awayScore"]}
        )
        assert walked["conflicts"] == []
        if walked["homeScore"] > walked["awayScore"]:
            home_sets += 1
        else:
            away_sets += 1
        assert set_obj["complete"] is True
        assert len(set_obj["homeLineup"]) == 6
        assert len(set_obj["awayLineup"]) == 6
    assert walked_scores == list(SET_SCORES)
    assert scorebook_scores(project) == list(SET_SCORES)
    assert {"home": home_sets, "away": away_sets} == MATCH_SETS


def test_verified_player_and_team_stats_match_the_independent_sheet():
    project = full_match_project()
    stats = match_stats(project)
    sheet = verified_skill_counts(project)
    assert stats["partial"] is False
    for side in ("home", "away"):
        team = _team(stats, side)
        assert team["pointsScored"] == sheet[side]["points"]
        assert team["attackAttempts"] == sheet[side]["attacks"]
        assert team["attackKills"] == sheet[side]["kills"]
        assert team["attackErrors"] == sheet[side]["attackErrors"]
        assert team["serveAttempts"] == sheet[side]["serves"]
        assert team["serveAces"] == sheet[side]["aces"]
        assert team["serveErrors"] == sheet[side]["serveErrors"]
        assert team["receptionAttempts"] == sheet[side]["receptions"]
        assert team["setAttempts"] == sheet[side]["sets"]
        assert team["setAssists"] == sheet[side]["assists"]
        assert team["digs"] == sheet[side]["digs"]
        assert team["blockSolos"] == sheet[side]["solos"]
        assert team["blockAssists"] == sheet[side]["blockAssists"]
        player_attacks = sum(
            row["attackAttempts"] for row in stats["players"] if row["team"] == side
        )
        assert player_attacks == team["attackAttempts"]
    for (team, player_id), counts in sheet["players"].items():
        if player_id is None:
            row = _player(stats, team, None)
        else:
            row = _player(stats, team, player_id)
        assert row["attackAttempts"] == counts["attacks"]
        assert row["attackKills"] == counts["kills"]
        assert row["serveAces"] == counts["aces"]
        assert row["setAssists"] == counts["assists"]
        assert row["digs"] == counts["digs"]


def test_all_six_rotations_reconcile_including_opponent_attacks_by_home_rotation():
    project = full_match_project()
    full = match_stats(project, rotation_team="home")
    summed = {
        "homePoints": 0,
        "awayPoints": 0,
        "homeAttacks": 0,
        "awayAttacks": 0,
        "homeKills": 0,
        "awayKills": 0,
    }
    seen_away_attack_ids = []
    for row in full["rotationRows"]:
        home = next(item for item in row["teams"] if item["team"] == "home")
        away = next(item for item in row["teams"] if item["team"] == "away")
        summed["homePoints"] += home["pointsScored"]
        summed["awayPoints"] += away["pointsScored"]
        summed["homeAttacks"] += home["attackAttempts"]
        summed["awayAttacks"] += away["attackAttempts"]
        summed["homeKills"] += home["attackKills"]
        summed["awayKills"] += away["attackKills"]
        filtered = match_stats(project, rotation_team="home", rotation=row["rotation"])
        filtered_away = _team(filtered, "away")
        assert filtered_away["attackAttempts"] == away["attackAttempts"]
        assert filtered_away["attackKills"] == away["attackKills"]
        assert filtered_away["attackRallyIds"] == away["attackRallyIds"]
        seen_away_attack_ids.extend(away["attackRallyIds"])
        if home["attackAttempts"] == 0:
            assert home["attackHittingPct"] is None
        for rally_id in away["attackRallyIds"]:
            assert rally_id in filtered_away["rallyIds"] or rally_id in filtered_away["attackRallyIds"]
    assert summed["homePoints"] == _team(full, "home")["pointsScored"]
    assert summed["awayPoints"] == _team(full, "away")["pointsScored"]
    assert summed["homeAttacks"] == _team(full, "home")["attackAttempts"]
    assert summed["awayAttacks"] == _team(full, "away")["attackAttempts"]
    assert summed["homeKills"] == _team(full, "home")["attackKills"]
    assert summed["awayKills"] == _team(full, "away")["attackKills"]
    assert len(seen_away_attack_ids) == len(set(seen_away_attack_ids))
    rotation_four = match_stats(project, rotation_team="home", rotation=4)
    assert rotation_four["rotation"] == 4
    assert _team(rotation_four, "away")["attackAttempts"] == next(
        item["teams"][1]["attackAttempts"] for item in full["rotationRows"] if item["rotation"] == 4
    )
    away_ref = match_stats(project, rotation_team="away")
    away_sum = sum(row["teams"][1]["attackAttempts"] for row in away_ref["rotationRows"])
    assert away_sum == _team(full, "away")["attackAttempts"]
    set_only = match_stats(project, set_id="fm-set-1", rotation_team="home", rotation=4)
    assert set_only["rotationTeam"] == "home"
    assert all(
        rally_id.startswith("fm-set-1-")
        for rally_id in _team(set_only, "away")["attackRallyIds"]
    )


def test_edits_coverage_and_unknowns_on_the_full_match():
    project = full_match_project()
    before = match_stats(project)
    edited = deepcopy(project)
    target = None
    for rally in edited["sets"][0]["rallies"]:
        for contact in rally["contacts"]:
            if contact["skill"] == "attack" and contact["outcome"] == "kill" and contact["playerId"]:
                target = (rally, contact)
                break
        if target:
            break
    rally, contact = target
    contact["outcome"] = "error"
    rally["winner"] = "away" if rally["winner"] == "home" else "home"
    rally["cause"] = "attackError"
    after = match_stats(edited)
    assert _team(after, contact["team"])["attackKills"] == _team(before, contact["team"])["attackKills"] - 1
    assert _team(after, contact["team"])["attackErrors"] == _team(before, contact["team"])["attackErrors"] + 1
    covered = deepcopy(project)
    covered["sets"][0]["rallies"][2]["confirmed"] = False
    covered_stats = match_stats(covered)
    assert covered_stats["partial"] is True
    assert _team(covered_stats, "home")["unreviewedRallies"] == 1
    unknown = deepcopy(project)
    unknown_contact = None
    for rally in unknown["sets"][1]["rallies"]:
        for contact in rally["contacts"]:
            if contact["skill"] == "attack" and contact["playerId"]:
                unknown_contact = contact
                break
        if unknown_contact:
            break
    team = unknown_contact["team"]
    player_id = unknown_contact["playerId"]
    before_player = _player(match_stats(unknown), team, player_id)
    unknown_contact["playerId"] = None
    after_unknown = match_stats(unknown)
    assert _player(after_unknown, team, player_id)["attackAttempts"] == before_player["attackAttempts"] - 1
    assert _player(after_unknown, team, None)["attackAttempts"] >= 1
    assert _team(after_unknown, team)["attackAttempts"] == _team(before, team)["attackAttempts"]
