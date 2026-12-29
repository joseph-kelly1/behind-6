"""Reject project bodies that would wipe or corrupt the saved match."""

from __future__ import annotations

import sys

from scoring.rules import rules_problem
from server.calibration import validate_calibrations, validate_point_sources
from server.ids import is_safe_id

SIDES = {"home", "away"}
WINNERS = {"home", "away", "replay", None}
SKILLS = {"attack", "dig", "serve", "reception", "set", "block"}
CHANGE_KINDS = {
    "switch",
    "adjustment",
    "sanction",
    "checkpoint",
    "substitution",
    "libero",
    "return",
}
BLOCK_CREDIT = {"solo", "assist", "touch", "deflection", "error"}
STRING_CONTACT_FIELDS = ("type", "target", "tempo", "linkedId")
BOOL_CONTACT_FIELDS = ("assist", "opportunity", "controlled", "disputed")


def _number(value: object) -> bool:
    """A JSON number. Python counts true and false as integers, and the web app does not."""
    return type(value) in (int, float)


def _one_of(value: object, allowed: set) -> bool:
    return isinstance(value, str) and value in allowed


def _loadable(body: dict) -> None:
    """Reject values anywhere in the body that the server cannot send back or the browser cannot read."""
    pending: list[object] = [body]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending.extend(value.keys())
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str):
            try:
                value.encode()
            except UnicodeEncodeError as exc:
                raise ValueError("Project text must be valid Unicode") from exc
        elif _number(value) and not -sys.float_info.max <= value <= sys.float_info.max:
            raise ValueError("Project numbers must be finite")


def validate_project(body: object) -> dict:
    if not isinstance(body, dict):
        raise ValueError("Project body must be an object")
    if not _number(body.get("version")) or body["version"] != 1:
        raise ValueError("Project version must be 1")
    if type(body.get("revision")) is not int:
        raise ValueError("Project revision must be an integer")
    if not isinstance(body.get("name"), str) or not body["name"]:
        raise ValueError("Project name must be a nonempty string")
    _team(body.get("home"), "home")
    _team(body.get("away"), "away")
    if "rubricVersion" in body and body.get("rubricVersion") is not None:
        if not isinstance(body.get("rubricVersion"), str):
            raise ValueError("Project rubricVersion must be a string")
    if "rules" in body and body.get("rules") is not None:
        if not isinstance(body.get("rules"), dict):
            raise ValueError("Project rules must be an object")
        problem = rules_problem(body["rules"])
        if problem:
            raise ValueError(problem)
    sets = body.get("sets")
    if not isinstance(sets, list):
        raise ValueError("Project sets must be a list")
    seen_sets = set()
    roster_ids = {side: {player["id"] for player in body[side]["players"]} for side in SIDES}
    for item in sets:
        _set(item, seen_sets, roster_ids)
    filters = body.get("filters")
    if not isinstance(filters, list):
        raise ValueError("Project filters must be a list")
    for item in filters:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ValueError("Each filter needs a name")
        if not isinstance(item.get("criteria"), dict):
            raise ValueError("Each filter needs a criteria object")
    _loadable(body)
    return body


def _team(team: object, label: str) -> None:
    if not isinstance(team, dict):
        raise ValueError(f"{label} team must be an object")
    if not isinstance(team.get("name"), str):
        raise ValueError(f"{label} team needs a name")
    players = team.get("players")
    if not isinstance(players, list) or not players:
        raise ValueError(f"{label} team needs players")
    seen = set()
    for player in players:
        if not isinstance(player, dict):
            raise ValueError(f"{label} player must be an object")
        pid = player.get("id")
        if not isinstance(pid, str) or not pid:
            raise ValueError(f"{label} player id must be a string")
        if pid in seen:
            raise ValueError(f"Duplicate {label} player id")
        seen.add(pid)
        if not isinstance(player.get("name"), str):
            raise ValueError(f"{label} player name must be a string")
        if not isinstance(player.get("number"), str):
            raise ValueError(f"{label} player number must be a string")


