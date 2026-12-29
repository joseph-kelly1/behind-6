"""Validate saved camera calibrations and the source record of a placed point."""

from __future__ import annotations

import math
import sys

POINT_TYPES = {"floor", "takeoff", "ball"}
COORDINATE_SOURCES = {"videoClick", "courtClick"}
REVIEW_STATES = {"placed", "needsReview", "kept"}
# Court lines across the floor, in metres from the near end line.
CROSS_LINES = {0, 6, 9, 12, 18}


def _number(value: object) -> bool:
    return type(value) in (int, float) and -sys.float_info.max <= value <= sys.float_info.max


def _pixel(value: object) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(_number(item) for item in value)


def _court(value: object) -> bool:
    if not isinstance(value, dict) or not _number(value.get("x")) or not _number(value.get("y")):
        return False
    return "estimated" not in value or isinstance(value["estimated"], bool)


def _corners(corners: object) -> None:
    """The same rule as cornersProblem in web/src/domain/calibration.ts."""
    if not isinstance(corners, list) or len(corners) != 4 or not all(_pixel(item) for item in corners):
        raise ValueError("Calibration needs four corners with finite pixel numbers")
    turns = set()
    for index in range(4):
        p, q, r = (corners[(index + step) % 4] for step in range(3))
        first = (q[0] - p[0], q[1] - p[1])
        second = (r[0] - q[0], r[1] - q[1])
        lengths = math.hypot(*first) * math.hypot(*second)
        cross = first[0] * second[1] - first[1] * second[0]
        if lengths == 0 or abs(cross) <= 1e-3 * lengths:
            raise ValueError("Calibration corners must be four different points with no three in a line")
        turns.add(cross > 0)
    if len(turns) != 1:
        raise ValueError("Calibration corners must go near left, near right, far right, far left")


def _map(item: dict) -> None:
    """The same rule as mapProblem in web/src/domain/calibration.ts."""
    corners, points = item.get("corners"), item.get("points")
    if (corners is None) == (points is None):
        raise ValueError("Calibration needs corners or reference points, not both")
    if corners is not None:
        _corners(corners)
        return
    if not isinstance(points, list) or len(points) != 4 or not all(
        isinstance(point, dict) and _pixel(point.get("pixel")) and _court(point.get("court")) for point in points
    ):
        raise ValueError("Calibration needs four reference points with a pixel and a court position")
    court = [(point["court"]["x"], point["court"]["y"]) for point in points]
    near, far = court[0][1], court[2][1]
    if near not in CROSS_LINES or far not in CROSS_LINES or near >= far or court != [(0, near), (9, near), (9, far), (0, far)]:
        raise ValueError("Calibration reference points must be where two sidelines cross two court lines")
    _corners([point["pixel"] for point in points])


def validate_calibrations(set_obj: dict) -> None:
    calibrations = set_obj.get("calibrations")
    if calibrations is None:
        return
    if not isinstance(calibrations, list):
        raise ValueError("Set calibrations must be a list")
    duration = set_obj["duration"]
    seen = set()
    for item in calibrations:
        if not isinstance(item, dict):
            raise ValueError("Each calibration must be an object")
        cal_id = item.get("id")
        if not isinstance(cal_id, str) or not cal_id:
            raise ValueError("Calibration id must be a string")
        if cal_id in seen:
            raise ValueError("Duplicate calibration id")
        seen.add(cal_id)
        earlier = item.get("earlierFilm")
        if earlier is not None and not isinstance(earlier, bool):
            raise ValueError("Calibration earlierFilm must be true or false")
        start = item.get("start")
        # A map made for earlier film is not in use, so a shorter new film must not block the save.
        if not _number(start) or start < 0 or (not earlier and duration > 0 and start > duration):
            raise ValueError("Calibration start time must be inside the film")
        _map(item)
        for key in ("width", "height"):
            if not _number(item.get(key)) or item[key] <= 0:
                raise ValueError(f"Calibration {key} must be a positive number")
        if type(item.get("version")) is not int or item["version"] < 1:
            raise ValueError("Calibration version must be a positive integer")
        checks = item.get("checks")
        if checks is not None:
            if not isinstance(checks, list) or not all(
                isinstance(check, dict) and _pixel(check.get("pixel")) and _court(check.get("court"))
                for check in checks
            ):
                raise ValueError("Calibration check points need a pixel and a court position")
        error = item.get("error")
        if error is not None:
            if not isinstance(error, dict) or not all(
                _number(error.get(key)) and error[key] >= 0 for key in ("pixels", "metres")
            ):
                raise ValueError("Calibration error must give pixels and metres")


def _one_of(value: object, allowed: set) -> bool:
    return isinstance(value, str) and value in allowed


def _kept_for(value: object) -> bool:
    return value is None or (
        isinstance(value, dict) and isinstance(value.get("id"), str) and _number(value.get("version"))
    )


def validate_point_sources(contact: dict) -> None:
    for key in ("originSource", "endSource", "ballSource"):
        source = contact.get(key)
        if source is None:
            continue
        if not isinstance(source, dict):
            raise ValueError(f"Contact {key} must be an object or null")
        if any(name not in source for name in ("pixel", "calibrationId", "calibrationVersion")):
            raise ValueError(f"Contact {key} is missing its pixel or calibration reference")
        pixel = source["pixel"]
        if (
            (pixel is not None and not _pixel(pixel))
            or not _number(source.get("time"))
            or not _one_of(source.get("pointType"), POINT_TYPES)
            or not _one_of(source.get("from"), COORDINATE_SOURCES)
            or not _one_of(source.get("review"), REVIEW_STATES)
            or not _kept_for(source.get("keptFor"))
        ):
            raise ValueError(f"Contact {key} is not a usable point source")
        cal_id = source.get("calibrationId")
        version = source.get("calibrationVersion")
        if (cal_id is not None and not isinstance(cal_id, str)) or (version is not None and type(version) is not int):
            raise ValueError(f"Contact {key} has a bad calibration reference")
