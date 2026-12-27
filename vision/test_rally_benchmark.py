import json
from pathlib import Path

import pytest

from vision import rally_benchmark
from vision.rally_benchmark import evaluate, project_labels, proposal_intervals, score


FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "benchmark"


def test_synthetic_project_reports_recovery_and_failure_kinds():
    report = evaluate(
        FIXTURES / "project.json",
        "synthetic-set",
        FIXTURES / "proposals.json",
        None,
        "end line",
        "fictional gym",
    )
    assert report["recoveredRallies"] == 1
    assert report["recoveryRate"] == 0.2
    assert report["decision"] == "fail"
    assert report["mergedProposalIds"] == ["merge-b-c"]
    assert report["splitRallyIds"] == ["rally-b"]
    assert report["truncatedRallyIds"] == ["rally-ace", "rally-b", "rally-c"]
    assert report["shortAceThresholdSeconds"] == 1.0
    assert report["shortAceCount"] == 1
    assert report["shortAceRecovered"] == 0
    assert report["shortAces"] == [{"rallyId": "rally-ace", "recovered": False}]
    assert report["duplicateProposalIds"] == ["duplicate-b"]
    assert report["extraProposalIds"] == ["extra"]
    assert report["missedRallyIds"] == ["rally-ace", "rally-b", "rally-c", "rally-e"]
    assert report["noOverlapRallyIds"] == ["rally-e"]


def test_boundary_touches_do_not_count_as_overlap():
    report = score(
        [{"id": "r1", "start": 1.0, "end": 2.0, "ace": False}],
        [
            {"id": "left", "start": 0.0, "end": 1.0},
            {"id": "right", "start": 2.0, "end": 3.0},
        ],
        camera="end line",
        venue="fictional gym",
    )
    assert report["recoveredRallies"] == 0
    assert report["missedRallyIds"] == ["r1"]
    assert report["extraProposalIds"] == ["left", "right"]


def test_ambiguous_whole_match_interval_recovers_no_rallies():
    report = score(
        [
            {"id": "r1", "start": 1.0, "end": 2.0, "ace": False},
            {"id": "r2", "start": 4.0, "end": 5.0, "ace": False},
        ],
        [{"id": "whole-match", "start": 0.0, "end": 6.0}],
        camera="end line",
        venue="fictional gym",
    )
    assert report["recoveredRallies"] == 0
    assert report["mergedProposalIds"] == ["whole-match"]
    assert report["missedRallyIds"] == ["r1", "r2"]


@pytest.mark.parametrize(
    "data",
    [
        [{"start": 1, "end": 1}],
        [{"start": -1, "end": 1}],
        [{"start": 0, "end": float("inf")}],
        [{"start": True, "end": 2}],
        [{"start": 0, "end": 1}, {"id": "1", "start": 2, "end": 3}],
    ],
)
def test_rejects_invalid_or_duplicate_proposals(data):
    with pytest.raises(ValueError):
        proposal_intervals(data)


def test_requires_confirmed_rally_endpoints_and_unique_labels():
    project = {"sets": [{"id": "s", "rallies": [{"id": "r", "start": 1, "confirmed": True}]}]}
    with pytest.raises(ValueError, match="both numeric start and end"):
        project_labels(project, "s")
    duplicate = {"sets": [{"id": "s", "rallies": [
        {"id": "r", "start": 1, "end": 2, "confirmed": True},
        {"id": "r", "start": 3, "end": 4, "confirmed": True},
    ]}]}
    with pytest.raises(ValueError, match="duplicate rally id"):
        project_labels(duplicate, "s")


def test_interval_json_accepts_project_style_wrapper():
    data = json.loads('{"intervals":[{"start":1,"end":2}]}')
    assert proposal_intervals(data) == [{"id": "1", "start": 1.0, "end": 2.0}]


def test_film_without_proposal_uses_source_timing_and_runs_tracker(tmp_path, monkeypatch):
    project_path = FIXTURES / "project.json"
    film_path = tmp_path / "fictional.mp4"
    film_path.touch()
    called = {}

    def fake_probe(source):
        called["source"] = source
        return {"times": [0.0, 2.0], "duration": 4.0}

    def fake_suggest(source, times, duration, proposal):
        called["proposal"] = proposal
        assert times == [0.0, 2.0]
        assert duration == 4.0
        return [{"start": 11.0, "end": 11.5}]

    monkeypatch.setattr(rally_benchmark, "probe_timing", fake_probe)
    monkeypatch.setattr(rally_benchmark, "suggest", fake_suggest)
    report = evaluate(project_path, "synthetic-set", None, film_path, "end line", "fictional gym")
    assert called["proposal"] is None
    assert called["source"] == film_path
    assert sorted(path.name for path in tmp_path.iterdir()) == ["fictional.mp4"]
    assert report["recoveredRallies"] == 1
    assert report["proposedIntervals"] == 1
