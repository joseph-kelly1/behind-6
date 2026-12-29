"""Validate saved camera calibrations and the source record of a placed point."""

from __future__ import annotations

import math

POINT_TYPES = {"floor", "takeoff", "ball"}
COORDINATE_SOURCES = {"videoClick", "courtClick"}
REVIEW_STATES = {"placed", "needsReview", "kept"}


def _number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _pixel(value: object) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(_number(item) for item in value)


def _court(value: object) -> bool:
    return isinstance(value, dict) and _number(value.get("x")) and _number(value.get("y"))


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
        _corners(item.get("corners"))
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


def validate_point_sources(contact: dict) -> None:
    for key in ("originSource", "endSource", "ballSource"):
        source = contact.get(key)
        if source is None:
            continue
        if not isinstance(source, dict):
            raise ValueError(f"Contact {key} must be an object or null")
        pixel = source.get("pixel")
        if (
            (pixel is not None and not _pixel(pixel))
            or not _number(source.get("time"))
            or source.get("pointType") not in POINT_TYPES
            or source.get("from") not in COORDINATE_SOURCES
            or source.get("review") not in REVIEW_STATES
        ):
            raise ValueError(f"Contact {key} is not a usable point source")
        cal_id = source.get("calibrationId")
        version = source.get("calibrationVersion")
        if (cal_id is not None and not isinstance(cal_id, str)) or (version is not None and type(version) is not int):
            raise ValueError(f"Contact {key} has a bad calibration reference")
