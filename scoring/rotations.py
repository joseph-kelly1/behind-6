"""Score and rotation walk for one set.

Rows record the score, server, rotations, starting slots, camera side and
serving player before each rally. Only confirmed home or away winners change
the score. A receiving win is a side out and rotates that team once. A replay
leaves score and serve order unchanged. Switch, adjustment, sanction and
checkpoint changes apply before the named rally. Versioned lineup records
also apply before that rally while preserving serving slots. The walk lists the
lineup changes it applied in lineupEvents.
"""

from __future__ import annotations

SIDES = ("home", "away")
APPLIED_KINDS = {"switch", "adjustment", "sanction", "checkpoint"}
LINEUP_KINDS = {"substitution", "libero", "return"}


def next_rotation(rotation: int) -> int:
    value = int(rotation)
    if value < 1 or value > 6:
        value = 1
    return 1 if value == 6 else value + 1


def server_player(lineup: list[str], rotation: int) -> str | None:
    if not lineup:
        return None
    index = (int(rotation) - 1) % len(lineup)
    return lineup[index]


def other_side(side: str) -> str:
    return "away" if side == "home" else "home"


def reference_rotation(row: dict, rotation_team: str = "home") -> int:
    if rotation_team == "away":
        return int(row.get("awayRotation") or 1)
    return int(row.get("homeRotation") or 1)


