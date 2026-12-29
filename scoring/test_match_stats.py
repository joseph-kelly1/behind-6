from copy import deepcopy

from fixtures.sample import sample_project
from scoring.match_stats import match_stats
from scoring.rotations import walk_set
from scoring.season_analysis import analysis
from server.transfer_csv import build_export_csv


def _player(pid, name, number):
    return {"id": pid, "name": name, "number": number}


def _contact(cid, time, team, player_id, skill, outcome, **extra):
    row = {
        "id": cid,
        "time": time,
        "team": team,
        "playerId": player_id,
        "skill": skill,
        "outcome": outcome,
        "grade": extra.pop("grade", ""),
        "phase": extra.pop("phase", ""),
        "origin": None,
        "end": None,
        "nextId": extra.pop("nextId", None),
    }
    row.update(extra)
    return row


def _project(rallies, **set_extra):
    set_obj = {
        "id": "set-1",
        "name": "Set 1",
        "videoId": None,
        "duration": 60.0,
        "fps": 30.0,
        "near": "home",
        "firstServer": "home",
        "homeLineup": ["h1", "h2", "h3", "h4", "h5", "h6"],
        "awayLineup": ["a1", "a2", "a3", "a4", "a5", "a6"],
        "homeRotation": 1,
        "awayRotation": 1,
        "complete": True,
        "rallies": rallies,
    }
    set_obj.update(set_extra)
    return {
        "version": 1,
        "revision": 1,
        "name": "Stats unit match",
        "rubricVersion": "club-1",
        "home": {
            "name": "Home",
            "players": [_player(f"h{i}", f"Home {i}", str(i)) for i in range(1, 8)],
        },
        "away": {
            "name": "Away",
            "players": [_player(f"a{i}", f"Away {i}", str(i)) for i in range(1, 8)],
        },
        "sets": [set_obj],
        "filters": [],
    }


def _rows(stats):
    return {(row["team"], row["playerId"]): row for row in stats["players"]}


def _team(stats, side):
    return next(row for row in stats["teams"] if row["team"] == side)


def test_shape_and_empty_denominators_are_unavailable():
    stats = match_stats(_project([]))
    assert stats["partial"] is False
    assert stats["rubricVersion"] == "club-1"
    assert stats["rotationTeam"] == "home"
    assert stats["rotation"] is None
    assert [row["rotation"] for row in stats["rotationRows"]] == [1, 2, 3, 4, 5, 6]
    home = _team(stats, "home")
    assert home["attackAttempts"] == 0
    assert home["attackHittingPct"] is None
    assert home["attackHittingPctDisplay"] is None
    assert home["sideOutRate"] is None
    player = _rows(stats)[("home", "h1")]
    assert player["serveInRate"] is None
    assert player["digSuccessRate"] is None


def test_hitting_percentage_uses_half_up_display():
    rallies = []
    for index in range(32):
        if index < 14:
            outcome = "kill"
            winner = "home"
        elif index < 18:
            outcome = "error"
            winner = "away"
        else:
            outcome = "play"
            winner = "home" if index % 2 == 0 else "away"
        rallies.append(
            {
                "id": f"r{index}",
                "start": float(index),
                "end": float(index) + 0.5,
                "winner": winner,
                "confirmed": True,
                "cause": "kill" if outcome == "kill" else "attackError" if outcome == "error" else "unknown",
                "contacts": [
                    _contact(
                        f"c{index}",
                        float(index) + 0.1,
                        "home",
                        "h2",
                        "attack",
                        outcome,
                        phase="transition",
                    )
                ],
            }
        )
    stats = match_stats(_project(rallies))
    player = _rows(stats)[("home", "h2")]
    assert player["attackAttempts"] == 32
    assert player["attackKills"] == 14
    assert player["attackErrors"] == 4
    assert player["attackHittingPct"] == 0.3125
    assert player["attackHittingPctDisplay"] == ".313"


def test_lone_serve_cannot_earn_an_inferred_ace_and_replay_is_skipped():
    stats = match_stats(
        _project(
            [
                {
                    "id": "r1",
                    "start": 1.0,
                    "end": 2.0,
                    "winner": "home",
                    "confirmed": True,
                    "contacts": [
                        _contact("c1", 1.1, "home", "h1", "serve", "play", phase="serve")
                    ],
                },
                {
                    "id": "r2",
                    "start": 3.0,
                    "end": 4.0,
                    "winner": "replay",
                    "confirmed": True,
                    "contacts": [
                        _contact("c2", 3.1, "home", "h1", "serve", "ace", phase="serve")
                    ],
                },
            ]
        )
    )
    player = _rows(stats)[("home", "h1")]
    assert player["serveAttempts"] == 1
    assert player["serveAces"] == 0
    assert player["servePlays"] == 1
    assert "r2" not in player["serveRallyIds"]


