"""Compare floor endpoints in two project exports.

The reference export holds independently marked floor points. The candidate
export holds the points under test. Contacts match by set id and contact id.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from statistics import median

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vision.rally_benchmark import load_json

TARGET_METRES = 0.75
# A median over a few of the marked points says little about the rest, so a pass needs this share measured.
MIN_MEASURED_SHARE = 0.9


def contact_ends(project: object, label: str) -> dict[tuple[str, str], tuple[str, tuple[float, float] | None]]:
    if not isinstance(project, dict) or not isinstance(project.get("sets"), list):
        raise ValueError(f"{label} project JSON must have a sets list")
    found = {}
    try:
        for set_obj in project["sets"]:
            for rally in set_obj["rallies"]:
                for contact in rally["contacts"]:
                    point = contact.get("end")
                    if point is not None:
                        point = (float(point["x"]), float(point["y"]))
                        if not all(math.isfinite(value) for value in point):
                            raise ValueError(f"{label} contact {contact['id']} has a point that is not finite")
                    found[(set_obj["id"], contact["id"])] = (contact["skill"], point)
    except (KeyError, TypeError) as exc:
        raise ValueError(f"{label} project JSON has an incomplete set, rally or contact") from exc
    return found


def percentile(values: list[float], share: float) -> float:
    """Linear interpolation between the two nearest ranks."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * share
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def compare(reference: object, candidate: object, cameras: dict[str, str]) -> dict:
    marked = contact_ends(reference, "reference")
    tested = contact_ends(candidate, "candidate")
    groups: dict[tuple[str, str], dict] = {}
    for key, (skill, point) in marked.items():
        if point is None:
            continue
        group = groups.setdefault((cameras.get(key[0], "unlabeled"), skill), {"count": 0, "errors": []})
        group["count"] += 1
        other = tested.get(key, (skill, None))[1]
        if other is not None:
            group["errors"].append(math.dist(point, other))
    rows = []
    for (camera, skill), group in sorted(groups.items()):
        errors = group["errors"]
        middle = median(errors) if errors else None
        if middle is None:
            decision = "unavailable"
        elif middle >= TARGET_METRES:
            decision = "fail"
        elif len(errors) < MIN_MEASURED_SHARE * group["count"]:
            decision = "not enough measured points"
        else:
            decision = "pass"
        rows.append({
            "camera": camera,
            "skill": skill,
            "count": group["count"],
            "measured": len(errors),
            "missingShare": 1 - len(errors) / group["count"],
            "medianMetres": middle,
            "p90Metres": percentile(errors, 0.9) if errors else None,
            "decision": decision,
        })
    return {"targetMedianMetres": TARGET_METRES, "minimumMeasuredShare": MIN_MEASURED_SHARE, "rows": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True, help="project export with independently marked floor points")
    parser.add_argument("--candidate", type=Path, required=True, help="project export with the points under test")
    parser.add_argument("--camera", action="append", default=[], metavar="SET_ID=LABEL", help="camera position of a set")
    args = parser.parse_args(argv)
    cameras = {}
    for item in args.camera:
        set_id, separator, label = item.partition("=")
        if not separator or not set_id or not label:
            parser.error("--camera must look like SET_ID=LABEL")
        cameras[set_id] = label
    try:
        result = compare(load_json(args.reference), load_json(args.candidate), cameras)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
