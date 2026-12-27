"""Reject project bodies that would wipe or corrupt the saved match."""

from __future__ import annotations

from server.ids import is_safe_id

SIDES = {"home", "away"}
WINNERS = {"home", "away", "replay", None}
SKILLS = {"attack", "dig", "serve", "reception", "set", "block"}


def validate_project(body: object) -> dict:
    if not isinstance(body, dict):
        raise ValueError("Project body must be an object")
    if body.get("version") != 1:
        raise ValueError("Project version must be 1")
    if not isinstance(body.get("revision"), int):
        raise ValueError("Project revision must be an integer")
    if not isinstance(body.get("name"), str) or not body["name"]:
        raise ValueError("Project name must be a nonempty string")
    _team(body.get("home"), "home")
    _team(body.get("away"), "away")
    sets = body.get("sets")
    if not isinstance(sets, list):
        raise ValueError("Project sets must be a list")
    seen_sets = set()
    for item in sets:
        _set(item, seen_sets)
    filters = body.get("filters")
    if not isinstance(filters, list):
        raise ValueError("Project filters must be a list")
    for item in filters:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ValueError("Each filter needs a name")
        if not isinstance(item.get("criteria"), dict):
            raise ValueError("Each filter needs a criteria object")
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


def _set(item: object, seen_sets: set[str]) -> None:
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
    if video_id is not None and (not isinstance(video_id, str) or not is_safe_id(video_id)):
        raise ValueError("Set videoId must be a safe string or null")
    for key in ("duration", "fps"):
        if not isinstance(item.get(key), (int, float)):
            raise ValueError(f"Set {key} must be a number")
    if item.get("near") not in SIDES or item.get("firstServer") not in SIDES:
        raise ValueError("Set near and firstServer must be home or away")
    for key in ("homeLineup", "awayLineup"):
        lineup = item.get(key)
        if not isinstance(lineup, list) or not all(isinstance(pid, str) for pid in lineup):
            raise ValueError(f"Set {key} must be a list of player ids")
    for key in ("homeRotation", "awayRotation"):
        if not isinstance(item.get(key), int):
            raise ValueError(f"Set {key} must be an integer")
    if not isinstance(item.get("complete"), bool):
        raise ValueError("Set complete must be a boolean")
    rallies = item.get("rallies")
    if not isinstance(rallies, list):
        raise ValueError("Set rallies must be a list")
    seen_rallies = set()
    for rally in rallies:
        _rally(rally, seen_rallies)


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
        if not isinstance(rally.get(key), (int, float)):
            raise ValueError(f"Rally {key} must be a number")
    if rally.get("winner") not in WINNERS:
        raise ValueError("Rally winner must be home, away, replay or null")
    if not isinstance(rally.get("confirmed"), bool):
        raise ValueError("Rally confirmed must be a boolean")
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
    if not isinstance(contact.get("time"), (int, float)):
        raise ValueError("Contact time must be a number")
    if contact.get("team") not in SIDES:
        raise ValueError("Contact team must be home or away")
    player_id = contact.get("playerId")
    if player_id is not None and not isinstance(player_id, str):
        raise ValueError("Contact playerId must be a string or null")
    if contact.get("skill") not in SKILLS:
        raise ValueError("Contact skill is not recognised")
    for key in ("outcome", "grade", "phase"):
        if not isinstance(contact.get(key), str):
            raise ValueError(f"Contact {key} must be a string")
    for key in ("origin", "end"):
        point = contact.get(key)
        if point is None:
            continue
        if not isinstance(point, dict) or not isinstance(point.get("x"), (int, float)) or not isinstance(point.get("y"), (int, float)):
            raise ValueError(f"Contact {key} must be a point or null")
    next_id = contact.get("nextId")
    if next_id is not None and not isinstance(next_id, str):
        raise ValueError("Contact nextId must be a string or null")
