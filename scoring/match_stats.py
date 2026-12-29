"""Six skill match statistics from verified contacts.

Outcomes count only when a reviewer stored them. Replay rallies and unconfirmed
rallies stay out of the totals. A lone serve cannot earn an inferred ace, a set
earns an assist only when assist is true, and a defensive miss counts only when
a reviewer stored it. Totals can be filtered by one team's pre rally rotation.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from scoring.rotations import next_rotation, server_player, walk_set

DEFAULT_RUBRIC = "club-1"
CAUSES = (
    "kill",
    "ace",
    "block",
    "attackError",
    "serveError",
    "receptionError",
    "blockError",
    "otherError",
    "unknown",
)
ERROR_SKILLS = {
    "attackError": "attack",
    "serveError": "serve",
    "receptionError": "reception",
    "blockError": "block",
}
DIG_SUCCESS = {"dig", "play"}
DIG_MISS = {"error", "miss"}


def match_stats(
    project: dict,
    set_id: str | None = None,
    rotation_team: str = "home",
    rotation: int | None = None,
) -> dict:
    """Return verified player and team statistics for one set or the match."""
    if rotation_team not in ("home", "away"):
        rotation_team = "home"
    selected = _selected_rotation(rotation)
    sets = [
        item
        for item in project.get("sets") or []
        if set_id is None or item.get("id") == set_id
    ]
    partial = _is_partial(sets, set_id)
    buckets = {None: _fresh_bucket(project)}
    for number in range(1, 7):
        buckets[number] = _fresh_bucket(project)

    for set_obj in sets:
        _walked, rows = _pre_rally(set_obj, project)
        _accumulate_set(set_obj, rows, buckets, rotation_team)

    rubric = project.get("rubricVersion")
    if not isinstance(rubric, str) or not rubric:
        rubric = DEFAULT_RUBRIC

    active = buckets[selected] if selected is not None else buckets[None]
    result = _finish_bucket(project, active)
    result["partial"] = partial
    result["rubricVersion"] = rubric
    result["rotationTeam"] = rotation_team
    result["rotation"] = selected
    result["rotationRows"] = []
    for number in range(1, 7):
        finished = _finish_bucket(project, buckets[number])
        result["rotationRows"].append(
            {
                "rotation": number,
                "players": finished["players"],
                "teams": finished["teams"],
            }
        )
    return result


def rally_counts(project: dict, set_obj: dict):
    """Yield (rally, pre rally state, player rows, team rows) for each scored rally.

    Each rally goes into fresh rows through the counters match_stats uses, so a
    caller can sum any counter and still know which rallies contributed.
    """
    _walked, rows = _pre_rally(set_obj, project)
    by_id = {row.get("rallyId"): row for row in rows}
    for rally in set_obj.get("rallies") or []:
        winner = rally.get("winner")
        if not rally.get("confirmed") or winner not in ("home", "away"):
            continue
        state = by_id.get(rally.get("id")) or {}
        bucket = _fresh_bucket({})
        _score_rally(rally, state, winner, bucket["players"], bucket["teams"])
        yield rally, state, bucket["players"], bucket["teams"]


def _selected_rotation(rotation: int | None) -> int | None:
    if rotation is None:
        return None
    try:
        value = int(rotation)
    except (TypeError, ValueError):
        return None
    if 1 <= value <= 6:
        return value
    return None


def _is_partial(sets: list[dict], set_id: str | None) -> bool:
    if set_id is not None and not sets:
        return True
    for set_obj in sets:
        if not set_obj.get("complete"):
            return True
        for rally in set_obj.get("rallies") or []:
            if not rally.get("confirmed"):
                return True
            if rally.get("winner") not in ("home", "away", "replay"):
                return True
    return False


def _fresh_bucket(project: dict) -> dict:
    players = _player_index(project)
    teams = {side: _blank_team(side) for side in ("home", "away")}
    return {"players": players, "teams": teams}


def _call_walk(set_obj: dict, project: dict | None) -> dict:
    try:
        return walk_set(set_obj, project)
    except TypeError:
        return walk_set(set_obj)


def _pre_rally(set_obj: dict, project: dict) -> tuple[dict, list[dict]]:
    walked = _call_walk(set_obj, project)
    rows = list(walked.get("rows") or [])
    if rows and all(
        key in rows[0] for key in ("homeLineup", "awayLineup", "near", "serverPlayerId")
    ):
        return walked, rows
    fallback = _fallback_walk(set_obj)
    return fallback, fallback["rows"]


def _fallback_walk(set_obj: dict) -> dict:
    home_lineup = list(set_obj.get("homeLineup") or [])
    away_lineup = list(set_obj.get("awayLineup") or [])
    home_rotation = int(set_obj.get("homeRotation") or 1)
    away_rotation = int(set_obj.get("awayRotation") or 1)
    server = set_obj.get("firstServer") or "home"
    near = set_obj.get("near") or "home"
    home_score = 0
    away_score = 0
    changes_by_rally: dict[str, list[dict]] = defaultdict(list)
    for change in set_obj.get("changes") or []:
        rally_id = change.get("rallyId")
        if isinstance(rally_id, str):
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
            ) = _apply_score_change(
                change,
                home_score,
                away_score,
                home_rotation,
                away_rotation,
                server,
                near,
            )
        serving_lineup = home_lineup if server == "home" else away_lineup
        serving_rotation = home_rotation if server == "home" else away_rotation
        rows.append(
            {
                "rallyId": rally.get("id"),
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
        if winner not in ("home", "away"):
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
        "near": near,
        "homeLineup": home_lineup,
        "awayLineup": away_lineup,
        "conflicts": [],
    }


def _apply_score_change(
    change: dict,
    home_score: int,
    away_score: int,
    home_rotation: int,
    away_rotation: int,
    server: str,
    near: str,
) -> tuple[int, int, int, int, str, str]:
    kind = change.get("kind")
    team = change.get("team")
    if kind in ("substitution", "libero", "return"):
        return home_score, away_score, home_rotation, away_rotation, server, near
    if kind == "switch":
        near = "away" if near == "home" else "home"
    elif kind == "adjustment":
        if isinstance(change.get("homeScore"), int) and isinstance(change.get("awayScore"), int):
            home_score = change["homeScore"]
            away_score = change["awayScore"]
        elif team in ("home", "away") and isinstance(change.get("delta"), int):
            if team == "home":
                home_score += change["delta"]
            else:
                away_score += change["delta"]
    elif kind == "sanction" and team in ("home", "away"):
        delta = change.get("delta") if isinstance(change.get("delta"), int) else 1
        other = "away" if team == "home" else "home"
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
        if isinstance(change.get("homeScore"), int):
            home_score = change["homeScore"]
        if isinstance(change.get("awayScore"), int):
            away_score = change["awayScore"]
    return home_score, away_score, home_rotation, away_rotation, server, near


def _player_index(project: dict) -> dict[tuple[str, str | None], dict]:
    rows: dict[tuple[str, str | None], dict] = {}
    for team in ("home", "away"):
        for player in project.get(team, {}).get("players") or []:
            rows[(team, player["id"])] = _blank_player(team, player["id"])
    return rows


def _blank_player(team: str, player_id: str | None) -> dict:
    return {
        "team": team,
        "playerId": player_id,
        "attackAttempts": 0,
        "attackKills": 0,
        "attackErrors": 0,
        "attackPlays": 0,
        "attackUnknown": 0,
        "serveAttempts": 0,
        "serveAces": 0,
        "serveErrors": 0,
        "servePlays": 0,
        "serveUnknown": 0,
        "serveRun": 0,
        "receptionAttempts": 0,
        "receptionErrors": 0,
        "receptionGraded": 0,
        "receptionUnknownGrade": 0,
        "receptionGrade0": 0,
        "receptionGrade1": 0,
        "receptionGrade2": 0,
        "receptionGrade3": 0,
        "receptionPositive": 0,
        "receptionGradeSum": 0,
        "setAttempts": 0,
        "setAssists": 0,
        "setErrors": 0,
        "setPlays": 0,
        "digs": 0,
        "controlledDigs": 0,
        "digMisses": 0,
        "digOpportunities": 0,
        "digOpportunityDigs": 0,
        "digUnknownOpportunities": 0,
        "digDisputed": 0,
        "blockSolos": 0,
        "blockAssists": 0,
        "blockTouches": 0,
        "blockDeflections": 0,
        "blockErrors": 0,
        "pointsConceded": 0,
        "rallyIds": [],
        "attackRallyIds": [],
        "serveRallyIds": [],
        "receptionRallyIds": [],
        "setRallyIds": [],
        "digRallyIds": [],
        "blockRallyIds": [],
        "_serveStreak": 0,
        "_unknown": False,
    }


def _blank_team(team: str) -> dict:
    row = _blank_player(team, None)
    row.pop("playerId")
    row.pop("serveRun")
    row.pop("_serveStreak")
    row.update(
        {
            "team": team,
            "pointsScored": 0,
            "pointsConceded": 0,
            "sideOutAttempts": 0,
            "sideOuts": 0,
            "breakPointAttempts": 0,
            "breakPoints": 0,
            "firstAttackReceptions": 0,
            "firstAttackKills": 0,
            "firstAttackNoAttack": 0,
            "transitionAttempts": 0,
            "transitionKills": 0,
            "transitionKillsAfterDig": 0,
            "concededOpponentKills": 0,
            "concededAces": 0,
            "concededScoringBlocks": 0,
            "concededOtherErrors": 0,
            "defensiveOpportunities": 0,
            "defensiveDigs": 0,
            "defensiveDisputed": 0,
            "defensiveUnassigned": 0,
            "unknownHitterKills": 0,
            "unreviewedRallies": 0,
            "unknownContacts": 0,
            "opponentReceptionGraded": 0,
            "opponentReceptionGradeSum": 0,
            "homeSetters": [],
            "awaySetters": [],
            "_attackByPhase": {},
            "_attackByRotation": {},
            "_serveByType": {},
            "_receptionByGrade": {},
            "_setByRotation": {},
            "_setByPassGrade": {},
            "_blockByFrontRow": {},
            "_pointsByCause": {},
            "_pointsByRotation": {},
        }
    )
    return row


def _ensure_player(players: dict, team: str, player_id: str | None) -> dict:
    key = (team, player_id)
    if key not in players:
        players[key] = _blank_player(team, player_id)
    if player_id is None:
        players[key]["_unknown"] = True
    return players[key]


def _ref_rotation(state: dict, rotation_team: str) -> int:
    key = "awayRotation" if rotation_team == "away" else "homeRotation"
    try:
        value = int(state.get(key) or 1)
    except (TypeError, ValueError):
        value = 1
    if value < 1 or value > 6:
        return 1
    return value


def _accumulate_set(
    set_obj: dict,
    rows: list[dict],
    buckets: dict,
    rotation_team: str,
) -> None:
    by_id = {row.get("rallyId"): row for row in rows}
    setters = {
        "homeSetters": list(set_obj.get("homeSetters") or []),
        "awaySetters": list(set_obj.get("awaySetters") or []),
    }
    for bucket in buckets.values():
        if setters["homeSetters"]:
            bucket["teams"]["home"]["homeSetters"] = list(setters["homeSetters"])
        if setters["awaySetters"]:
            bucket["teams"]["away"]["awaySetters"] = list(setters["awaySetters"])

    for rally in set_obj.get("rallies") or []:
        state = by_id.get(rally.get("id")) or {}
        ref = _ref_rotation(state, rotation_team)
        targets = [buckets[None], buckets[ref]]
        if not rally.get("confirmed"):
            for bucket in targets:
                for side in ("home", "away"):
                    bucket["teams"][side]["unreviewedRallies"] += 1
            continue
        winner = rally.get("winner")
        if winner == "replay" or winner not in ("home", "away"):
            continue
        for bucket in targets:
            _score_rally(rally, state, winner, bucket["players"], bucket["teams"])


def _score_rally(
    rally: dict,
    state: dict,
    winner: str,
    players: dict,
    teams: dict,
) -> None:
    rally_id = rally.get("id")
    server = state.get("server") or "home"
    receiver = "away" if server == "home" else "home"
    loser = "away" if winner == "home" else "home"
    cause, fault = terminal_point(rally, loser)

    teams[winner]["pointsScored"] += 1
    teams[loser]["pointsConceded"] += 1
    _add_id(teams[winner]["rallyIds"], rally_id)
    _add_id(teams[loser]["rallyIds"], rally_id)
    _bump_point_breakdown(teams[winner], teams[loser], cause, state, rally_id)

    if winner == receiver:
        teams[receiver]["sideOuts"] += 1
    teams[receiver]["sideOutAttempts"] += 1
    if winner == server:
        teams[server]["breakPoints"] += 1
    teams[server]["breakPointAttempts"] += 1

    if cause == "kill":
        teams[loser]["concededOpponentKills"] += 1
    elif cause == "ace":
        teams[loser]["concededAces"] += 1
    elif cause == "block":
        teams[loser]["concededScoringBlocks"] += 1
    else:
        teams[loser]["concededOtherErrors"] += 1

    contacts = _in_order(rally)
    _serve_runs(contacts, state, winner, server, players)
    _first_attacks(contacts, receiver, teams[receiver], rally_id)
    team_had_dig = {"home": False, "away": False}
    contacts_by_id = {contact.get("id"): contact for contact in contacts}

    for index, contact in enumerate(contacts):
        team = contact.get("team")
        if team not in ("home", "away"):
            continue
        player_id = contact.get("playerId")
        player = _ensure_player(players, team, player_id)
        team_row = teams[team]
        if player_id is None:
            team_row["unknownContacts"] += 1
        skill = contact.get("skill")
        _add_id(player["rallyIds"], rally_id)
        if skill == "attack":
            _count_attack(contact, player, team_row, state, rally_id)
        elif skill == "serve":
            _count_serve(contact, contacts[index + 1 :], player, team_row, rally_id)
        elif skill == "reception":
            _count_reception(contact, player, team_row, rally_id)
        elif skill == "set":
            _count_set(
                contact,
                contacts[:index],
                contacts_by_id,
                player,
                team_row,
                state,
                rally_id,
            )
        elif skill == "dig":
            if _count_dig(contact, player, team_row, rally_id):
                team_had_dig[team] = True
        elif skill == "block":
            _count_block(contact, contacts, player, team_row, state, rally_id)
        if contact is fault:
            player["pointsConceded"] += 1

    for side in ("home", "away"):
        if not team_had_dig[side]:
            continue
        for contact in contacts:
            if (
                contact.get("team") == side
                and contact.get("skill") == "attack"
                and (contact.get("phase") or "") == "transition"
                and (contact.get("outcome") or "").lower() == "kill"
            ):
                teams[side]["transitionKillsAfterDig"] += 1


def _serve_runs(contacts, state, winner, server, players) -> None:
    server_id = state.get("serverPlayerId")
    if server_id is None:
        lineup = state.get("homeLineup") if server == "home" else state.get("awayLineup")
        rotation = state.get("homeRotation") if server == "home" else state.get("awayRotation")
        if lineup and rotation:
            server_id = server_player(list(lineup), int(rotation))
    if not isinstance(server_id, str):
        for contact in contacts:
            if contact.get("skill") == "serve" and contact.get("team") == server:
                server_id = contact.get("playerId")
                break
    if not isinstance(server_id, str):
        return
    player = _ensure_player(players, server, server_id)
    if winner == server:
        player["_serveStreak"] += 1
        if player["_serveStreak"] > player["serveRun"]:
            player["serveRun"] = player["_serveStreak"]
    else:
        player["_serveStreak"] = 0


def _first_attacks(contacts, receiver, team_row, rally_id) -> None:
    for index, contact in enumerate(contacts):
        if contact.get("team") != receiver or contact.get("skill") != "reception":
            continue
        attack = None
        for later in contacts[index + 1 :]:
            if later.get("team") == receiver and later.get("skill") == "reception":
                break
            if later.get("team") == receiver and later.get("skill") == "attack":
                attack = later
                break
        if attack is None:
            team_row["firstAttackNoAttack"] += 1
            continue
        team_row["firstAttackReceptions"] += 1
        if (attack.get("outcome") or "").lower() == "kill":
            team_row["firstAttackKills"] += 1
        _add_id(team_row["rallyIds"], rally_id)


def _count_attack(contact, player, team_row, state, rally_id) -> None:
    outcome = (contact.get("outcome") or "").lower()
    for row in (player, team_row):
        row["attackAttempts"] += 1
        if outcome == "kill":
            row["attackKills"] += 1
        elif outcome == "error":
            row["attackErrors"] += 1
        elif outcome == "play":
            row["attackPlays"] += 1
        else:
            row["attackUnknown"] += 1
        _add_id(row["attackRallyIds"], rally_id)
    if contact.get("playerId") is None and outcome == "kill":
        team_row["unknownHitterKills"] += 1
    phase = contact.get("phase") or ""
    rotation = (
        state.get("homeRotation")
        if contact.get("team") == "home"
        else state.get("awayRotation")
    )
    _bump_attack_group(team_row["_attackByPhase"], phase or "unknown", outcome, rally_id)
    _bump_attack_group(team_row["_attackByRotation"], rotation or 0, outcome, rally_id)
    if phase == "transition":
        team_row["transitionAttempts"] += 1
        if outcome == "kill":
            team_row["transitionKills"] += 1


def _count_serve(contact, later, player, team_row, rally_id) -> None:
    outcome = (contact.get("outcome") or "").lower()
    for row in (player, team_row):
        row["serveAttempts"] += 1
        if outcome == "ace":
            row["serveAces"] += 1
        elif outcome == "error":
            row["serveErrors"] += 1
        elif outcome == "play":
            row["servePlays"] += 1
        else:
            row["serveUnknown"] += 1
        _add_id(row["serveRallyIds"], rally_id)
    serve_type = contact.get("type") or "unknown"
    bucket = team_row["_serveByType"].setdefault(
        serve_type,
        {
            "type": serve_type,
            "attempts": 0,
            "aces": 0,
            "errors": 0,
            "inPlay": 0,
            "rallyIds": [],
        },
    )
    bucket["attempts"] += 1
    if outcome == "ace":
        bucket["aces"] += 1
    elif outcome == "error":
        bucket["errors"] += 1
    elif outcome == "play":
        bucket["inPlay"] += 1
    _add_id(bucket["rallyIds"], rally_id)
    for nxt in later:
        if nxt.get("skill") == "reception" and nxt.get("team") != contact.get("team"):
            grade = _grade(nxt)
            if grade is not None:
                team_row["opponentReceptionGraded"] += 1
                team_row["opponentReceptionGradeSum"] += grade
            break


def _count_reception(contact, player, team_row, rally_id) -> None:
    outcome = (contact.get("outcome") or "").lower()
    grade = _grade(contact)
    if outcome == "error" and grade is None:
        grade = 0
    for row in (player, team_row):
        row["receptionAttempts"] += 1
        if outcome == "error" or grade == 0:
            row["receptionErrors"] += 1
        if grade is None:
            row["receptionUnknownGrade"] += 1
        else:
            row["receptionGraded"] += 1
            row[f"receptionGrade{grade}"] += 1
            row["receptionGradeSum"] += grade
            if grade >= 2:
                row["receptionPositive"] += 1
        _add_id(row["receptionRallyIds"], rally_id)
    bucket = team_row["_receptionByGrade"].setdefault(
        grade, {"grade": grade, "attempts": 0, "rallyIds": []}
    )
    bucket["attempts"] += 1
    _add_id(bucket["rallyIds"], rally_id)


def _count_set(
    contact, earlier, contacts_by_id, player, team_row, state, rally_id
) -> None:
    outcome = (contact.get("outcome") or "").lower()
    assist = contact.get("assist") is True
    for row in (player, team_row):
        row["setAttempts"] += 1
        if assist:
            row["setAssists"] += 1
        if outcome == "error":
            row["setErrors"] += 1
        elif outcome == "play":
            row["setPlays"] += 1
        _add_id(row["setRallyIds"], rally_id)
    rotation = (
        state.get("homeRotation")
        if contact.get("team") == "home"
        else state.get("awayRotation")
    )
    bucket = team_row["_setByRotation"].setdefault(
        rotation or 0,
        {"rotation": rotation or 0, "attempts": 0, "assists": 0, "rallyIds": []},
    )
    bucket["attempts"] += 1
    if assist:
        bucket["assists"] += 1
    _add_id(bucket["rallyIds"], rally_id)

    pass_grade = None
    for prior in reversed(earlier):
        if prior.get("team") == contact.get("team") and prior.get("skill") == "reception":
            pass_grade = _grade(prior)
            break
    linked = contacts_by_id.get(contact.get("linkedId") or contact.get("nextId"))
    kill = bool(
        linked
        and linked.get("skill") == "attack"
        and (linked.get("outcome") or "").lower() == "kill"
    )
    grade_bucket = team_row["_setByPassGrade"].setdefault(
        pass_grade,
        {"grade": pass_grade, "attempts": 0, "assists": 0, "kills": 0, "rallyIds": []},
    )
    grade_bucket["attempts"] += 1
    if assist:
        grade_bucket["assists"] += 1
    if kill:
        grade_bucket["kills"] += 1
    _add_id(grade_bucket["rallyIds"], rally_id)


def _count_dig(contact, player, team_row, rally_id) -> bool:
    outcome = (contact.get("outcome") or "").lower()
    disputed = contact.get("disputed") is True
    opportunity = contact.get("opportunity")
    success = outcome in DIG_SUCCESS or contact.get("controlled") is True
    miss = outcome in DIG_MISS
    for row in (player, team_row):
        if success:
            row["digs"] += 1
            if contact.get("controlled") is True:
                row["controlledDigs"] += 1
        if miss:
            row["digMisses"] += 1
        if disputed:
            row["digDisputed"] += 1
        elif opportunity is True:
            row["digOpportunities"] += 1
            if success:
                row["digOpportunityDigs"] += 1
        elif opportunity is not False and not success and not miss:
            row["digUnknownOpportunities"] += 1
        _add_id(row["digRallyIds"], rally_id)
    if disputed:
        team_row["defensiveDisputed"] += 1
    elif opportunity is True:
        team_row["defensiveOpportunities"] += 1
        if success:
            team_row["defensiveDigs"] += 1
    elif contact.get("playerId") is None and opportunity is not False:
        team_row["defensiveUnassigned"] += 1
    elif opportunity is None and not success and not miss:
        team_row["defensiveUnassigned"] += 1
    return success and not disputed


def _count_block(contact, contacts, player, team_row, state, rally_id) -> None:
    credit = contact.get("blockCredit")
    outcome = (contact.get("outcome") or "").lower()
    for row in (player, team_row):
        if credit == "solo":
            row["blockSolos"] += 1
        elif credit == "assist":
            row["blockAssists"] += 1
        elif credit == "touch":
            row["blockTouches"] += 1
        elif credit == "deflection":
            row["blockDeflections"] += 1
        elif credit == "error" or outcome == "error":
            row["blockErrors"] += 1
        _add_id(row["blockRallyIds"], rally_id)
    team = contact.get("team")
    player_id = contact.get("playerId")
    bucket = team_row["_blockByFrontRow"].setdefault(
        player_id,
        {
            "playerId": player_id,
            "solos": 0,
            "assists": 0,
            "touches": 0,
            "opponentKills": 0,
            "opponentErrors": 0,
            "rallyIds": [],
        },
    )
    if credit == "solo":
        bucket["solos"] += 1
    elif credit == "assist":
        bucket["assists"] += 1
    elif credit == "touch":
        bucket["touches"] += 1
    opponent = "away" if team == "home" else "home"
    for other in contacts:
        if other.get("team") == opponent and other.get("skill") == "attack":
            other_outcome = (other.get("outcome") or "").lower()
            if other_outcome == "kill":
                bucket["opponentKills"] += 1
            elif other_outcome == "error":
                bucket["opponentErrors"] += 1
    _add_id(bucket["rallyIds"], rally_id)
    del state


def _in_order(rally: dict) -> list[dict]:
    return sorted(
        rally.get("contacts") or [],
        key=lambda item: (item.get("time") or 0, item.get("id") or ""),
    )


def terminal_point(rally: dict, loser: str) -> tuple[str, dict | None]:
    """Return the one point cause and, when a stored error ended the rally, that contact.

    The point is conceded by at most one contact. A stored cause wins. Without
    one, the last contact decides, and successive faults count only the first.
    """
    contacts = _in_order(rally)
    cause = rally.get("cause")
    if isinstance(cause, str) and cause in CAUSES:
        return cause, _fault_for_cause(contacts, loser, cause)
    if not contacts:
        return "unknown", None
    start = len(contacts)
    while start and contacts[start - 1].get("team") == loser and _outcome(contacts[start - 1]) == "error":
        start -= 1
    if start == len(contacts):
        return _cause_of(contacts[-1]), None
    if start:
        before = contacts[start - 1]
        earned = _cause_of(before)
        if before.get("team") != loser and earned in ("kill", "ace", "block"):
            return earned, None
    return _cause_of(contacts[start]), contacts[start]


def _fault_for_cause(contacts: list[dict], loser: str, cause: str) -> dict | None:
    if cause not in ERROR_SKILLS and cause != "otherError":
        return None
    for contact in reversed(contacts):
        if contact.get("team") != loser:
            continue
        skill = contact.get("skill")
        if cause == "otherError":
            if skill not in ERROR_SKILLS.values() and _outcome(contact) == "error":
                return contact
        elif skill == ERROR_SKILLS[cause] and (
            _outcome(contact) == "error"
            or (skill == "block" and contact.get("blockCredit") == "error")
            or (skill == "reception" and _grade(contact) == 0)
        ):
            return contact
    return None


def _outcome(contact: dict) -> str:
    return (contact.get("outcome") or "").lower()


def _cause_of(contact: dict) -> str:
    skill = contact.get("skill")
    outcome = _outcome(contact)
    if skill == "attack" and outcome == "kill":
        return "kill"
    if skill == "serve" and outcome == "ace":
        return "ace"
    if skill == "block" and outcome == "kill":
        return "block"
    if outcome == "error":
        return next((cause for cause, name in ERROR_SKILLS.items() if name == skill), "otherError")
    return "unknown"


def _bump_point_breakdown(winner_row, loser_row, cause, state, rally_id) -> None:
    for row, scored, conceded in (
        (winner_row, 1, 0),
        (loser_row, 0, 1),
    ):
        rotation = (
            state.get("homeRotation")
            if row["team"] == "home"
            else state.get("awayRotation")
        )
        cause_bucket = row["_pointsByCause"].setdefault(
            cause, {"cause": cause, "scored": 0, "conceded": 0, "rallyIds": []}
        )
        cause_bucket["scored"] += scored
        cause_bucket["conceded"] += conceded
        _add_id(cause_bucket["rallyIds"], rally_id)
        rot_bucket = row["_pointsByRotation"].setdefault(
            rotation or 0,
            {"rotation": rotation or 0, "scored": 0, "conceded": 0, "rallyIds": []},
        )
        rot_bucket["scored"] += scored
        rot_bucket["conceded"] += conceded
        _add_id(rot_bucket["rallyIds"], rally_id)


def _bump_attack_group(store, key, outcome, rally_id) -> None:
    bucket = store.setdefault(key, {"attempts": 0, "kills": 0, "errors": 0, "rallyIds": []})
    bucket["attempts"] += 1
    if outcome == "kill":
        bucket["kills"] += 1
    elif outcome == "error":
        bucket["errors"] += 1
    _add_id(bucket["rallyIds"], rally_id)


def _grade(contact: dict) -> int | None:
    value = contact.get("grade")
    if value in (0, 1, 2, 3):
        return int(value)
    if isinstance(value, str) and value.strip() in {"0", "1", "2", "3"}:
        return int(value.strip())
    return None


def _add_id(bucket: list, rally_id) -> None:
    if rally_id is None:
        return
    if rally_id not in bucket:
        bucket.append(rally_id)


def _rate(numerator: int, denominator: int) -> float | None:
    if not denominator:
        return None
    return numerator / denominator


def _hitting(kills: int, errors: int, attempts: int) -> float | None:
    if not attempts:
        return None
    return (kills - errors) / attempts


def _half_up(value: Decimal, places: int = 3) -> Decimal:
    quant = Decimal("1").scaleb(-places)
    return value.quantize(quant, rounding=ROUND_HALF_UP)


def _display_rate(numerator: int, denominator: int) -> str | None:
    if not denominator:
        return None
    value = _half_up(Decimal(numerator) / Decimal(denominator))
    return f"{value:.3f}"


def _display_hitting(kills: int, errors: int, attempts: int) -> str | None:
    if not attempts:
        return None
    value = _half_up(Decimal(kills - errors) / Decimal(attempts))
    text = f"{value:.3f}"
    if text.startswith("0"):
        return text[1:]
    if text.startswith("-0"):
        return "-" + text[2:]
    return text


def _display_average(total: int, count: int) -> str | None:
    if not count:
        return None
    value = _half_up(Decimal(total) / Decimal(count))
    return f"{value:.3f}"


def _display_shares(solos: int, assists: int) -> str:
    value = _half_up(Decimal(solos) + (Decimal(assists) / Decimal(2)))
    return f"{value:.3f}"


def _finish_skill_rates(row: dict) -> None:
    row["attackKillRate"] = _rate(row["attackKills"], row["attackAttempts"])
    row["attackHittingPct"] = _hitting(
        row["attackKills"], row["attackErrors"], row["attackAttempts"]
    )
    row["attackKillRateDisplay"] = _display_rate(row["attackKills"], row["attackAttempts"])
    row["attackHittingPctDisplay"] = _display_hitting(
        row["attackKills"], row["attackErrors"], row["attackAttempts"]
    )
    decided_serves = row["serveAttempts"] - row["serveUnknown"]
    row["serveInRate"] = _rate(decided_serves - row["serveErrors"], decided_serves)
    row["serveInRateDisplay"] = _display_rate(
        decided_serves - row["serveErrors"], decided_serves
    )
    row["receptionPositiveRate"] = _rate(row["receptionPositive"], row["receptionGraded"])
    row["receptionAverageGrade"] = _rate(row["receptionGradeSum"], row["receptionGraded"])
    row["receptionPositiveRateDisplay"] = _display_rate(
        row["receptionPositive"], row["receptionGraded"]
    )
    row["receptionAverageGradeDisplay"] = _display_average(
        row["receptionGradeSum"], row["receptionGraded"]
    )
    row["digSuccessRate"] = _rate(row["digOpportunityDigs"], row["digOpportunities"])
    row["digSuccessRateDisplay"] = _display_rate(row["digOpportunityDigs"], row["digOpportunities"])
    row["blockShares"] = row["blockSolos"] + (row["blockAssists"] / 2)
    row["blockSharesDisplay"] = _display_shares(row["blockSolos"], row["blockAssists"])
    row.pop("receptionGradeSum", None)


def _player_rows(project: dict, players: dict) -> list[dict]:
    order = []
    for team in ("home", "away"):
        for person in project.get(team, {}).get("players") or []:
            order.append(players[(team, person["id"])])
        unknown = players.get((team, None))
        if unknown and unknown.get("_unknown"):
            order.append(unknown)
    extras = [
        row
        for key, row in players.items()
        if row not in order and (row.get("_unknown") or row["playerId"] is not None)
    ]
    extras.sort(key=lambda row: (row["team"], row["playerId"] or ""))
    finished = []
    for row in order + extras:
        item = dict(row)
        item.pop("_serveStreak", None)
        item.pop("_unknown", None)
        _finish_skill_rates(item)
        finished.append(item)
    return finished


def _finish_team(row: dict) -> dict:
    item = dict(row)
    item.pop("playerId", None)
    item.pop("_serveStreak", None)
    item.pop("_unknown", None)
    _finish_skill_rates(item)
    item["sideOutRate"] = _rate(item["sideOuts"], item["sideOutAttempts"])
    item["sideOutRateDisplay"] = _display_rate(item["sideOuts"], item["sideOutAttempts"])
    item["breakPointRate"] = _rate(item["breakPoints"], item["breakPointAttempts"])
    item["breakPointRateDisplay"] = _display_rate(
        item["breakPoints"], item["breakPointAttempts"]
    )
    item["firstAttackConversion"] = _rate(
        item["firstAttackKills"], item["firstAttackReceptions"]
    )
    item["firstAttackConversionDisplay"] = _display_rate(
        item["firstAttackKills"], item["firstAttackReceptions"]
    )
    item["transitionKillRate"] = _rate(item["transitionKills"], item["transitionAttempts"])
    item["transitionKillRateDisplay"] = _display_rate(
        item["transitionKills"], item["transitionAttempts"]
    )
    item["defensiveSuccessRate"] = _rate(
        item["defensiveDigs"], item["defensiveOpportunities"]
    )
    item["defensiveSuccessRateDisplay"] = _display_rate(
        item["defensiveDigs"], item["defensiveOpportunities"]
    )
    item["opponentReceptionAverageGrade"] = _rate(
        item["opponentReceptionGradeSum"], item["opponentReceptionGraded"]
    )
    item["opponentReceptionAverageGradeDisplay"] = _display_average(
        item["opponentReceptionGradeSum"], item["opponentReceptionGraded"]
    )
    item.pop("opponentReceptionGradeSum", None)
    item["attackByPhase"] = _finish_attack_groups(item.pop("_attackByPhase"), "phase")
    item["attackByRotation"] = _finish_attack_groups(
        item.pop("_attackByRotation"), "rotation"
    )
    item["serveByType"] = _sorted_groups(item.pop("_serveByType"), "type")
    item["receptionByGrade"] = _sorted_groups(
        item.pop("_receptionByGrade"), "grade", none_last=True
    )
    item["setByRotation"] = _sorted_groups(item.pop("_setByRotation"), "rotation")
    item["setByPassGrade"] = _sorted_groups(
        item.pop("_setByPassGrade"), "grade", none_last=True
    )
    item["blockByFrontRow"] = _sorted_groups(item.pop("_blockByFrontRow"), "playerId")
    item["pointsByCause"] = _sorted_groups(item.pop("_pointsByCause"), "cause")
    item["pointsByRotation"] = _sorted_groups(item.pop("_pointsByRotation"), "rotation")
    return item


def _finish_attack_groups(store: dict, key_name: str) -> list[dict]:
    rows = []
    for key, bucket in store.items():
        rows.append(
            {
                key_name: key,
                "attempts": bucket["attempts"],
                "kills": bucket["kills"],
                "errors": bucket["errors"],
                "hittingPct": _hitting(bucket["kills"], bucket["errors"], bucket["attempts"]),
                "hittingPctDisplay": _display_hitting(
                    bucket["kills"], bucket["errors"], bucket["attempts"]
                ),
                "rallyIds": list(bucket["rallyIds"]),
            }
        )
    rows.sort(key=lambda item: _sort_value(item[key_name]))
    return rows


def _sorted_groups(store: dict, key_name: str, none_last: bool = False) -> list[dict]:
    rows = [dict(item) for item in store.values()]
    rows.sort(key=lambda item: _sort_value(item.get(key_name), none_last=none_last))
    return rows


def _sort_value(value, none_last: bool = False):
    if isinstance(value, (int, float)):
        return (0, value)
    if value is None:
        return (2 if none_last else 0, "")
    return (1, str(value))


def _finish_bucket(project: dict, bucket: dict) -> dict:
    return {
        "players": _player_rows(project, bucket["players"]),
        "teams": [_finish_team(bucket["teams"][side]) for side in ("home", "away")],
    }
