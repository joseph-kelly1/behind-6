"""Extract provisional local player observations from a short fixed-camera clip."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import av
import cv2

from scoring.rotations import walk_set
from vision.jersey import read_jersey


def load_project_lineup(project: dict, set_id: str, side: str,
                        rally_id: str | None = None) -> tuple[list[dict], list[dict]]:
    if not isinstance(project, dict) or not isinstance(project.get("sets"), list):
        raise ValueError("project JSON must contain a sets list")
    matches = [item for item in project["sets"] if isinstance(item, dict) and item.get("id") == set_id]
    if len(matches) != 1:
        raise ValueError(f"expected one set with id {set_id!r}")
    team = project.get(side)
    set_obj = matches[0]
    ids = set_obj.get(f"{side}Lineup")
    if rally_id is not None:
        rows = walk_set(set_obj, project).get("rows", [])
        active_row = next((row for row in rows if row.get("rallyId") == rally_id), None)
        if active_row is None:
            raise ValueError(f"unknown rally id {rally_id!r} in set {set_id!r}")
        ids = active_row.get(f"{side}Lineup")
    if not isinstance(team, dict) or not isinstance(team.get("players"), list) or not isinstance(ids, list):
        raise ValueError(f"project needs {side} players and {side}Lineup for the selected set")
    players_by_id = {p.get("id"): p for p in team["players"] if isinstance(p, dict)}
    players = [players_by_id[player_id] for player_id in ids if player_id in players_by_id]
    if len(players) != len(ids):
        raise ValueError("selected lineup contains a player missing from the project team")
    lineup = [{"id": p["id"], "jersey": _jersey_number(p.get("number"))} for p in players]
    return players, lineup


def _jersey_number(number) -> str | None:
    """A blank number means a plain shirt, so the player has no jersey to match."""
    text = "" if number is None else str(number).strip()
    return text or None


def _read_csv(path: Path, required: set[str]) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError(f"{path} needs columns: {', '.join(sorted(required))}")
        return list(reader)


def load_jersey_readings(path: Path | None) -> dict[int, list[dict]]:
    readings: dict[int, list[dict]] = {}
    if path is None:
        return readings
    fields = {"frame", "x1", "y1", "x2", "y2", "jersey", "confidence"}
    for row in _read_csv(path, fields):
        try:
            item = {key: float(row[key]) for key in ("x1", "y1", "x2", "y2", "confidence")}
            frame = int(row["frame"])
        except (TypeError, ValueError) as exc:
            raise ValueError("jersey readings need numeric frame, box and confidence values") from exc
        if not 0 <= item["confidence"] <= 1:
            raise ValueError("jersey reading confidence must be between zero and one")
        item["jersey"] = row["jersey"].strip() or None
        readings.setdefault(frame, []).append(item)
    return readings


def load_ball(path: Path | None) -> list[dict]:
    if path is None:
        return []
    fields = {"frame", "seconds", "x_px", "y_px", "confidence"}
    result = []
    for row in _read_csv(path, fields):
        if not row.get("x_px", "").strip() and not row.get("y_px", "").strip() and not row.get("confidence", "").strip():
            continue
        try:
            frame = int(row["frame"])
            x, y, confidence = (float(row[key]) for key in ("x_px", "y_px", "confidence"))
        except (TypeError, ValueError) as exc:
            raise ValueError("ball rows need numeric frame, x_px, y_px and confidence") from exc
        if math.isfinite(x) and math.isfinite(y) and 0 <= confidence <= 1:
            result.append({"frame": frame, "ball": [x, y], "confidence": confidence})
    return sorted(result, key=lambda item: item["frame"])


def _match_jersey(box: list[float], readings: list[dict]) -> tuple[str | None, float, bool]:
    best = None
    best_iou = 0.0
    x1, y1, x2, y2 = box
    for item in readings:
        ix1, iy1 = max(x1, item["x1"]), max(y1, item["y1"])
        ix2, iy2 = min(x2, item["x2"]), min(y2, item["y2"])
        intersection = max(0, ix2 - ix1) * max(0, iy2 - iy1)
        union = max(0, x2 - x1) * max(0, y2 - y1) + max(0, item["x2"] - item["x1"]) * max(0, item["y2"] - item["y1"]) - intersection
        overlap = intersection / union if union else 0
        if overlap > best_iou:
            best, best_iou = item, overlap
    if best is None or best_iou < 0.3:
        return None, 0.0, False
    return best["jersey"], best["confidence"] * min(1.0, best_iou / 0.6), True


def _boxes_from_mask(image, mask) -> list[list[float]]:
    mask = cv2.medianBlur(mask, 5)
    mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)), iterations=1)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    height, width = image.shape[:2]
    boxes = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        area = w * h
        aspect = h / max(w, 1)
        if area < width * height * 0.0008 or area > width * height * 0.18:
            continue
        if h < height * 0.08 or not 0.35 <= aspect <= 8.0:
            continue
        boxes.append([float(x), float(y), float(x + w), float(y + h)])
    return sorted(boxes, key=lambda box: (box[0], box[1]))


def _center(box: list[float]) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _moving_player_near(frames: list[dict], index: int, ball: list[float]) -> bool:
    detections = frames[index]["detections"]
    if not detections:
        return False
    centers = [_center(item["box"]) for item in detections]
    nearest = min(centers, key=lambda point: math.dist(point, ball))
    if math.dist(nearest, ball) > 85:
        return False
    nearby = []
    for other_index in (index - 2, index - 1, index + 1, index + 2):
        if 0 <= other_index < len(frames) and frames[other_index]["detections"]:
            nearby.append(min((_center(item["box"]) for item in frames[other_index]["detections"]),
                              key=lambda point: math.dist(point, nearest)))
    return any(math.dist(nearest, point) >= 3 for point in nearby)


def _event_candidates(ball_rows: list[dict], frames: list[dict], frame_height: int) -> list[dict]:
    """Use consecutive ball samples for motion cues and keep unsupported skills unknown."""
    events = []
    points = [row for row in ball_rows if row["confidence"] >= 0.35]
    for before, current, after in zip(points, points[1:], points[2:]):
        if current["frame"] != before["frame"] + 1 or after["frame"] != current["frame"] + 1:
            continue
        dx1 = current["ball"][0] - before["ball"][0]
        dx2 = after["ball"][0] - current["ball"][0]
        dy1 = current["ball"][1] - before["ball"][1]
        dy2 = after["ball"][1] - current["ball"][1]
        dig = (dy1 >= 8 and dy2 <= -8 and current["ball"][1] >= frame_height * 0.65
               and _moving_player_near(frames, current["frame"], current["ball"]))
        if dig or (dx1 * dx2 < 0 and abs(dx1) >= 8 and abs(dx2) >= 8):
            events.append({"id": f"motion-{current['frame']}", "time": frames[current["frame"]]["time"],
                           "ball": current["ball"], "cue": "near_ball",
                           "candidateSkill": "dig" if dig else None, "radius": 85})
    return events


def observe(film: Path, project: dict, set_id: str, side: str, *, ball_csv: Path | None = None,
            jersey_csv: Path | None = None, auto_jersey: bool = False,
            jersey_crop_dir: Path | None = None, rally_id: str | None = None) -> dict:
    players, lineup = load_project_lineup(project, set_id, side, rally_id)
    readings = load_jersey_readings(jersey_csv)
    ball_rows = load_ball(ball_csv)
    frames = []
    frame_height = 0
    subtractor = cv2.createBackgroundSubtractorMOG2(history=90, varThreshold=28, detectShadows=False)
    with av.open(str(film)) as container:
        stream = container.streams.video[0]
        origin = None
        for index, frame in enumerate(container.decode(stream)):
            stamp = float(frame.pts * frame.time_base) if frame.pts is not None else index / float(stream.average_rate or 30)
            origin = stamp if origin is None else origin
            image = frame.to_ndarray(format="bgr24")
            frame_height = image.shape[0]
            detections = []
            mask = subtractor.apply(image)
            # Ignore the first seconds while the background model learns the fixed camera scene.
            if index >= 12:
                for box in _boxes_from_mask(image, mask):
                    jersey, confidence, manual_match = _match_jersey(box, readings.get(index, []))
                    x1, y1, x2, y2 = (int(value) for value in box)
                    crop = image[y1:y2, x1:x2]
                    if jersey_crop_dir is not None:
                        jersey_crop_dir.mkdir(parents=True, exist_ok=True)
                        cv2.imwrite(str(jersey_crop_dir / f"frame-{index:06d}-box-{x1}-{y1}.png"), crop)
                    if auto_jersey and not manual_match:
                        reading = read_jersey(crop)
                        jersey, confidence = reading["jersey"], reading["confidence"]
                    detections.append({"box": box, "jersey": jersey, "jerseyConfidence": confidence, "truthPlayerId": None})
            frames.append({"time": stamp - origin, "detections": detections})
    if not frames:
        raise ValueError("film has no decodable video frames")
    ball_rows = [row for row in ball_rows if 0 <= row["frame"] < len(frames)]
    return {"players": players, "lineup": lineup, "frames": frames,
            "events": _event_candidates(ball_rows, frames, frame_height), "labels": []}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--film", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--set-id", required=True)
    parser.add_argument("--rally-id", help="use the active lineup immediately before this rally")
    parser.add_argument("--side", choices=("home", "away"), required=True)
    parser.add_argument("--ball-csv", type=Path)
    parser.add_argument("--jersey-csv", type=Path)
    parser.add_argument("--auto-jersey", action="store_true",
                        help="try local OpenCV templates on each detected upper torso; abstains on weak matches")
    parser.add_argument("--jersey-crop-dir", type=Path,
                        help="save detected motion box crops for manual review or local crop testing")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        project = json.loads(args.project.read_text(encoding="utf-8"))
        fixture = observe(args.film, project, args.set_id, args.side, ball_csv=args.ball_csv,
                          jersey_csv=args.jersey_csv, auto_jersey=args.auto_jersey,
                          jersey_crop_dir=args.jersey_crop_dir, rally_id=args.rally_id)
        args.output.write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