def _set(item: object, seen_sets: set[str], roster_ids: dict[str, set[str]]) -> None:
    if not isinstance(item, dict):
        raise ValueError("Each set must be an object")
    set_id = item.get("id")
    if not isinstance(set_id, str) or not set_id:
        raise ValueError("Set id must be a string")
    if set_id in seen_sets:
        raise ValueError("Duplicate set id")
    seen_sets.add(set_id)
    if not isinstance(item.get("name"), str):
        raise ValueError("Set name must be a string")
    video_id = item.get("videoId")
    if "videoId" not in item or video_id is not None and (not isinstance(video_id, str) or not is_safe_id(video_id)):
        raise ValueError("Set videoId must be a safe string or null")
    for key in ("duration", "fps"):
        if not _number(item.get(key)):
            raise ValueError(f"Set {key} must be a number")
    if not _one_of(item.get("near"), SIDES) or not _one_of(item.get("firstServer"), SIDES):
        raise ValueError("Set near and firstServer must be home or away")
    for key in ("homeLineup", "awayLineup"):
        lineup = item.get(key)
        if not isinstance(lineup, list) or not all(isinstance(pid, str) for pid in lineup):
            raise ValueError(f"Set {key} must be a list of player ids")
    for key in ("homeRotation", "awayRotation"):
        if type(item.get(key)) is not int:
            raise ValueError(f"Set {key} must be an integer")
    if not isinstance(item.get("complete"), bool):
        raise ValueError("Set complete must be a boolean")
    for key in ("homeSetters", "awaySetters"):
        if key not in item or item.get(key) is None:
            continue
        setters = item.get(key)
        if not isinstance(setters, list) or not all(type(slot) is int for slot in setters):
            raise ValueError(f"Set {key} must be a list of integers")
        if any(slot < 1 or slot > 6 for slot in setters):
            raise ValueError(f"Set {key} must use slot numbers 1 through 6")
    rallies = item.get("rallies")
    if not isinstance(rallies, list):
        raise ValueError("Set rallies must be a list")
    seen_rallies = set()
    for rally in rallies:
        _rally(rally, seen_rallies)
    validate_calibrations(item)
    if "changes" in item and item.get("changes") is not None:
        changes = item.get("changes")
        if not isinstance(changes, list):
            raise ValueError("Set changes must be a list")
        seen_changes = set()
        for change in changes:
            _change(change, seen_changes)
            if isinstance(change, dict) and type(change.get("lineupVersion")) is int and change.get("lineupVersion") == 1 and change.get("kind") in {"substitution", "libero", "return"}:
                if change.get("rallyId") not in seen_rallies:
                    raise ValueError("Lineup change must name a rally in this set")
                if change.get("team") not in SIDES:
                    raise ValueError("Lineup change needs a team")
                if change.get("slot") not in range(1, 7):
                    raise ValueError("Lineup change slot must be from 1 through 6")
                if change.get("playerId") is None:
                    raise ValueError("Lineup change needs a player id")
                if change["playerId"] not in roster_ids[change["team"]]:
                    raise ValueError("Lineup change player must be on the named team roster")


def _rally(rally: object, seen: set[str]) -> None:
    if not isinstance(rally, dict):
        raise ValueError("Each rally must be an object")
    rally_id = rally.get("id")
    if not isinstance(rally_id, str) or not rally_id:
        raise ValueError("Rally id must be a string")
    if rally_id in seen:
        raise ValueError("Duplicate rally id")
    seen.add(rally_id)
    for key in ("start", "end"):
        if not _number(rally.get(key)):
            raise ValueError(f"Rally {key} must be a number")
    if "winner" not in rally or rally["winner"] is not None and not _one_of(rally["winner"], WINNERS):
        raise ValueError("Rally winner must be home, away, replay or null")
    if not isinstance(rally.get("confirmed"), bool):
        raise ValueError("Rally confirmed must be a boolean")
    if "cause" in rally and rally.get("cause") is not None:
        if not isinstance(rally.get("cause"), str):
            raise ValueError("Rally cause must be a string")
    contacts = rally.get("contacts")
    if not isinstance(contacts, list):
        raise ValueError("Rally contacts must be a list")
    seen_contacts = set()
    for contact in contacts:
        _contact(contact, seen_contacts)


