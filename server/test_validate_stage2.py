from fixtures.sample import sample_project
from server.validate import validate_project


def _project():
    return sample_project({"set-1": "vid_sample", "set-2": "vid_sample"})


def test_old_version_one_project_still_validates():
    project = _project()
    assert validate_project(project)["version"] == 1
    assert "changes" not in project["sets"][0]


def test_stage_two_optional_fields_and_extras_are_accepted():
    project = _project()
    project["rubricVersion"] = "club-2026"
    project["rules"] = {"maxSubstitutions": 12, "allowLibero": True, "note": "keep"}
    project["extraNote"] = "keep-me"
    set_obj = project["sets"][0]
    set_obj["homeSetters"] = [4]
    set_obj["awaySetters"] = [3, 6]
    set_obj["changes"] = [
        {"id": "sw-1", "rallyId": "r2", "kind": "switch"},
        {
            "id": "sub-1",
            "rallyId": "r1",
            "kind": "substitution",
            "team": "home",
            "slot": 2,
            "playerId": "h7",
        },
        {
            "id": "cp-1",
            "rallyId": "r10",
            "kind": "checkpoint",
            "homeScore": 7,
            "awayScore": 3,
        },
    ]
    rally = set_obj["rallies"][0]
    rally["cause"] = "attackError"
    contact = rally["contacts"][0]
    contact["type"] = "jump"
    contact["target"] = "5"
    contact["tempo"] = "high"
    contact["linkedId"] = rally["contacts"][1]["id"]
    contact["assist"] = False
    contact["opportunity"] = True
    contact["controlled"] = True
    contact["disputed"] = False
    contact["participants"] = ["h1"]
    contact["blockCredit"] = "touch"
    contact["customTag"] = "keep-contact"
    saved = validate_project(project)
    assert saved["extraNote"] == "keep-me"
    assert saved["sets"][0]["changes"][1]["kind"] == "substitution"
    assert saved["sets"][0]["rallies"][0]["contacts"][0]["customTag"] == "keep-contact"


def test_invalid_rotation_change_and_contact_fields_are_rejected():
    project = _project()
    project["sets"][0]["changes"] = [{"id": "bad", "rallyId": "r1", "kind": "timeout"}]
    try:
        validate_project(project)
        raise AssertionError("unknown change kind should fail")
    except ValueError as exc:
        assert "kind" in str(exc)

    project = _project()
    project["sets"][0]["rallies"][0]["contacts"][0]["blockCredit"] = "stuff"
    try:
        validate_project(project)
        raise AssertionError("unknown block credit should fail")
    except ValueError as exc:
        assert "blockCredit" in str(exc)

    project = _project()
    project["sets"][0]["homeSetters"] = [0]
    try:
        validate_project(project)
        raise AssertionError("setter slot 0 should fail")
    except ValueError as exc:
        assert "homeSetters" in str(exc)


def test_opted_in_lineup_changes_require_valid_team_slot_player_and_rally():
    project = _project()
    change = {"id": "sub-new", "rallyId": "r1", "kind": "substitution", "team": "home", "slot": 1, "playerId": "h7", "lineupVersion": 1}
    project["sets"][0]["changes"] = [change]
    assert validate_project(project)["sets"][0]["changes"][0]["lineupVersion"] == 1
    for field, value in (("slot", 7), ("team", "neutral"), ("playerId", "missing"), ("rallyId", "missing")):
        broken = _project()
        bad = {**change, field: value}
        broken["sets"][0]["changes"] = [bad]
        try:
            validate_project(broken)
            raise AssertionError(f"invalid {field} should fail")
        except ValueError:
            pass
