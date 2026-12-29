from scoring.rotations import reference_rotation, server_player, walk_set


HOME = ["h1", "h2", "h3", "h4", "h5", "h6"]
AWAY = ["a1", "a2", "a3", "a4", "a5", "a6"]


def _rally(rally_id, winner, confirmed=True):
    return {"id": rally_id, "winner": winner, "confirmed": confirmed}


def _set(rallies, first_server="home", changes=None):
    set_obj = {
        "id": "set-1",
        "near": "home",
        "firstServer": first_server,
        "homeLineup": list(HOME),
        "awayLineup": list(AWAY),
        "homeRotation": 1,
        "awayRotation": 1,
        "complete": False,
        "rallies": rallies,
    }
    if changes is not None:
        set_obj["changes"] = changes
    return set_obj


def test_walk_keeps_stage_one_keys_when_called_with_only_the_set():
    result = walk_set(_set([_rally("r1", "home")]))
    assert result["rows"][0]["rallyId"] == "r1"
    assert result["rows"][0]["homeScore"] == 0
    assert result["rows"][0]["server"] == "home"
    assert result["homeScore"] == 1
    assert result["homeRotation"] == 1
    assert result["server"] == "home"


def test_rows_include_starting_slots_near_and_server_player():
    result = walk_set(_set([_rally("r1", "away")]), {"name": "unused"})
    row = result["rows"][0]
    assert row["homeLineup"] == HOME
    assert row["awayLineup"] == AWAY
    assert row["near"] == "home"
    assert row["serverPlayerId"] == "h1"
    assert result["rows"][0]["homeLineup"] is not result["homeLineup"]
    assert server_player(HOME, 1) == "h1"


def test_twelve_all_receive_in_rotation_four_then_serve_in_five():
    rallies = []
    for index in range(12):
        rallies.append(_rally(f"h{index}", "home"))
        rallies.append(_rally(f"a{index}", "away"))
    rallies.append(_rally("sideout", "home"))
    set_obj = _set(rallies, first_server="away")
    set_obj["homeRotation"] = 4
    set_obj["awayRotation"] = 3
    result = walk_set(set_obj)
    last = result["rows"][-1]
    assert last["homeScore"] == 12
    assert last["awayScore"] == 12
    assert last["server"] == "away"
    assert last["homeRotation"] == 4
    assert reference_rotation(last, "home") == 4
    assert result["homeScore"] == 13
    assert result["awayScore"] == 12
    assert result["homeRotation"] == 5
    assert result["server"] == "home"
    assert server_player(HOME, result["homeRotation"]) == "h5"


def test_replay_does_not_advance_rotation_or_score():
    set_obj = _set(
        [
            _rally("r1", "away"),
            _rally("r2", "replay"),
            _rally("r3", "away"),
        ]
    )
    result = walk_set(set_obj)
    rows = {row["rallyId"]: row for row in result["rows"]}
    assert rows["r2"]["awayScore"] == 1
    assert rows["r2"]["awayRotation"] == 2
    assert rows["r3"]["awayScore"] == 1
    assert rows["r3"]["awayRotation"] == 2
    assert rows["r3"]["server"] == "away"
    assert result["awayRotation"] == 2


def test_switch_toggles_near_before_the_named_rally():
    set_obj = _set(
        [_rally("r1", "home"), _rally("r2", "home")],
        changes=[{"id": "sw-1", "rallyId": "r2", "kind": "switch"}],
    )
    result = walk_set(set_obj)
    assert result["rows"][0]["near"] == "home"
    assert result["rows"][1]["near"] == "away"
    assert result["near"] == "away"
    assert result["homeScore"] == 2


def test_legacy_substitution_and_libero_records_stay_inert():
    set_obj = _set(
        [_rally("r1", "home")],
        changes=[
            {"id": "sub-1", "rallyId": "r1", "kind": "substitution", "team": "home", "slot": 1, "playerId": "h7"},
            {"id": "lib-1", "rallyId": "r1", "kind": "libero", "team": "home", "slot": 5, "playerId": "h7"},
            {"id": "ret-1", "rallyId": "r1", "kind": "return", "team": "home", "slot": 5},
        ],
    )
    result = walk_set(set_obj)
    assert result["rows"][0]["homeLineup"] == HOME
    assert result["rows"][0]["serverPlayerId"] == "h1"
    assert result["rows"][0]["homeRotation"] == 1
    assert result["homeScore"] == 1
    assert set_obj["changes"][0]["playerId"] == "h7"


def test_versioned_substitution_libero_and_return_apply_before_rally_and_preserve_slots():
    set_obj = _set(
        [_rally("r1", "home"), _rally("r2", "away")],
        changes=[
            {"id": "sub-1", "rallyId": "r1", "kind": "substitution", "team": "home", "slot": 1, "playerId": "h7", "lineupVersion": 1},
            {"id": "return-sub", "rallyId": "r2", "kind": "return", "team": "home", "slot": 1, "playerId": "h7", "lineupVersion": 1},
            {"id": "lib-1", "rallyId": "r2", "kind": "libero", "team": "away", "slot": 5, "playerId": "a7", "lineupVersion": 1},
            {"id": "return-lib", "rallyId": "r2", "kind": "return", "team": "away", "slot": 5, "playerId": "a7", "lineupVersion": 1},
        ],
    )
    result = walk_set(set_obj)
    assert result["rows"][0]["homeLineup"][0] == "h7"
    assert result["rows"][1]["homeLineup"][0] == "h1"
    assert result["rows"][1]["awayLineup"][4] == "a5"
    assert result["rows"][0]["homeRotation"] == 1
    assert result["conflicts"] == []
    assert set_obj["homeLineup"] == HOME


