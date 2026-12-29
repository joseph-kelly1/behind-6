from scoring.rotations import next_rotation, server_player, walk_set
from scoring.stats import team_points_conceded, verified_stats


def _set(rallies, first_server="home"):
    return {
        "id": "set-1",
        "firstServer": first_server,
        "homeLineup": ["h1", "h2", "h3", "h4", "h5", "h6"],
        "awayLineup": ["a1", "a2", "a3", "a4", "a5", "a6"],
        "homeRotation": 1,
        "awayRotation": 1,
        "rallies": rallies,
    }


def test_side_out_rotates_once_and_replay_changes_nothing():
    result = walk_set(
        _set(
            [
                {"id": "r1", "winner": "away", "confirmed": True},
                {"id": "r2", "winner": "replay", "confirmed": True},
                {"id": "r3", "winner": "away", "confirmed": True},
                {"id": "r4", "winner": "home", "confirmed": True},
            ]
        )
    )
    rows = {row["rallyId"]: row for row in result["rows"]}
    assert rows["r1"]["homeScore"] == 0 and rows["r1"]["awayScore"] == 0
    assert rows["r1"]["server"] == "home"
    assert rows["r2"]["awayScore"] == 1
    assert rows["r2"]["server"] == "away"
    assert rows["r2"]["awayRotation"] == 2
    assert rows["r3"]["awayScore"] == 1
    assert rows["r3"]["awayRotation"] == 2
    assert rows["r3"]["server"] == "away"
    assert rows["r4"]["awayScore"] == 2
    assert rows["r4"]["server"] == "away"
    assert result["homeScore"] == 1
    assert result["awayScore"] == 2
    assert result["server"] == "home"
    assert result["homeRotation"] == 2


def test_receive_in_rotation_four_then_serve_in_five():
    set_obj = _set(
        [{"id": "r12", "winner": "home", "confirmed": True}],
        first_server="away",
    )
    set_obj["homeRotation"] = 4
    set_obj["awayRotation"] = 3
    before = walk_set(set_obj)
    assert before["rows"][0]["homeRotation"] == 4
    assert before["rows"][0]["server"] == "away"
    assert before["homeRotation"] == 5
    assert before["server"] == "home"
    assert server_player(set_obj["homeLineup"], before["homeRotation"]) == "h5"


def test_unconfirmed_winner_does_not_move_the_score():
    result = walk_set(
        _set(
            [
                {"id": "r1", "winner": "home", "confirmed": False},
                {"id": "r2", "winner": "home", "confirmed": True},
            ]
        )
    )
    assert result["rows"][1]["homeScore"] == 0
    assert result["homeScore"] == 1


def test_rotation_wraps_from_six_to_one():
    assert next_rotation(6) == 1
    assert next_rotation(1) == 2


def _project(rallies):
    return {
        "home": {
            "players": [
                {"id": "h1", "name": "Home One", "number": "1"},
                {"id": "h2", "name": "Home Two", "number": "2"},
            ]
        },
        "away": {"players": [{"id": "a1", "name": "Away One", "number": "9"}]},
        "sets": [{"id": "set-1", "rallies": rallies}],
    }


def test_lone_serve_tag_cannot_earn_an_inferred_ace():
    stats = {
        (row["team"], row["playerId"]): row
        for row in verified_stats(
            _project(
                [
                    {
                        "id": "r1",
                        "winner": "home",
                        "confirmed": True,
                        "contacts": [
                            {
                                "id": "c1",
                                "team": "home",
                                "playerId": "h1",
                                "skill": "serve",
                                "outcome": "play",
                            }
                        ],
                    }
                ]
            )
        )
    }
    assert stats[("home", "h1")]["aces"] == 0


