import pytest

from scoring.rules import _format_player, rule_warnings, rules_problem
from server.validate import validate_project
from fixtures.sample import sample_project


def test_unknown_keys_and_unset_rules_are_accepted():
    assert rules_problem({"maxSubstitutions": "many", "note": "keep", "winBy": None}) is None


@pytest.mark.parametrize("rules", [{"winBy": 0}, {"pointCap": "30"}, {"setsInMatch": True},
                                   {"substitutionsPerSet": -1}, {"liberoMayServe": 1}])
def test_the_server_rejects_unusable_rule_values(rules):
    project = sample_project({"set-1": "vid_sample", "set-2": "vid_sample"})
    project["rules"] = rules
    with pytest.raises(ValueError, match="Project rules"):
        validate_project(project)


def test_a_project_without_rules_has_no_warnings():
    assert rule_warnings(sample_project({"set-1": "v", "set-2": "v"})) == []


def test_a_blank_number_prints_the_name_alone():
    assert _format_player({"name": "Sam", "number": ""}) == "Sam"
    assert _format_player({"name": "Sam", "number": "   "}) == "Sam"
    assert _format_player({"name": "Sam", "number": "7"}) == "#7 Sam"
