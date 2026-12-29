import json
from pathlib import Path

import pytest

from vision import endpoint_benchmark

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "benchmark"


def test_fictional_fixture_reports_errors_per_camera_and_skill(capsys):
    endpoint_benchmark.main([
        "--reference", str(FIXTURES / "endpoints-reference.json"),
        "--candidate", str(FIXTURES / "endpoints-candidate.json"),
        "--camera", "synthetic-set=end line",
    ])
    attack, serve = json.loads(capsys.readouterr().out)["rows"]
    assert (attack["camera"], attack["skill"], attack["count"], attack["measured"]) == ("end line", "attack", 3, 2)
    assert attack["missingShare"] == pytest.approx(1 / 3)
    assert attack["medianMetres"] == pytest.approx(0.75)
    assert attack["p90Metres"] == pytest.approx(0.95)
    assert attack["decision"] == "fail"
    assert serve["decision"] == "pass"


def test_nothing_measured_is_unavailable_and_nothing_marked_has_no_rows():
    marked = {"sets": [{"id": "s", "rallies": [{"contacts": [{"id": "a", "skill": "dig", "end": {"x": 1, "y": 2}}]}]}]}
    empty = {"sets": []}
    row = endpoint_benchmark.compare(marked, empty, {})["rows"][0]
    assert (row["medianMetres"], row["p90Metres"], row["missingShare"], row["decision"]) == (None, None, 1.0, "unavailable")
    assert endpoint_benchmark.compare(empty, marked, {})["rows"] == []
    with pytest.raises(ValueError, match="sets list"):
        endpoint_benchmark.compare({}, empty, {})


@pytest.mark.parametrize("measured,decision", [(1, "not enough measured points"), (8, "not enough measured points"), (9, "pass")])
def test_a_pass_needs_enough_of_the_marked_points(measured, decision):
    def export(count):
        contacts = [{"id": str(index), "skill": "dig", "end": {"x": 1, "y": 2}} for index in range(count)]
        return {"sets": [{"id": "s", "rallies": [{"contacts": contacts}]}]}

    result = endpoint_benchmark.compare(export(10), export(measured), {})
    assert result["minimumMeasuredShare"] == 0.9
    assert result["rows"][0]["decision"] == decision