def test_confirmed_kill_and_dig_count_and_unknown_gets_a_null_row():
    stats = {
        (row["team"], row["playerId"]): row
        for row in verified_stats(
            _project(
                [
                    {
                        "id": "r1",
                        "winner": "home",
                        "confirmed": True,
                        "contacts": [
                            {
                                "id": "c1",
                                "team": "home",
                                "playerId": "h2",
                                "skill": "attack",
                                "outcome": "kill",
                            },
                            {
                                "id": "c2",
                                "team": "away",
                                "playerId": "a1",
                                "skill": "dig",
                                "outcome": "dig",
                            },
                            {
                                "id": "c3",
                                "team": "home",
                                "playerId": None,
                                "skill": "attack",
                                "outcome": "kill",
                            },
                        ],
                    },
                    {
                        "id": "r2",
                        "winner": "away",
                        "confirmed": False,
                        "contacts": [
                            {
                                "id": "c4",
                                "team": "away",
                                "playerId": "a1",
                                "skill": "attack",
                                "outcome": "kill",
                            }
                        ],
                    },
                    {
                        "id": "r3",
                        "winner": "away",
                        "confirmed": True,
                        "contacts": [
                            {
                                "id": "c5",
                                "team": "home",
                                "playerId": "h2",
                                "skill": "attack",
                                "outcome": "error",
                            }
                        ],
                    },
                ]
            ),
            set_id="set-1",
        )
    }
    assert stats[("home", "h2")]["attacks"] == 2
    assert stats[("home", "h2")]["kills"] == 1
    assert stats[("home", "h2")]["errors"] == 1
    assert stats[("home", "h2")]["pointsConceded"] == 1
    assert stats[("away", "a1")]["digs"] == 1
    assert stats[("away", "a1")]["kills"] == 0
    assert stats[("home", "h1")]["attacks"] == 0
    assert stats[("home", None)]["attacks"] == 1
    assert stats[("home", None)]["kills"] == 1


def test_replay_contacts_are_skipped_and_errors_are_attack_errors_only():
    stats = {
        (row["team"], row["playerId"]): row
        for row in verified_stats(
            _project(
                [
                    {
                        "id": "r1",
                        "winner": "replay",
                        "confirmed": True,
                        "contacts": [
                            {
                                "id": "c1",
                                "team": "home",
                                "playerId": "h1",
                                "skill": "serve",
                                "outcome": "ace",
                            }
                        ],
                    },
                    {
                        "id": "r2",
                        "winner": "away",
                        "confirmed": True,
                        "contacts": [
                            {
                                "id": "c2",
                                "team": "home",
                                "playerId": "h1",
                                "skill": "serve",
                                "outcome": "error",
                            },
                            {
                                "id": "c3",
                                "team": "home",
                                "playerId": "h2",
                                "skill": "attack",
                                "outcome": "error",
                            },
                        ],
                    },
                ]
            )
        )
    }
    assert stats[("home", "h1")]["aces"] == 0
    assert stats[("home", "h1")]["errors"] == 0
    assert stats[("home", "h1")]["pointsConceded"] == 1
    assert stats[("home", "h2")]["errors"] == 1
    conceded = team_points_conceded(
        {
            "rallies": [
                {"confirmed": True, "winner": "away"},
                {"confirmed": True, "winner": "away"},
                {"confirmed": True, "winner": "replay"},
                {"confirmed": True, "winner": "home"},
            ]
        }
    )
    assert conceded == {"home": 2, "away": 1}


def test_two_errors_in_one_rally_concede_one_point_in_verified_stats():
    contacts = [
        {"id": "c1", "time": 1.0, "team": "home", "playerId": "h1", "skill": "serve", "outcome": "error"},
        {"id": "c2", "time": 2.0, "team": "home", "playerId": "h2", "skill": "attack", "outcome": "error"},
    ]
    rows = verified_stats(_project([{"id": "r1", "winner": "away", "confirmed": True, "contacts": contacts}]))
    assert [(row["playerId"], row["pointsConceded"]) for row in rows if row["pointsConceded"]] == [("h1", 1)]