def _contact(contact: object, seen: set[str]) -> None:
    if not isinstance(contact, dict):
        raise ValueError("Each contact must be an object")
    contact_id = contact.get("id")
    if not isinstance(contact_id, str) or not contact_id:
        raise ValueError("Contact id must be a string")
    if contact_id in seen:
        raise ValueError("Duplicate contact id")
    seen.add(contact_id)
    if not _number(contact.get("time")):
        raise ValueError("Contact time must be a number")
    if not _one_of(contact.get("team"), SIDES):
        raise ValueError("Contact team must be home or away")
    for key in ("playerId", "origin", "end", "nextId"):
        if key not in contact:
            raise ValueError(f"Contact {key} is missing")
    player_id = contact.get("playerId")
    if player_id is not None and not isinstance(player_id, str):
        raise ValueError("Contact playerId must be a string or null")
    if not _one_of(contact.get("skill"), SKILLS):
        raise ValueError("Contact skill is not recognised")
    for key in ("outcome", "grade", "phase"):
        if not isinstance(contact.get(key), str):
            raise ValueError(f"Contact {key} must be a string")
    for key in ("origin", "end"):
        point = contact.get(key)
        if point is None:
            continue
        if not isinstance(point, dict) or not _number(point.get("x")) or not _number(point.get("y")):
            raise ValueError(f"Contact {key} must be a point or null")
        if "estimated" in point and not isinstance(point["estimated"], bool):
            raise ValueError(f"Contact {key} estimated must be a boolean")
    next_id = contact.get("nextId")
    if next_id is not None and not isinstance(next_id, str):
        raise ValueError("Contact nextId must be a string or null")
    for key in STRING_CONTACT_FIELDS:
        if key not in contact or contact.get(key) is None:
            continue
        if not isinstance(contact.get(key), str):
            raise ValueError(f"Contact {key} must be a string")
    for key in BOOL_CONTACT_FIELDS:
        if key not in contact or contact.get(key) is None:
            continue
        if not isinstance(contact.get(key), bool):
            raise ValueError(f"Contact {key} must be a boolean")
    if "participants" in contact and contact.get("participants") is not None:
        participants = contact.get("participants")
        if not isinstance(participants, list) or not all(isinstance(pid, str) for pid in participants):
            raise ValueError("Contact participants must be a list of player ids")
    if "blockCredit" in contact and contact.get("blockCredit") is not None:
        if not _one_of(contact.get("blockCredit"), BLOCK_CREDIT):
            raise ValueError("Contact blockCredit is not recognised")
    validate_point_sources(contact)


def _change(change: object, seen: set[str]) -> None:
    if not isinstance(change, dict):
        raise ValueError("Each change must be an object")
    change_id = change.get("id")
    if not isinstance(change_id, str) or not change_id:
        raise ValueError("Change id must be a string")
    if change_id in seen:
        raise ValueError("Duplicate change id")
    seen.add(change_id)
    rally_id = change.get("rallyId")
    if not isinstance(rally_id, str) or not rally_id:
        raise ValueError("Change rallyId must be a string")
    if not _one_of(change.get("kind"), CHANGE_KINDS):
        raise ValueError("Change kind is not recognised")
    team = change.get("team")
    if team is not None and not _one_of(team, SIDES):
        raise ValueError("Change team must be home or away")
    if "slot" in change and change.get("slot") is not None:
        if type(change.get("slot")) is not int:
            raise ValueError("Change slot must be an integer")
    player_id = change.get("playerId")
    if player_id is not None and not isinstance(player_id, str):
        raise ValueError("Change playerId must be a string or null")
    if "delta" in change and change.get("delta") is not None:
        if not _number(change.get("delta")):
            raise ValueError("Change delta must be a number")
    for key in ("homeScore", "awayScore"):
        if key in change and change.get(key) is not None:
            if not _number(change.get(key)):
                raise ValueError(f"Change {key} must be a number")
    if "reason" in change and change.get("reason") is not None:
        if not isinstance(change.get("reason"), str):
            raise ValueError("Change reason must be a string")
    if "lineupVersion" in change and change.get("lineupVersion") is not None:
        if type(change.get("lineupVersion")) is not int or change.get("lineupVersion") != 1:
            raise ValueError("Change lineupVersion must be 1")
