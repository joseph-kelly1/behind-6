"""Cut padding shared by the rally benchmark and the suggestions route."""

from __future__ import annotations

import math

MAX_PADDING_SECONDS = 60.0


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
                gap = right["start"] - left["end"]
                if gap > 0:
                    margin = gap / 3
                    right_limits[left_index] = min(right_limits[left_index], left["end"] + margin)
                    left_limits[right_index] = max(left_limits[right_index], right["start"] - margin)
                else:
                    right_limits[left_index] = min(right_limits[left_index], left["end"])
                    left_limits[right_index] = max(left_limits[right_index], right["start"])
    result = []
    for index, proposal in enumerate(proposals):
        start = min(duration, max(0.0, proposal["start"] - seconds, left_limits[index]))
        end = min(duration, max(0.0, min(proposal["end"] + seconds, right_limits[index])))
        result.append({
            "id": proposal["id"],
            "start": start,
            "end": max(start, end),
        })
    return result