def walk_set(set_obj: dict, project: dict | None = None) -> dict:
    del project
    home_score = 0
    away_score = 0
    home_rotation = int(set_obj.get("homeRotation") or 1)
    away_rotation = int(set_obj.get("awayRotation") or 1)
    server = set_obj.get("firstServer") or "home"
    near = set_obj.get("near") or "home"
    home_lineup = list(set_obj.get("homeLineup") or [])
    away_lineup = list(set_obj.get("awayLineup") or [])
    conflicts: list[str] = []
    if len(home_lineup) != 6:
        conflicts.append("Home lineup must keep six starting slots.")
    if len(away_lineup) != 6:
        conflicts.append("Away lineup must keep six starting slots.")
    for key in ("homeSetters", "awaySetters"):
        values = set_obj.get(key)
        if values is None:
            continue
        if not isinstance(values, list) or any(
            not isinstance(slot, int) or slot < 1 or slot > 6 for slot in values
        ):
            conflicts.append(f"{key} must use slot numbers 1 through 6.")
        elif len(values) > 2:
            conflicts.append(f"{key} can name one or two setter slots.")

    rally_ids = []
    for rally in set_obj.get("rallies") or []:
        rally_id = rally.get("id")
        if isinstance(rally_id, str):
            rally_ids.append(rally_id)
    known_rallies = set(rally_ids)
    changes_by_rally: dict[str, list[dict]] = {rally_id: [] for rally_id in rally_ids}
    libero_replacements: dict[tuple[str, int], str] = {}
    active_libero: dict[str, str] = {}
    substitution_replacements: dict[tuple[str, int], list[str]] = {}
    seen_change_ids: set[str] = set()
    lineup_events: list[dict] = []
    for change in set_obj.get("changes") or []:
        if not isinstance(change, dict):
            conflicts.append("Each change must be an object.")
            continue
        change_id = change.get("id")
        if isinstance(change_id, str) and change_id:
            if change_id in seen_change_ids:
                conflicts.append(f"Duplicate change id {change_id}.")
            seen_change_ids.add(change_id)
        kind = change.get("kind")
        if kind in LINEUP_KINDS:
            if type(change.get("lineupVersion")) is int and change.get("lineupVersion") == 1:
                rally_id = change.get("rallyId")
                if rally_id not in known_rallies:
                    conflicts.append(f"Change {change_id or ''} names unknown rally {rally_id}.")
                else:
                    changes_by_rally[rally_id].append(change)
            continue
        rally_id = change.get("rallyId")
        if rally_id not in known_rallies:
            conflicts.append(f"Change {change_id or ''} names unknown rally {rally_id}.")
            continue
        if kind not in APPLIED_KINDS:
            conflicts.append(f"Change {change_id or ''} has unknown kind {kind}.")
            continue
        changes_by_rally[rally_id].append(change)

    rows = []
    for rally in set_obj.get("rallies") or []:
        for change in changes_by_rally.get(rally.get("id"), []):
            (
                home_score,
                away_score,
                home_rotation,
                away_rotation,
                server,
                near,
                conflict,
            ) = _apply_change(
                change,
                home_score,
                away_score,
                home_rotation,
                away_rotation,
                server,
                near,
            )
            if conflict:
                conflicts.append(conflict)
            if change.get("kind") in LINEUP_KINDS:
                before = {"home": list(home_lineup), "away": list(away_lineup)}
                was_libero = dict(active_libero)
                conflict = _apply_lineup_change(
                    change, home_lineup, away_lineup, libero_replacements, active_libero, substitution_replacements
                )
                if conflict:
                    conflicts.append(conflict)
                else:
                    team, slot = change["team"], change["slot"]
                    kind = change["kind"]
                    if kind == "return":
                        kind = "liberoReturn" if team in was_libero and team not in active_libero else "substitution"
                    lineup_events.append(
                        {
                            "changeId": change.get("id"),
                            "rallyId": change["rallyId"],
                            "team": team,
                            "slot": slot,
                            "kind": kind,
                            "playerIn": change["playerId"] if change["kind"] != "return" else (home_lineup if team == "home" else away_lineup)[slot - 1],
                            "playerOut": before[team][slot - 1],
                        }
                    )
        serving_lineup = home_lineup if server == "home" else away_lineup
        serving_rotation = home_rotation if server == "home" else away_rotation
        rows.append(
            {
                "rallyId": rally["id"],
                "homeScore": home_score,
                "awayScore": away_score,
                "server": server,
                "homeRotation": home_rotation,
                "awayRotation": away_rotation,
                "homeLineup": list(home_lineup),
                "awayLineup": list(away_lineup),
                "near": near,
                "serverPlayerId": server_player(serving_lineup, serving_rotation),
            }
        )
        if not rally.get("confirmed"):
            continue
        winner = rally.get("winner")
        if winner not in SIDES:
            continue
        if winner == "home":
            home_score += 1
        else:
            away_score += 1
        if winner != server:
            if winner == "home":
                home_rotation = next_rotation(home_rotation)
            else:
                away_rotation = next_rotation(away_rotation)
            server = winner

    return {
        "rows": rows,
        "homeScore": home_score,
        "awayScore": away_score,
        "homeRotation": home_rotation,
        "awayRotation": away_rotation,
        "server": server,
        "conflicts": conflicts,
        "near": near,
        "homeLineup": list(home_lineup),
        "awayLineup": list(away_lineup),
        "lineupEvents": lineup_events,
    }


