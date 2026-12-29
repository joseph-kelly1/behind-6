"""Score local rally interval proposals against a reviewed project set."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import av

from server.vision_bridge import probe_timing
from vision.media import suggest

RECOVERY_THRESHOLD = 0.98
SHORT_ACE_SECONDS = 1.0
MAX_PADDING_SECONDS = 60.0


def load_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON from {path}: {exc}") from exc


def project_labels(project: object, set_id: str) -> tuple[dict, list[dict]]:
    if not isinstance(project, dict) or not isinstance(project.get("sets"), list):
        raise ValueError("project JSON must have a sets list")
    matches = [item for item in project["sets"] if isinstance(item, dict) and item.get("id") == set_id]
    if len(matches) != 1:
        raise ValueError(f"expected one set with id {set_id!r}")
    set_obj = matches[0]
    rallies = set_obj.get("rallies")
    if not isinstance(rallies, list):
        raise ValueError("selected set must have a rallies list")
    labels = []
    seen = set()
    for rally in rallies:
        if not isinstance(rally, dict) or not isinstance(rally.get("id"), str) or not rally["id"]:
            raise ValueError("each rally must have a nonempty id")
        if rally["id"] in seen:
            raise ValueError(f"duplicate rally id {rally['id']!r}")
        seen.add(rally["id"])
        if rally.get("confirmed") is not True:
            continue
        start, end = _valid_pair(rally.get("start"), rally.get("end"), f"rally {rally['id']}")
        labels.append({"id": rally["id"], "start": start, "end": end, "ace": _is_ace(rally)})
    if not labels:
        raise ValueError("selected set has no confirmed rallies with both endpoints")
    return set_obj, labels


def proposal_intervals(data: object) -> list[dict]:
    rows = data.get("intervals") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ValueError("interval JSON must be a list or an object with an intervals list")
    intervals = []
    seen_ids = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"proposal {index + 1} must be an object")
        start, end = _valid_pair(row.get("start"), row.get("end"), f"proposal {index + 1}")
        proposal_id = str(row.get("id", index + 1))
        if not proposal_id or proposal_id in seen_ids:
            raise ValueError(f"proposal {index + 1} has a missing or duplicate id")
        seen_ids.add(proposal_id)
        intervals.append({"id": proposal_id, "start": start, "end": end})
    return intervals


def score(labels: list[dict], proposals: list[dict], *, camera: str, venue: str, unplayable_ids: set[str] | None = None) -> dict:
    if not camera.strip() or not venue.strip():
        raise ValueError("camera and venue must be nonempty")
    unplayable_ids = unplayable_ids or set()
    links = []
    duplicate_ids = []
    unique_bounds = set()
    for proposal in proposals:
        bounds = (proposal["start"], proposal["end"])
        if bounds in unique_bounds:
            duplicate_ids.append(proposal["id"])
        unique_bounds.add(bounds)
    label_hits = [[] for _ in labels]
    proposal_hits = [[] for _ in proposals]
    for li, label in enumerate(labels):
        for pi, proposal in enumerate(proposals):
            if proposal["id"] in unplayable_ids:
                continue
            # Half open ranges make a shared boundary a touch, not an overlap.
            if label["start"] < proposal["end"] and proposal["start"] < label["end"]:
                label_hits[li].append(pi)
                proposal_hits[pi].append(li)
                links.append({"rallyId": label["id"], "proposalId": proposal["id"]})

    recovered_indices = {
        li
        for li, label in enumerate(labels)
        if len(label_hits[li]) == 1
        and len(proposal_hits[label_hits[li][0]]) == 1
        and proposals[label_hits[li][0]]["start"] <= label["start"]
        and proposals[label_hits[li][0]]["end"] >= label["end"]
    }
    recovered = len(recovered_indices)
    merged = [proposals[i]["id"] for i, hits in enumerate(proposal_hits) if len(hits) > 1]
    split = [labels[i]["id"] for i, hits in enumerate(label_hits) if len(hits) > 1]
    truncated = []
    for i, hits in enumerate(label_hits):
        if hits and not any(
            proposals[j]["start"] <= labels[i]["start"] and proposals[j]["end"] >= labels[i]["end"]
            for j in hits
        ):
            truncated.append(labels[i]["id"])
    missed = [labels[i]["id"] for i in range(len(labels)) if i not in recovered_indices]
    no_overlap = [labels[i]["id"] for i, hits in enumerate(label_hits) if not hits]
    extras = [proposals[i]["id"] for i, hits in enumerate(proposal_hits) if not hits]
    short_ace_labels = [
        (i, label) for i, label in enumerate(labels)
        if label["ace"] and label["end"] - label["start"] <= SHORT_ACE_SECONDS
    ]
    short_ace_results = [
        {"rallyId": label["id"], "recovered": i in recovered_indices}
        for i, label in short_ace_labels
    ]
    rate = recovered / len(labels)
    return {
        "camera": camera,
        "venue": venue,
        "labeledRallies": len(labels),
        "recoveredRallies": recovered,
        "recoveryRate": rate,
        "threshold": RECOVERY_THRESHOLD,
        "decision": "pass" if rate >= RECOVERY_THRESHOLD else "fail",
        "proposedIntervals": len(proposals),
        "mergedProposalIds": merged,
        "splitRallyIds": split,
        "duplicateProposalIds": duplicate_ids,
        "truncatedRallyIds": truncated,
        "shortAceThresholdSeconds": SHORT_ACE_SECONDS,
        "shortAceCount": len(short_ace_results),
        "shortAceRecovered": sum(item["recovered"] for item in short_ace_results),
        "shortAces": short_ace_results,
        "extraProposalIds": extras,
        "missedRallyIds": missed,
        "noOverlapRallyIds": no_overlap,
        "overlaps": links,
        "unplayableProposalIds": sorted(unplayable_ids),
    }


def pad_intervals(proposals: list[dict], seconds: float, duration: float) -> list[dict]:
    """Expand proposal intervals without using labels or joining separate proposals."""
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds < 0 or seconds > MAX_PADDING_SECONDS:
        raise ValueError(f"padding seconds must be finite and between 0 and {MAX_PADDING_SECONDS:g}")
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("film duration must be finite and positive")
    ordered = sorted(enumerate(proposals), key=lambda pair: (pair[1]["start"], pair[1]["end"]))
    left_limits = [0.0] * len(proposals)
    right_limits = [duration] * len(proposals)
    for left_position, (left_index, left) in enumerate(ordered):
        for right_index, right in ordered[left_position + 1 :]:
            if left["end"] <= right["start"]:
                boundary = (left["end"] + right["start"]) / 2
                right_limits[left_index] = min(right_limits[left_index], boundary)
                left_limits[right_index] = max(left_limits[right_index], boundary)
    result = []
    for index, proposal in enumerate(proposals):
        result.append({
            "id": proposal["id"],
            "start": max(left_limits[index], max(0.0, proposal["start"] - seconds)),
            "end": min(right_limits[index], duration, proposal["end"] + seconds),
        })
    return result


def unplayable_intervals(film: Path, proposals: list[dict], duration: float) -> set[str]:
    """Find proposals with no decodable frame near either requested clip end."""
    timestamps = []
    with av.open(str(film)) as container:
        if not container.streams.video:
            raise ValueError(f"no video stream in {film}")
        stream = container.streams.video[0]
        origin = float(stream.start_time * stream.time_base) if stream.start_time is not None else 0.0
        for frame in container.decode(video=0):
            if frame.pts is not None:
                timestamps.append(float(frame.pts * frame.time_base) - origin)
    if not timestamps:
        return {proposal["id"] for proposal in proposals}
    bad = set()
    for proposal in proposals:
        start, end = proposal["start"], proposal["end"]
        inside = [stamp for stamp in timestamps if start <= stamp < end and stamp < duration]
        if not inside or start >= duration or end <= 0:
            bad.add(proposal["id"])
            continue
        # Both clip edges need source coverage. A single frame only covers short clips.
        if inside[0] > start + 0.25 or inside[-1] < end - 0.25:
            bad.add(proposal["id"])
    return bad


def evaluate(project_path: Path, set_id: str, proposal_path: Path | None, film: Path | None, camera: str, venue: str, padding_seconds: float | None = None) -> dict:
    _set_obj, labels = project_labels(load_json(project_path), set_id)
    if film is None:
        if proposal_path is None:
            raise ValueError("proposal JSON is required without film")
        proposals = proposal_intervals(load_json(proposal_path))
    else:
        info = probe_timing(film)
        raw_proposals = suggest(film, info["times"], info["duration"], proposal_path)
        proposals = proposal_intervals(raw_proposals)
    baseline_unplayable = unplayable_intervals(film, proposals, probe_timing(film)["duration"]) if film is not None else set()
    report = score(labels, proposals, camera=camera, venue=venue, unplayable_ids=baseline_unplayable)
    if padding_seconds is not None:
        if film is None:
            raise ValueError("--padding-seconds requires --film so adjusted clips can be checked against source frames")
        duration = probe_timing(film)["duration"]
        adjusted = pad_intervals(proposals, padding_seconds, duration)
        unplayable = unplayable_intervals(film, adjusted, duration)
        adjusted_report = score(labels, adjusted, camera=camera, venue=venue, unplayable_ids=unplayable)
        report["paddedComparison"] = {
            "paddingSeconds": float(padding_seconds),
            "adjustedMetrics": adjusted_report,
            "adjustedIntervals": adjusted,
        }
    return report


def _valid_pair(start: object, end: object, label: str) -> tuple[float, float]:
    if isinstance(start, bool) or isinstance(end, bool):
        raise ValueError(f"{label} start and end must be finite numbers")
    if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
        raise ValueError(f"{label} needs both numeric start and end")
    start, end = float(start), float(end)
    if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
        raise ValueError(f"{label} needs finite times with 0 <= start < end")
    return start, end


def _is_ace(rally: dict) -> bool:
    if rally.get("cause") == "ace":
        return True
    contacts = rally.get("contacts")
    return isinstance(contacts, list) and any(
        isinstance(contact, dict) and contact.get("skill") == "serve" and contact.get("outcome") == "ace"
        for contact in contacts
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True, help="project JSON export")
    parser.add_argument("--set-id", required=True, help="selected set id")
    parser.add_argument("--proposal", type=Path, help="proposal JSON, or starter manifest with --film")
    parser.add_argument("--film", type=Path, help="original film for vision.media.suggest")
    parser.add_argument("--camera", required=True, help="camera position label")
    parser.add_argument("--venue", required=True, help="venue label")
    parser.add_argument("--padding-seconds", type=float, help=f"opt-in comparison with up to this much padding per side (0 to {MAX_PADDING_SECONDS:g}); requires --film")
    args = parser.parse_args(argv)
    if args.film is None and args.proposal is None:
        parser.error("--proposal is required unless --film is provided")
    try:
        result = evaluate(args.project, args.set_id, args.proposal, args.film, args.camera, args.venue, args.padding_seconds)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