def test_unknown_hitter_kill_counts_for_the_team_and_assist_needs_the_flag():
    stats = match_stats(
        _project(
            [
                {
                    "id": "r1",
                    "start": 1.0,
                    "end": 3.0,
                    "winner": "home",
                    "confirmed": True,
                    "cause": "kill",
                    "contacts": [
                        _contact("c1", 1.1, "away", "a1", "serve", "play", phase="serve"),
                        _contact(
                            "c2",
                            1.5,
                            "home",
                            "h6",
                            "reception",
                            "play",
                            grade="3",
                            phase="reception",
                        ),
                        _contact(
                            "c3",
                            1.9,
                            "home",
                            "h3",
                            "set",
                            "play",
                            phase="reception",
                            linkedId="c4",
                        ),
                        _contact(
                            "c4",
                            2.4,
                            "home",
                            None,
                            "attack",
                            "kill",
                            phase="reception",
                        ),
                    ],
                }
            ],
            firstServer="away",
        )
    )
    home = _team(stats, "home")
    unknown = _rows(stats)[("home", None)]
    setter = _rows(stats)[("home", "h3")]
    assert home["attackKills"] == 1
    assert home["unknownHitterKills"] == 1
    assert unknown["attackKills"] == 1
    assert setter["setAttempts"] == 1
    assert setter["setAssists"] == 0
    assert home["pointsScored"] == 1
    assert _team(stats, "away")["concededOpponentKills"] == 1


def test_six_skills_blocks_digs_and_explicit_ace():
    stats = match_stats(
        _project(
            [
                {
                    "id": "r1",
                    "start": 1.0,
                    "end": 4.0,
                    "winner": "home",
                    "confirmed": True,
                    "cause": "ace",
                    "contacts": [
                        _contact("c1", 1.1, "home", "h1", "serve", "ace", phase="serve", type="jump"),
                    ],
                },
                {
                    "id": "r2",
                    "start": 5.0,
                    "end": 9.0,
                    "winner": "away",
                    "confirmed": True,
                    "cause": "kill",
                    "contacts": [
                        _contact("c2", 5.1, "home", "h1", "serve", "play", phase="serve"),
                        _contact("c3", 5.5, "away", "a2", "reception", "play", grade="2", phase="reception"),
                        _contact(
                            "c4",
                            5.9,
                            "away",
                            "a5",
                            "set",
                            "play",
                            phase="reception",
                            assist=True,
                            linkedId="c5",
                        ),
                        _contact("c5", 6.4, "away", "a3", "attack", "kill", phase="reception"),
                        _contact(
                            "c6",
                            6.6,
                            "home",
                            "h4",
                            "block",
                            "play",
                            phase="reception",
                            blockCredit="touch",
                        ),
                        _contact(
                            "c7",
                            6.8,
                            "home",
                            "h6",
                            "dig",
                            "miss",
                            phase="transition",
                            opportunity=True,
                        ),
                    ],
                },
                {
                    "id": "r3",
                    "start": 10.0,
                    "end": 14.0,
                    "winner": "away",
                    "confirmed": True,
                    "cause": "block",
                    "contacts": [
                        _contact("c8", 10.1, "away", "a4", "serve", "play", phase="serve"),
                        _contact("c9", 10.5, "home", "h6", "reception", "play", grade="1", phase="reception"),
                        _contact("c10", 10.9, "home", "h3", "set", "play", phase="reception", assist=True, linkedId="c11"),
                        _contact("c11", 11.4, "home", "h2", "attack", "play", phase="reception"),
                        _contact(
                            "c12",
                            11.6,
                            "away",
                            "a3",
                            "block",
                            "kill",
                            phase="reception",
                            blockCredit="solo",
                            participants=["a3"],
                        ),
                    ],
                },
            ]
        )
    )
    players = _rows(stats)
    assert players[("home", "h1")]["serveAces"] == 1
    assert players[("away", "a5")]["setAssists"] == 1
    assert players[("away", "a3")]["attackKills"] == 1
    assert players[("home", "h4")]["blockTouches"] == 1
    assert players[("home", "h6")]["digMisses"] == 1
    assert players[("home", "h6")]["digOpportunities"] == 1
    assert players[("away", "a3")]["blockSolos"] == 1
    assert players[("away", "a3")]["blockShares"] == 1
    home = _team(stats, "home")
    away = _team(stats, "away")
    assert home["serveAces"] == 1
    assert away["blockSolos"] == 1
    assert home["concededOpponentKills"] == 1
    assert home["concededScoringBlocks"] == 1
    assert away["concededAces"] == 1
    assert home["receptionGrade1"] == 1
    assert players[("home", "h3")]["setAssists"] == 1