def _apply_change(
    change: dict,
    home_score: int,
    away_score: int,
    home_rotation: int,
    away_rotation: int,
    server: str,
    near: str,
) -> tuple[int, int, int, int, str, str, str | None]:
    conflict = None
    kind = change.get("kind")
    rally_id = change.get("rallyId")
    if kind == "switch":
        near = other_side(near if near in SIDES else "home")
    elif kind == "adjustment":
        if isinstance(change.get("homeScore"), (int, float)) and isinstance(
            change.get("awayScore"), (int, float)
        ):
            home_score = int(change["homeScore"])
            away_score = int(change["awayScore"])
        elif change.get("team") in SIDES and isinstance(change.get("delta"), (int, float)):
            if change["team"] == "home":
                home_score += int(change["delta"])
            else:
                away_score += int(change["delta"])
        else:
            conflict = f"Adjustment before rally {rally_id} needs a team delta or both scores."
    elif kind == "sanction":
        team = change.get("team")
        if team not in SIDES:
            conflict = f"Sanction before rally {rally_id} needs a team."
        else:
            delta = int(change["delta"]) if isinstance(change.get("delta"), (int, float)) else 1
            other = other_side(team)
            if other == "home":
                home_score += delta
            else:
                away_score += delta
            if server == team:
                if other == "home":
                    home_rotation = next_rotation(home_rotation)
                else:
                    away_rotation = next_rotation(away_rotation)
                server = other
    elif kind == "checkpoint":
        expected_home = (
            int(change["homeScore"])
            if isinstance(change.get("homeScore"), (int, float))
            else home_score
        )
        expected_away = (
            int(change["awayScore"])
            if isinstance(change.get("awayScore"), (int, float))
            else away_score
        )
        if expected_home != home_score or expected_away != away_score:
            conflict = (
                f"Checkpoint before rally {rally_id} expected {expected_home} to "
                f"{expected_away} but the film shows {home_score} to {away_score}."
            )
        home_score = expected_home
        away_score = expected_away
    return home_score, away_score, home_rotation, away_rotation, server, near, conflict


def _apply_lineup_change(
    change: dict,
    home_lineup: list[str],
    away_lineup: list[str],
    libero_replacements: dict[tuple[str, int], str],
    active_libero: dict[str, str],
    substitution_replacements: dict[tuple[str, int], list[str]],
) -> str | None:
    change_id = change.get("id") or ""
    team = change.get("team")
    slot = change.get("slot")
    player_id = change.get("playerId")
    if team not in SIDES or type(slot) is not int or slot < 1 or slot > 6 or not isinstance(player_id, str) or not player_id:
        return f"Lineup change {change_id} needs a team, slot from 1 through 6 and player."
    lineup = home_lineup if team == "home" else away_lineup
    index = slot - 1
    key = (team, slot)
    displaced_players = [
        *[player for (displaced_team, _), stack in substitution_replacements.items() if displaced_team == team for player in stack],
        *[player for (displaced_team, _), player in libero_replacements.items() if displaced_team == team],
    ]
    kind = change.get("kind")
    if kind == "libero":
        if lineup[index] == player_id:
            return f"Lineup change {change_id} is a no-op."
        if team in active_libero:
            return f"Lineup change {change_id} would put two liberos on court for {team}."
        if key in libero_replacements:
            return f"Lineup change {change_id} replaces an active libero slot."
        if player_id in displaced_players:
            return f"Lineup change {change_id} would move a player due to return in another slot."
        if player_id in lineup:
            return f"Lineup change {change_id} would place {player_id} in two slots."
        libero_replacements[key] = lineup[index]
        active_libero[team] = player_id
        lineup[index] = player_id
        return None
    if kind == "return" and key in libero_replacements:
        if lineup[index] != player_id or active_libero.get(team) != player_id:
            return f"Lineup change {change_id} does not match the active libero in slot {slot}."
        lineup[index] = libero_replacements.pop(key)
        active_libero.pop(team, None)
        return None
    if kind == "return":
        stack = substitution_replacements.get(key)
        if not stack or lineup[index] != player_id:
            return f"Lineup change {change_id} has no matching substitution to return."
        displaced = stack[-1]
        if any(current == displaced for slot_index, current in enumerate(lineup) if slot_index != index):
            return f"Lineup change {change_id} cannot return {displaced} because that player is active in another slot."
        stack.pop()
        if not stack:
            del substitution_replacements[key]
        lineup[index] = displaced
        return None
    if key in libero_replacements:
        return f"Lineup change {change_id} cannot substitute in a slot with an active libero."
    if lineup[index] == player_id:
        return f"Lineup change {change_id} is a no-op."
    if player_id in lineup:
        return f"Lineup change {change_id} would place {player_id} in two slots."
    if player_id in displaced_players:
        return f"Lineup change {change_id} would move a player due to return in another slot."
    substitution_replacements.setdefault(key, []).append(lineup[index])
    lineup[index] = player_id
    return None
