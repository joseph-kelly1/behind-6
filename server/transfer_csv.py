"""CSV export of verified match stats, with spreadsheet formula protection."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from scoring.match_stats import match_stats
from scoring.rotations import walk_set

FORMULA_MARKS = ("=", "+", "@", "\t", "\r")


def csv_safe(value: Any) -> str:
    text = _stringify(value)
    if text == "":
        return text
    candidate = text.lstrip(" ")
    if not candidate:
        return text
    first = candidate[0]
    if first in FORMULA_MARKS or text[0] in ("\t", "\r"):
        return "'" + text
    if first == "-" and not _is_number(candidate):
        return "'" + text
    return text


def build_export_csv(
    project: dict,
    set_id: str | None = None,
    rotation_team: str = "home",
    rotation: int | None = None,
) -> str:
    stats = match_stats(
        project,
        set_id=set_id,
        rotation_team=rotation_team,
        rotation=rotation,
    )
    names = _player_names(project)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    _write_meta(writer, stats, set_id)
    _write_section(writer, "team", stats.get("teams") or [], names, stats.get("rotation"))
    _write_section(writer, "player", stats.get("players") or [], names, stats.get("rotation"))
    for bucket in stats.get("rotationRows") or []:
        number = bucket.get("rotation")
        _write_section(writer, "rotationTeam", bucket.get("teams") or [], names, number)
        _write_section(writer, "rotationPlayer", bucket.get("players") or [], names, number)
    _write_walk(writer, project, set_id)
    return buffer.getvalue()


def _write_meta(writer: csv.writer, stats: dict, set_id: str | None) -> None:
    writer.writerow(["recordType", "field", "value"])
    rows = [
        ("meta", "setId", "" if set_id is None else set_id),
        ("meta", "rotationTeam", stats.get("rotationTeam")),
        ("meta", "rotation", stats.get("rotation")),
        ("meta", "partial", stats.get("partial")),
        ("meta", "rubricVersion", stats.get("rubricVersion")),
    ]
    for row in rows:
        writer.writerow([csv_safe(item) for item in row])
    writer.writerow([])


def _write_section(
    writer: csv.writer,
    record_type: str,
    rows: list[dict],
    names: dict[tuple[str, str | None], dict],
    rotation: int | None,
) -> None:
    keys = _column_keys(rows)
    header = ["recordType", "rotation", "playerName", "playerNumber", *keys]
    writer.writerow([csv_safe(item) for item in header])
    for row in rows:
        identity = names.get((row.get("team"), row.get("playerId")), {})
        values = [
            record_type,
            rotation,
            identity.get("name", ""),
            identity.get("number", ""),
        ]
        for key in keys:
            values.append(row.get(key))
        writer.writerow([csv_safe(item) for item in values])
    writer.writerow([])


def _write_walk(writer: csv.writer, project: dict, set_id: str | None) -> None:
    header = [
        "recordType",
        "setId",
        "rallyId",
        "homeScore",
        "awayScore",
        "server",
        "homeRotation",
        "awayRotation",
        "near",
        "serverPlayerId",
        "homeLineup",
        "awayLineup",
    ]
    writer.writerow(header)
    for set_obj in project.get("sets") or []:
        if set_id is not None and set_obj.get("id") != set_id:
            continue
        walked = walk_set(set_obj, project)
        for row in walked.get("rows") or []:
            values = [
                "walk",
                set_obj.get("id"),
                row.get("rallyId"),
                row.get("homeScore"),
                row.get("awayScore"),
                row.get("server"),
                row.get("homeRotation"),
                row.get("awayRotation"),
                row.get("near"),
                row.get("serverPlayerId"),
                row.get("homeLineup"),
                row.get("awayLineup"),
            ]
            writer.writerow([csv_safe(item) for item in values])


def _column_keys(rows: list[dict]) -> list[str]:
    keys: list[str] = []
    seen = set()
    for row in rows:
        for key in row.keys():
            if key not in seen:
                seen.add(key)
                keys.append(key)
    return keys


def _player_names(project: dict) -> dict[tuple[str, str | None], dict]:
    names: dict[tuple[str, str | None], dict] = {}
    for side in ("home", "away"):
        team = project.get(side) or {}
        for player in team.get("players") or []:
            names[(side, player.get("id"))] = {
                "name": player.get("name") or "",
                "number": player.get("number") or "",
            }
    return names


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"), ensure_ascii=True)
    return str(value)


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True