def test_side_out_uses_receiving_rotation_before_the_point_and_replay_does_not_advance():
    project = _project(
        [
            {
                "id": "r1",
                "start": 1.0,
                "end": 2.0,
                "winner": "home",
                "confirmed": True,
                "cause": "serveError",
                "contacts": [
                    _contact("c1", 1.1, "away", "a1", "serve", "error", phase="serve")
                ],
            },
            {
                "id": "r2",
                "start": 3.0,
                "end": 4.0,
                "winner": "replay",
                "confirmed": True,
                "contacts": [
                    _contact("c2", 3.1, "home", "h2", "serve", "play", phase="serve")
                ],
            },
            {
                "id": "r3",
                "start": 5.0,
                "end": 6.0,
                "winner": "home",
                "confirmed": True,
                "cause": "kill",
                "contacts": [
                    _contact("c3", 5.1, "home", "h2", "serve", "play", phase="serve"),
                    _contact("c4", 5.6, "home", "h5", "attack", "kill", phase="transition"),
                ],
            },
        ],
        firstServer="away",
        homeRotation=4,
        awayRotation=3,
    )
    walked = walk_set(project["sets"][0])
    assert walked["rows"][0]["homeRotation"] == 4
    stats = match_stats(project, rotation_team="home", rotation=4)
    home = _team(stats, "home")
    assert home["sideOuts"] == 1
    assert home["sideOutAttempts"] == 1
    assert home["pointsScored"] == 1
    assert "r1" in home["rallyIds"]
    assert "r3" not in home["rallyIds"]
    later = match_stats(project, rotation_team="home", rotation=5)
    assert _team(later, "home")["pointsScored"] == 1
    assert "r3" in _team(later, "home")["rallyIds"]
    full = match_stats(project)
    assert full["rotationRows"][3]["teams"][0]["sideOuts"] == 1
    assert walked["homeRotation"] == 5


def test_rotation_buckets_reconcile_and_opponent_attacks_follow_home_rotation():
    rallies = []
    for index in range(12):
        winner = "home" if index % 3 else "away"
        rallies.append(
            {
                "id": f"r{index}",
                "start": float(index),
                "end": float(index) + 0.4,
                "winner": winner,
                "confirmed": True,
                "cause": "kill",
                "contacts": [
                    _contact(
                        f"h{index}",
                        float(index) + 0.1,
                        "home",
                        "h2",
                        "attack",
                        "kill" if winner == "home" else "play",
                        phase="reception",
                    ),
                    _contact(
                        f"a{index}",
                        float(index) + 0.2,
                        "away",
                        "a3",
                        "attack",
                        "kill" if winner == "away" else "play",
                        phase="reception",
                    ),
                ],
            }
        )
    project = _project(rallies, firstServer="away")
    full = match_stats(project, rotation_team="home")
    summed_home_attacks = 0
    summed_away_attacks = 0
    summed_home_points = 0
    for row in full["rotationRows"]:
        home = next(item for item in row["teams"] if item["team"] == "home")
        away = next(item for item in row["teams"] if item["team"] == "away")
        summed_home_attacks += home["attackAttempts"]
        summed_away_attacks += away["attackAttempts"]
        summed_home_points += home["pointsScored"]
        filtered = match_stats(project, rotation_team="home", rotation=row["rotation"])
        assert filtered["rotation"] == row["rotation"]
        assert _team(filtered, "away")["attackAttempts"] == away["attackAttempts"]
        assert filtered["rotationRows"][row["rotation"] - 1]["teams"][1]["attackAttempts"] == away["attackAttempts"]
    assert summed_home_attacks == _team(full, "home")["attackAttempts"]
    assert summed_away_attacks == _team(full, "away")["attackAttempts"]
    assert summed_home_points == _team(full, "home")["pointsScored"]
    rotation_four = match_stats(project, rotation_team="home", rotation=4)
    assert _team(rotation_four, "away")["attackAttempts"] >= 0
    away_ref = match_stats(project, rotation_team="away", rotation=2)
    assert away_ref["rotationTeam"] == "away"
    assert away_ref["rotation"] == 2


