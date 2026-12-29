"""Competition rule warnings from project.rules.

Every rule is optional and a missing rule is not checked. Warnings are advice
for the reviewer. They never change a score, a rotation or a stat. The score
walk decides who is on court, and this module only reads its result.
"""

from __future__ import annotations

from scoring.rotations import walk_set

NUMBER_RULES = {
    "pointsToWinSet": 1,
    "pointsToWinDecidingSet": 1,
    "winBy": 1,
    "pointCap": 1,
    "setsInMatch": 1,
    "substitutionsPerSet": 0,
}
FLAG_RULES = ("reentryOnlyForReplacedPlayer", "liberoMayServe", "liberoBackRowOnly")
SIDES = ("home", "away")


def rules_problem(rules: dict) -> str | None:
    """Name the first known rule with an unusable value. Unknown keys are allowed."""
    for key, lowest in NUMBER_RULES.items():
        value = rules.get(key)
        if value is not None and (type(value) is not int or value < lowest):
            return f"Project rules {key} must be a whole number of at least {lowest}"
    for key in FLAG_RULES:
        if rules.get(key) is not None and type(rules[key]) is not bool:
            return f"Project rules {key} must be true or false"
    return None


def rule_warnings(project: dict, set_id: str | None = None) -> list[dict]:
    stored = project.get("rules")
    if not isinstance(stored, dict):
        return []
    rules = {key: stored[key] for key in NUMBER_RULES if type(stored.get(key)) is int and stored[key] >= NUMBER_RULES[key]}
    rules.update({key: stored[key] for key in FLAG_RULES if type(stored.get(key)) is bool})
    if not rules:
        return []
    warnings: list[dict] = []
    for number, set_obj in enumerate(project.get("sets") or [], 1):
        if set_id is None or set_obj.get("id") == set_id:
            _check_set(project, set_obj, number, rules, warnings)
    return warnings


def _format_player(person: dict) -> str:
    """A blank number (a plain shirt) shows the name alone. Mirrors formatPlayer in web/src/domain/project.ts."""
    raw = person.get("number")
    number = "" if raw is None else str(raw).strip()
    return f"#{number} {person.get('name')}" if number else f"{person.get('name')}"


def _player(project: dict, team: str, player_id: str) -> str:
    for person in project[team].get("players") or []:
        if person.get("id") == player_id:
            return _format_player(person)
    return player_id


def _check_set(project: dict, set_obj: dict, number: int, rules: dict, warnings: list[dict]) -> None:
    walked = walk_set(set_obj, project)
    name = set_obj.get("name")
    rallies = set_obj.get("rallies") or []
    rally_numbers = {rally.get("id"): index for index, rally in enumerate(rallies, 1)}

    def warn(code: str, rally_id: str | None, team: str | None, text: str) -> None:
        where = f"{name}, rally {rally_numbers[rally_id]}" if rally_id in rally_numbers else name
        warnings.append({"code": code, "setId": set_obj.get("id"), "rallyId": rally_id, "team": team,
                         "message": f"{where}: {text}"})

    limit = rules.get("substitutionsPerSet")
    used = {side: 0 for side in SIDES}
    partners: dict[tuple[str, str], str] = {}
    for event in walked["lineupEvents"]:
        if event["kind"] != "substitution":
            continue
        team, entering, leaving = event["team"], event["playerIn"], event["playerOut"]
        used[team] += 1
        if limit is not None and used[team] > limit:
            warn("excessSubstitution", event["rallyId"], team,
                 f"{project[team]['name']} made substitution {used[team]}. The limit is {limit} per set.")
        partner = partners.get((team, entering))
        if rules.get("reentryOnlyForReplacedPlayer") and partner is not None and partner != leaving:
            warn("illegalReentry", event["rallyId"], team,
                 f"{_player(project, team, entering)} came back in for {_player(project, team, leaving)}. "
                 f"These rules only allow a return for {_player(project, team, partner)}.")
        partners[(team, entering)] = leaving
        partners[(team, leaving)] = entering

    _check_libero(project, walked, rallies, rules, warn)
    _check_score(set_obj, number, walked, rallies, rules, warn)


def _check_libero(project, walked, rallies, rules, warn) -> None:
    liberos: dict[str, dict] = {}
    for rally, row in zip(rallies, walked["rows"]):
        for event in walked["lineupEvents"]:
            if event["rallyId"] != rally.get("id"):
                continue
            if event["kind"] == "libero":
                liberos[event["team"]] = {"playerId": event["playerIn"], "slot": event["slot"], "warned": set()}
            elif event["kind"] == "liberoReturn":
                liberos.pop(event["team"], None)
        if not rally.get("confirmed"):
            continue
        for team in SIDES:
            libero = liberos.get(team)
            if libero is None:
                continue
            rotation = row[f"{team}Rotation"]
            front = {(rotation + step - 1) % 6 + 1 for step in (1, 2, 3)}
            player = _player(project, team, libero["playerId"])
            if rules.get("liberoBackRowOnly") and libero["slot"] in front and "front" not in libero["warned"]:
                libero["warned"].add("front")
                warn("liberoFrontRow", rally.get("id"), team, f"the libero {player} is in the front row.")
            if (rules.get("liberoMayServe") is False and row["server"] == team
                    and row["serverPlayerId"] == libero["playerId"] and "serve" not in libero["warned"]):
                libero["warned"].add("serve")
                warn("liberoServe", rally.get("id"), team, f"the libero {player} is due to serve.")


def _check_score(set_obj, number, walked, rallies, rules, warn) -> None:
    deciding = number == rules.get("setsInMatch")
    target = rules.get("pointsToWinDecidingSet" if deciding else "pointsToWinSet")
    margin = rules.get("winBy")
    cap = rules.get("pointCap")

    def over(home: int, away: int) -> bool:
        top, lead = max(home, away), abs(home - away)
        if cap is not None and top >= cap and lead > 0:
            return True
        return target is not None and margin is not None and top >= target and lead >= margin

    for rally, row in zip(rallies, walked["rows"]):
        if rally.get("confirmed") and rally.get("winner") in SIDES and over(row["homeScore"], row["awayScore"]):
            warn("playAfterSetWon", rally.get("id"), None,
                 f"play continued after the set was won at {row['homeScore']} to {row['awayScore']}.")
            break
    home, away = walked["homeScore"], walked["awayScore"]
    reached = over(home, away) or (target is not None and margin is None and max(home, away) >= target)
    if set_obj.get("complete") and target is not None and not reached:
        warn("setEndedEarly", None, None,
             f"the set is marked complete at {home} to {away}. That is not a winning score.")
