import json
from fractions import Fraction
from pathlib import Path

import av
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
        called["probes"] = called.get("probes", 0) + 1
        return {"times": [0.0, 2.0], "duration": 4.0}

    def fake_suggest(source, times, duration, proposal):
        called["proposal"] = proposal
        assert times == [0.0, 2.0]
        assert duration == 4.0
        return [{"start": 11.0, "end": 11.5}]

    monkeypatch.setattr(rally_benchmark, "probe_timing", fake_probe)
    monkeypatch.setattr(rally_benchmark, "suggest", fake_suggest)
    monkeypatch.setattr(rally_benchmark, "unplayable_intervals", lambda times, proposals, duration: set())
    report = evaluate(project_path, "synthetic-set", None, film_path, "end line", "fictional gym")
    assert called["proposal"] is None
    assert called["source"] == film_path
    assert called["probes"] == 1
    assert sorted(path.name for path in tmp_path.iterdir()) == ["fictional.mp4"]
    assert report["recoveredRallies"] == 1
    assert report["proposedIntervals"] == 1


def _write_vfr_film(path):
    with av.open(str(path), mode="w") as output:
        video = output.add_stream("libx264", rate=10)
        video.codec_context.width = 64
        video.codec_context.height = 64
        video.codec_context.pix_fmt = "yuv420p"
        video.codec_context.time_base = Fraction(1, 1000)
        video.time_base = Fraction(1, 1000)
        for pts in (0, 100, 200, 300, 400, 500, 700, 900, 1100, 1300, 1500, 1700, 1900):
            frame = av.VideoFrame(64, 64, "yuv420p")
            frame.pts = pts
            frame.time_base = Fraction(1, 1000)
            for packet in video.encode(frame):
                output.mux(packet)
        for packet in video.encode():
            output.mux(packet)


def test_padding_clamps_edges_and_never_crosses_separate_intervals():
    source = [
        {"id": "edge", "start": 0.0, "end": 1.0},
        {"id": "middle-a", "start": 2.0, "end": 3.0},
        {"id": "middle-b", "start": 4.0, "end": 5.0},
        {"id": "overlap", "start": 4.5, "end": 5.5},
    ]
    adjusted = rally_benchmark.pad_intervals(source, 60, 6)
    assert adjusted[0]["start"] == 0
    assert adjusted[0]["end"] <= adjusted[1]["start"]
    assert adjusted[1]["end"] <= adjusted[2]["start"]
    assert adjusted[2]["start"] < adjusted[3]["end"]
    assert adjusted[3]["end"] == 6
    assert source[0]["end"] == 1.0


def test_padding_preserves_touching_and_tiny_gap_windows():
    touching = [
        {"id": "left", "start": 1.0, "end": 2.0},
        {"id": "right", "start": 2.0, "end": 3.0},
    ]
    adjusted = rally_benchmark.pad_intervals(touching, 0, 10)
    assert adjusted == touching

    adjusted_with_padding = rally_benchmark.pad_intervals(touching, 0.3, 10)
    assert adjusted_with_padding == [
        {"id": "left", "start": 0.7, "end": 2.0},
        {"id": "right", "start": 2.0, "end": 3.3},
    ]

    tiny_gap = [
        {"id": "left", "start": 1.0, "end": 2.0},
        {"id": "right", "start": 2.0000001, "end": 3.0},
    ]
    adjusted = rally_benchmark.pad_intervals(tiny_gap, 0, 10)
    assert adjusted[0]["start"] == tiny_gap[0]["start"]
    assert adjusted[0]["end"] == tiny_gap[0]["end"]
    assert adjusted[1]["start"] == tiny_gap[1]["start"]
    assert adjusted[1]["end"] == tiny_gap[1]["end"]


def test_padding_never_reverses_proposals_beyond_film():
    proposal = [{"id": "outside", "start": 20.0, "end": 22.0}]
    adjusted = rally_benchmark.pad_intervals(proposal, 0.1, 10)
    assert adjusted == [{"id": "outside", "start": 10, "end": 10}]
    assert rally_benchmark.unplayable_intervals([0.0, 5.0, 9.0], adjusted, 10) == {"outside"}


def test_vfr_gap_without_frame_near_proposal_edge_is_unplayable():
    timestamps = [0.0, 0.1, 0.2, 0.8, 0.9]
    proposal = [{"id": "gap-edge", "start": 0.3, "end": 0.9}]
    assert rally_benchmark.unplayable_intervals(timestamps, proposal, 1.0) == {"gap-edge"}


def test_padding_does_not_recover_baseline_unplayable_proposal_on_film(tmp_path, monkeypatch):
    film = tmp_path / "film.mp4"
    film.touch()
    project = FIXTURES / "project.json"
    duration = 10.0
    proposal_path = tmp_path / "proposal.json"
    proposal_path.write_text(json.dumps([{"id": "1", "start": 10.1, "end": 10.3}]))
    monkeypatch.setattr(rally_benchmark, "probe_timing", lambda source: {"times": [0.0, 5.0, 9.8], "duration": duration})
    report = evaluate(project, "synthetic-set", proposal_path, film, "end line", "fictional gym", 60)
    padded = report["paddedComparison"]["adjustedMetrics"]
    assert padded["recoveredRallies"] == 0
    assert padded["unplayableProposalIds"] == ["1"]


@pytest.mark.parametrize("padding", [-0.1, float("inf"), 60.01, True])
def test_padding_rejects_values_outside_finite_bounded_range(padding):
    with pytest.raises(ValueError, match="padding seconds"):
        rally_benchmark.pad_intervals([], padding, 5)


def test_film_reports_unplayable_proposals_and_padded_metrics(tmp_path):
    film = tmp_path / "vfr.mp4"
    _write_vfr_film(film)
    timing = rally_benchmark.probe_timing(film)
    deltas = [right - left for left, right in zip(timing["times"], timing["times"][1:])]
    assert len(set(deltas)) > 1
    proposals = [
        {"id": "playable", "start": 0.0, "end": 0.5},
        {"id": "outside", "start": timing["duration"] + 1, "end": timing["duration"] + 2},
    ]
    bad = rally_benchmark.unplayable_intervals(timing["times"], proposals, timing["duration"])
    assert bad == {"outside"}
    labels = [{"id": "r", "start": 0.0, "end": 0.5, "ace": False}]
    report = score(labels, proposals, camera="end line", venue="fictional gym", unplayable_ids=bad)
    assert report["recoveredRallies"] == 1
    assert report["unplayableProposalIds"] == ["outside"]