def test_duplicate_or_second_libero_change_is_conflicted_without_corrupting_lineup():
    set_obj = _set(
        [_rally("r1", "home"), _rally("r2", "home")],
        changes=[
            {"id": "lib-1", "rallyId": "r1", "kind": "libero", "team": "home", "slot": 5, "playerId": "h7", "lineupVersion": 1},
            {"id": "lib-2", "rallyId": "r2", "kind": "libero", "team": "home", "slot": 6, "playerId": "h8", "lineupVersion": 1},
        ],
    )
    result = walk_set(set_obj)
    assert result["rows"][0]["homeLineup"][4] == "h7"
    assert result["rows"][1]["homeLineup"] == result["rows"][0]["homeLineup"]
    assert any("two liberos" in conflict for conflict in result["conflicts"])


def test_libero_can_replace_a_substitute_then_return_to_the_substitute_and_starter():
    set_obj = _set(
        [_rally("r1", "home"), _rally("r2", "home"), _rally("r3", "home"), _rally("r4", "home")],
        changes=[
            {"id": "sub-1", "rallyId": "r1", "kind": "substitution", "team": "home", "slot": 1, "playerId": "h7", "lineupVersion": 1},
            {"id": "lib-1", "rallyId": "r2", "kind": "libero", "team": "home", "slot": 1, "playerId": "h8", "lineupVersion": 1},
            {"id": "return-lib", "rallyId": "r3", "kind": "return", "team": "home", "slot": 1, "playerId": "h8", "lineupVersion": 1},
            {"id": "return-sub", "rallyId": "r4", "kind": "return", "team": "home", "slot": 1, "playerId": "h7", "lineupVersion": 1},
        ],
    )
    result = walk_set(set_obj)
    assert [row["homeLineup"][0] for row in result["rows"]] == ["h7", "h8", "h7", "h1"]
    assert result["conflicts"] == []


def test_checkpoint_mismatch_is_reported_and_later_rows_follow_the_book():
    set_obj = _set(
        [_rally("r1", "home"), _rally("r2", "home")],
        changes=[
            {
                "id": "cp-1",
                "rallyId": "r2",
                "kind": "checkpoint",
                "homeScore": 4,
                "awayScore": 0,
            }
        ],
    )
    result = walk_set(set_obj)
    assert result["conflicts"]
    assert "r2" in result["conflicts"][0]
    assert result["rows"][1]["homeScore"] == 4
    assert result["rows"][1]["awayScore"] == 0
    assert result["homeScore"] == 5


def test_corrected_winner_replays_until_the_next_checkpoint():
    set_obj = _set(
        [_rally("r1", "away"), _rally("r2", "home"), _rally("r3", "home")],
        changes=[
            {
                "id": "cp-1",
                "rallyId": "r3",
                "kind": "checkpoint",
                "homeScore": 1,
                "awayScore": 1,
            }
        ],
    )
    first = walk_set(set_obj)
    assert first["conflicts"] == []
    assert first["rows"][2]["homeScore"] == 1
    assert first["rows"][2]["awayScore"] == 1
    set_obj["rallies"][0]["winner"] = "home"
    corrected = walk_set(set_obj)
    assert corrected["conflicts"]
    assert corrected["rows"][1]["homeScore"] == 1
    assert corrected["rows"][1]["awayScore"] == 0
    assert corrected["rows"][2]["homeScore"] == 1
    assert corrected["rows"][2]["awayScore"] == 1
    assert corrected["homeScore"] == 2
    assert set_obj["rallies"][0]["id"] == "r1"
    assert set_obj["rallies"][1]["id"] == "r2"


def test_sanction_awards_the_other_team_and_can_side_out():
    set_obj = _set(
        [_rally("r1", "home")],
        changes=[{"id": "san-1", "rallyId": "r1", "kind": "sanction", "team": "home"}],
    )
    result = walk_set(set_obj)
    assert result["rows"][0]["homeScore"] == 0
    assert result["rows"][0]["awayScore"] == 1
    assert result["rows"][0]["server"] == "away"
    assert result["rows"][0]["awayRotation"] == 2
    assert result["homeScore"] == 1
    assert result["awayScore"] == 1


def test_adjustment_changes_score_without_rotating():
    set_obj = _set(
        [_rally("r1", "home")],
        changes=[
            {
                "id": "adj-1",
                "rallyId": "r1",
                "kind": "adjustment",
                "team": "away",
                "delta": 2,
            }
        ],
    )
    result = walk_set(set_obj)
    assert result["rows"][0]["awayScore"] == 2
    assert result["rows"][0]["homeRotation"] == 1
    assert result["rows"][0]["server"] == "home"
    assert result["homeScore"] == 1
    assert result["awayScore"] == 2


def test_change_for_unknown_rally_is_a_conflict_and_ids_stay():
    set_obj = _set(
        [_rally("r1", "home")],
        changes=[{"id": "sw-missing", "rallyId": "missing", "kind": "switch"}],
    )
    result = walk_set(set_obj)
    assert any("missing" in item for item in result["conflicts"])
    assert result["rows"][0]["rallyId"] == "r1"
    assert result["near"] == "home"
