"""The Python half of the parity check. web/src/domain/parity.test.ts is the other half."""

from __future__ import annotations

import json

from fixtures.parity.generate import HERE, build
from server.validate import validate_project


def _load(name: str):
    return json.loads((HERE / name).read_text())


def test_the_shared_projects_are_valid():
    for project in _load("projects.json"):
        validate_project(project)


def test_python_still_produces_the_shared_expected_output():
    assert json.loads(json.dumps(build())) == _load("expected.json")


def test_expected_output_matches_the_numbers_worked_out_by_hand():
    hand = _load("hand.json")
    for result in _load("expected.json"):
        want = hand[result["name"]]
        sets = [item["id"] for item in _set_objects(result["name"])]
        assert {sid: [walk["homeScore"], walk["awayScore"]] for sid, walk in zip(sets, result["walks"])} == want["scores"]
        assert {sid: len(walk["conflicts"]) for sid, walk in zip(sets, result["walks"])} == want["conflicts"]
        assert [[row["code"], row["setId"], row["rallyId"]] for row in result["warnings"]] == want["warnings"]
        full = result["stats"][0]["result"]
        rows = {row["team"]: row for row in full["teams"]}
        rows.update({f"{row['team']}:{row.get('playerId') or ''}": row for row in full["players"]})
        for key, numbers in {**want["teams"], **want["players"]}.items():
            for field, value in numbers.items():
                # The expected file leaves out empty values.
                empty = "0.000" if field.endswith(("Display", "PctDisplay")) else 0
                found = rows[key].get(field)
                assert (found if found is not None else (None if value is None else empty)) == value, (result["name"], key, field)
        conceded = {f"{row['team']}:{row['playerId'] or ''}": row["pointsConceded"]
                    for row in result["verified"] if row["pointsConceded"]}
        assert conceded == want["verifiedConceded"]
        for set_id, value in want["teamPointsConceded"].items():
            assert result["teamPointsConceded"][set_id] == value


def _set_objects(name: str) -> list[dict]:
    return next(item for item in _load("projects.json") if item["name"] == name)["sets"]
