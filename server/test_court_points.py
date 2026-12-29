import copy

import pytest

from server.validate import validate_project


def _project(origin: dict) -> dict:
    contact = {
        "id": "c1", "time": 1.0, "team": "home", "playerId": None, "skill": "attack",
        "outcome": "play", "grade": "", "phase": "", "origin": origin, "end": None, "nextId": None,
    }
    team = {"name": "Team", "players": [{"id": "p1", "name": "Sam", "number": "1"}]}
    return {
        "version": 1, "revision": 1, "name": "Match", "home": team, "away": copy.deepcopy(team), "filters": [],
        "sets": [{
            "id": "s1", "name": "Set 1", "videoId": None, "duration": 10, "fps": 30, "near": "home",
            "firstServer": "home", "homeLineup": [], "awayLineup": [], "homeRotation": 1,
            "awayRotation": 1, "complete": False,
            "rallies": [{"id": "r1", "start": 0, "end": 5, "winner": None, "confirmed": False, "contacts": [contact]}],
        }],
    }


def test_estimated_point_flag_is_optional_and_boolean():
    validate_project(_project({"x": 1, "y": 2}))
    validate_project(_project({"x": 1, "y": 2, "estimated": True}))
    with pytest.raises(ValueError, match="estimated must be a boolean"):
        validate_project(_project({"x": 1, "y": 2, "estimated": "yes"}))