def test_correction_updates_both_teams_and_keeps_unknown_coverage_distinct():
    project = _project(
        [
            {
                "id": "r1",
                "start": 1.0,
                "end": 2.0,
                "winner": "home",
                "confirmed": True,
                "cause": "kill",
                "contacts": [
                    _contact("c1", 1.1, "home", "h2", "attack", "kill", phase="reception")
                ],
            },
            {
                "id": "r2",
                "start": 3.0,
                "end": 4.0,
                "winner": "away",
                "confirmed": False,
                "contacts": [
                    _contact("c2", 3.1, "away", "a1", "attack", "kill", phase="reception")
                ],
            },
        ]
    )
    before = match_stats(project)
    assert _team(before, "home")["attackKills"] == 1
    assert before["partial"] is True
    assert _team(before, "away")["unreviewedRallies"] == 1
    edited = deepcopy(project)
    edited["sets"][0]["rallies"][0]["winner"] = "away"
    edited["sets"][0]["rallies"][0]["cause"] = "attackError"
    edited["sets"][0]["rallies"][0]["contacts"][0]["outcome"] = "error"
    edited["sets"][0]["rallies"][0]["contacts"][0]["playerId"] = None
    after = match_stats(edited)
    assert _team(after, "home")["attackKills"] == 0
    assert _team(after, "home")["attackErrors"] == 1
    assert _team(after, "home")["unknownHitterKills"] == 0
    assert _rows(after)[("home", None)]["attackErrors"] == 1
    assert _team(after, "away")["pointsScored"] == 1
    assert _team(after, "home")["concededOtherErrors"] == 1


def test_sample_project_still_scores_without_inferred_aces():
    stats = match_stats(sample_project(), set_id="set-1")
    players = _rows(stats)
    assert players[("home", "h1")]["serveAces"] == 1
    assert players[("home", "h1")]["serveAttempts"] >= 1
    assert stats["partial"] is True
    assert _team(stats, "home")["unknownContacts"] >= 1
    assert ("home", None) in players


def _one_rally(winner, contacts, **rally_extra):
    return _project(
        [{"id": "r1", "start": 1.0, "end": 4.0, "winner": winner, "confirmed": True,
          "contacts": contacts, **rally_extra}]
    )


def test_dig_success_rate_counts_only_undisputed_digs_on_assigned_opportunities():
    stats = match_stats(_one_rally("home", [
        _contact("c1", 1.1, "home", "h2", "dig", "dig", opportunity=True),
        _contact("c2", 1.2, "home", "h2", "dig", "dig"),
        _contact("c3", 1.3, "home", "h2", "dig", "dig", opportunity=True, disputed=True),
    ]))
    for row in (_rows(stats)[("home", "h2")], _team(stats, "home")):
        assert row["digs"] == 3
        assert row["digOpportunities"] == 1
        assert row["digOpportunityDigs"] == 1
        assert row["digSuccessRate"] == 1
        assert row["digSuccessRateDisplay"] == "1.000"


def _conceded(stats):
    return {key: row["pointsConceded"] for key, row in _rows(stats).items() if row["pointsConceded"]}


def test_two_errors_in_one_rally_concede_one_point_to_the_first_fault():
    errors = [
        _contact("c1", 1.1, "home", "h1", "serve", "error"),
        _contact("c2", 1.2, "home", "h2", "attack", "error"),
    ]
    stats = match_stats(_one_rally("away", errors))
    assert _conceded(stats) == {("home", "h1"): 1}
    causes = _team(stats, "home")["pointsByCause"]
    assert [(row["cause"], row["conceded"]) for row in causes] == [("serveError", 1)]


def test_stored_cause_picks_the_terminal_error():
    contacts = [
        _contact("c1", 1.1, "home", "h1", "reception", "error"),
        _contact("c2", 1.2, "home", "h2", "attack", "error"),
    ]
    assert _conceded(match_stats(_one_rally("away", contacts, cause="attackError"))) == {("home", "h2"): 1}
    assert _conceded(match_stats(_one_rally("away", contacts, cause="receptionError"))) == {("home", "h1"): 1}
    assert _conceded(match_stats(_one_rally("away", contacts, cause="kill"))) == {}


def test_reception_error_on_an_ace_is_charged_to_the_ace_not_the_receiver():
    contacts = [
        _contact("c1", 1.1, "away", "a1", "serve", "ace"),
        _contact("c2", 1.2, "home", "h2", "reception", "error"),
    ]
    for extra in ({}, {"cause": "ace"}):
        stats = match_stats(_one_rally("away", contacts, **extra))
        assert _conceded(stats) == {}
        assert _team(stats, "home")["concededAces"] == 1
        assert _rows(stats)[("home", "h2")]["receptionErrors"] == 1


def test_season_and_csv_reports_show_the_dig_success_numerator():
    project = _one_rally("home", [
        _contact("c1", 1.1, "home", "h2", "dig", "dig", opportunity=True),
        _contact("c2", 1.2, "home", "h2", "dig", "dig"),
    ])
    entries = [{"id": "m1", "matchKey": "m1", "tournament": "Cup", "playedAt": "2026-01-02", "project": project}]
    report = analysis(entries, {}, {"team": "Home"})
    player = next(row for row in report["players"] if row["name"] == "Home 2")
    rate = next(item for item in player["measures"] if item["key"] == "digRate")
    assert (rate["numerator"], rate["denominator"]) == (1, 1)
    lines = build_export_csv(project).splitlines()
    header = next(line for line in lines if "digOpportunityDigs" in line)
    assert "digSuccessRate" in header
