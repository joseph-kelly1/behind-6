"""Filtered season measures for one club team.

Every rate is a summed numerator over a summed denominator. The counts come from
scoring.match_stats.rally_counts, so this module holds no scoring rules.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
import unicodedata

from scoring.match_stats import (
    CAUSES,
    _display_average,
    _display_hitting,
    _display_rate,
    rally_counts,
)
from scoring.rotations import walk_set
from scoring.season import roster_key, rubric_version

UNKNOWN_OPPONENT = "?unknown"
UNKNOWN_PLAYER = "unknown"
SIDES = ("home", "away")
COURT_SKILLS = ("attack", "serve")

CAUSE_LABELS = {
    "kill": "opponent kill",
    "ace": "opponent ace",
    "block": "opponent scoring block",
    "attackError": "our attack error",
    "serveError": "our serve error",
    "receptionError": "our reception error",
    "blockError": "our block error",
    "otherError": "our other error",
    "unknown": "cause not recorded",
}


def _sum(*keys: str) -> tuple:
    return tuple((key[1:], -1) if key.startswith("-") else (key, 1) for key in keys)


def _count(key: str, label: str, source: str | None = None) -> tuple:
    return (key, label, "count", _sum(source or key), None)


def _rate(key: str, label: str, top: tuple, bottom: tuple, kind: str = "rate") -> tuple:
    return (key, label, kind, top, bottom)


_ATTACK = (
    _count("attackAttempts", "Attack attempts"),
    _count("attackKills", "Kills"),
    _count("attackErrors", "Attack errors"),
    _rate("hittingPct", "Hitting percentage", _sum("attackKills", "-attackErrors"), _sum("attackAttempts"), "hitting"),
)
_SERVE = (
    _rate("serveInRate", "Serve-in rate", _sum("serveAttempts", "-serveUnknown", "-serveErrors"),
          _sum("serveAttempts", "-serveUnknown")),
    _count("serveAces", "Aces"),
    _count("serveErrors", "Serve errors"),
)
_RECEPTION = (
    _count("receptionAttempts", "Receptions"),
    _count("receptionGrade3", "Grade 3 receptions"),
    _count("receptionGrade2", "Grade 2 receptions"),
    _count("receptionGrade1", "Grade 1 receptions"),
    _count("receptionGrade0", "Grade 0 receptions"),
    _count("receptionUnknownGrade", "Ungraded receptions"),
    _rate("receptionPositiveRate", "Positive reception rate", _sum("receptionPositive"), _sum("receptionGraded")),
    _rate("receptionAverageGrade", "Average reception grade", _sum("receptionGradeSum"), _sum("receptionGraded"), "average"),
)
_DIGS = (_count("digs", "Digs"), _count("controlledDigs", "Controlled digs"))
_NET = (
    _count("setAssists", "Set assists"),
    _count("blockSolos", "Solo blocks"),
    _count("blockAssists", "Block assists"),
)

TEAM_MEASURES = (
    _rate("sideOutRate", "Side-out rate", _sum("sideOuts"), _sum("sideOutAttempts")),
    _rate("breakPointRate", "Break-point rate", _sum("breakPoints"), _sum("breakPointAttempts")),
    _rate("firstAttackConversion", "First attack conversion", _sum("firstAttackKills"), _sum("firstAttackReceptions")),
    _count("firstAttackNoAttack", "Receptions with no attack"),
    _rate("transitionKillRate", "Transition kill rate", _sum("transitionKills"), _sum("transitionAttempts")),
    _count("pointsConceded", "Points conceded"),
    *(_count(f"conceded:{cause}", f"Conceded: {CAUSE_LABELS[cause]}") for cause in CAUSES),
    *_ATTACK,
    *_SERVE,
    *_RECEPTION,
    *_DIGS,
    _rate("digRate", "Reviewed dig rate", _sum("defensiveDigs"), _sum("defensiveOpportunities")),
    *_NET,
)
PLAYER_MEASURES = (
    *_ATTACK,
    *_SERVE,
    *_RECEPTION,
    *_DIGS,
    _rate("digRate", "Reviewed dig rate", _sum("digOpportunityDigs"), _sum("digOpportunities")),
    *_NET,
)


def normalize_name(name: object) -> str:
    if not isinstance(name, str):
        return ""
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def parse_date(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


def _measure(spec: tuple, counts: Counter) -> dict:
    key, label, kind, top, bottom = spec
    numerator = sum(counts[name] * sign for name, sign in top)
    if bottom is None:
        return {"key": key, "label": label, "kind": kind, "numerator": numerator,
                "denominator": None, "display": str(numerator)}
    denominator = sum(counts[name] * sign for name, sign in bottom)
    if kind == "hitting":
        kills, errors = counts["attackKills"], counts["attackErrors"]
        display = _display_hitting(kills, errors, denominator)
    elif kind == "average":
        display = _display_average(numerator, denominator)
    else:
        display = _display_rate(numerator, denominator)
    return {"key": key, "label": label, "kind": kind, "numerator": numerator,
            "denominator": denominator, "display": display}


def measures(specs: tuple, counts: Counter) -> list[dict]:
    return [_measure(spec, counts) for spec in specs]


def _numbers(row: dict) -> Counter:
    counts = Counter({key: value for key, value in row.items() if type(value) is int and key != "serveRun"})
    for cause, bucket in (row.get("_pointsByCause") or {}).items():
        counts[f"conceded:{cause}"] += bucket["conceded"]
    return counts


def team_options(entries: list[dict]) -> list[dict]:
    teams: dict[str, dict] = {}
    for entry in entries:
        for side in SIDES:
            name = entry["project"][side]["name"]
            key = normalize_name(name)
            if not key:
                continue
            team = teams.setdefault(key, {"key": key, "name": name, "names": set(), "matches": set()})
            team["names"].add(name)
            team["matches"].add(entry["id"])
    return [{**team, "names": sorted(team["names"]), "matches": len(team["matches"])}
            for _key, team in sorted(teams.items())]


def _our_side(entry: dict, team: str) -> tuple[str | None, bool]:
    sides = [side for side in SIDES if normalize_name(entry["project"][side]["name"]) == team]
    if len(sides) == 1:
        return sides[0], False
    return None, len(sides) == 2


def _opponent(entry: dict, side: str) -> tuple[str, str | None]:
    name = entry["project"]["away" if side == "home" else "home"]["name"]
    key = normalize_name(name)
    return (key, name) if key else (UNKNOWN_OPPONENT, None)


def _end_point(contact: dict, contacts: list[dict]) -> dict | None:
    """Match endpointOf in web/src/domain/courtReport.ts."""
    next_id = contact.get("nextId")
    if next_id:
        for item in contacts:
            if item.get("id") == next_id and item.get("origin"):
                return item["origin"]
    if contact.get("end"):
        return contact["end"]
    block = _block_touch(contact, contacts)
    return block.get("origin") if block else None


def _block_touch(attack: dict, contacts: list[dict]) -> dict | None:
    """Match blockTouch in web/src/domain/attack.ts."""
    if attack.get("skill") != "attack":
        return None
    ordered = sorted(contacts, key=lambda item: item["time"])
    block = next((item for item in ordered if item.get("id") == attack.get("nextId")), None)
    if block is None:
        index = next(i for i, item in enumerate(ordered) if item.get("id") == attack.get("id"))
        block = ordered[index + 1] if index + 1 < len(ordered) else None
    if block and block.get("skill") == "block" and block.get("team") != attack.get("team"):
        return block
    return None


def select(entries: list[dict], aliases: dict, filters: dict) -> dict:
    """Return the matches and scored rallies that pass every filter.

    filters keys: tournament, team, opponent, dateFrom, dateTo, player, sets.
    Without a team no rally is counted, because home and away can swap.
    """
    team = normalize_name(filters.get("team"))
    tournament = filters.get("tournament") or ""
    opponent = filters.get("opponent") or ""
    if opponent and opponent != UNKNOWN_OPPONENT:
        opponent = normalize_name(opponent)
    date_from = filters.get("dateFrom")
    date_to = filters.get("dateTo")
    complete_only = filters.get("sets") == "complete"
    matches, rallies, court = [], [], []
    players: dict[str, dict] = {}
    opponents: dict[str, str | None] = {}
    unknown_dates = 0
    ambiguous = []
    for entry in sorted(entries, key=lambda item: (parse_date(item.get("playedAt")) or "", item["id"])):
        project = entry["project"]
        side, both = _our_side(entry, team) if team else (None, False)
        if team and side is None:
            if both:
                ambiguous.append(project["name"])
            continue
        opponent_key, opponent_name = _opponent(entry, side) if side else ("", None)
        if side:
            opponents.setdefault(opponent_key, opponent_name)
        if tournament and entry.get("tournament") != tournament:
            continue
        if side and opponent and opponent_key != opponent:
            continue
        played = parse_date(entry.get("playedAt"))
        if date_from or date_to:
            if played is None:
                unknown_dates += 1
                continue
            if (date_from and played < date_from) or (date_to and played > date_to):
                continue
        match = {"matchId": entry["id"], "matchKey": entry["matchKey"], "name": project["name"],
                 "sourceName": entry.get("sourceName"), "tournament": entry.get("tournament"),
                 "playedAt": played, "side": side,
                 "ourName": project[side]["name"] if side else None, "opponent": opponent_name,
                 "home": project["home"]["name"], "away": project["away"]["name"],
                 "rubricVersion": rubric_version(project), "sets": 0, "rallies": 0, "playerKeys": []}
        matches.append(match)
        roster = {}
        if side:
            for person in project[side].get("players", []):
                key = roster_key(entry, side, person, aliases)
                roster[person["id"]] = key
                player = players.setdefault(key, {"playerKey": key, "name": person["name"],
                                                  "number": person["number"], "matchIds": set()})
                player["matchIds"].add(entry["id"])
                match["playerKeys"].append(key)
        for set_obj in project.get("sets", []):
            walked = walk_set(set_obj, project)
            if complete_only and not (set_obj.get("complete") and not walked.get("conflicts")):
                continue
            match["sets"] += 1
            if not side:
                continue
            numbers = {rally["id"]: index for index, rally in enumerate(set_obj.get("rallies") or [], 1)}
            for rally, state, player_rows, team_rows in rally_counts(project, set_obj):
                match["rallies"] += 1
                by_player: dict[str, Counter] = {}
                for (row_side, player_id), row in player_rows.items():
                    if row_side != side:
                        continue
                    counts = _numbers(row)
                    if any(counts.values()):
                        key = roster.get(player_id, UNKNOWN_PLAYER)
                        by_player.setdefault(key, Counter()).update(counts)
                rallies.append({"matchId": entry["id"], "setId": set_obj["id"], "setName": set_obj["name"],
                                "number": numbers[rally["id"]], "rallyId": rally["id"],
                                "team": _numbers(team_rows[side]), "players": by_player})
                contacts = rally.get("contacts") or []
                for contact in contacts:
                    if contact.get("team") != side or contact.get("skill") not in COURT_SKILLS:
                        continue
                    court.append({
                        "matchId": entry["id"], "setId": set_obj["id"], "rallyId": rally["id"],
                        "contactId": contact["id"], "skill": contact["skill"],
                        "outcome": contact.get("outcome") or "",
                        "playerKey": roster.get(contact.get("playerId"), UNKNOWN_PLAYER),
                        "origin": contact.get("origin"), "end": _end_point(contact, contacts),
                        # "home" keeps our team at the left of the court, whichever side it played.
                        "near": "home" if state.get("near") == side else "away",
                    })
    if any(UNKNOWN_PLAYER in rally["players"] for rally in rallies):
        ids = {rally["matchId"] for rally in rallies if UNKNOWN_PLAYER in rally["players"]}
        players[UNKNOWN_PLAYER] = {"playerKey": UNKNOWN_PLAYER, "name": "Unknown", "number": "", "matchIds": ids}
    return {"team": team, "player": filters.get("player") or "", "matches": matches, "rallies": rallies,
            "players": players, "opponents": opponents, "court": court,
            "unknownDates": unknown_dates, "ambiguous": ambiguous}


def _totals(selection: dict, of: str) -> dict[str, Counter]:
    """Sum counts per match for the team (of == "") or for one player."""
    totals: dict[str, Counter] = {}
    for rally in selection["rallies"]:
        counts = rally["players"].get(of) if of else rally["team"]
        if counts:
            totals.setdefault(rally["matchId"], Counter()).update(counts)
    return totals


def _combined(per_match: dict[str, Counter]) -> Counter:
    combined: Counter = Counter()
    for counts in per_match.values():
        combined.update(counts)
    return combined


def match_rows(selection: dict, of: str) -> list[dict]:
    specs = PLAYER_MEASURES if of else TEAM_MEASURES
    per_match = _totals(selection, of)
    return [{"matchId": match["matchId"], "name": match["name"], "playedAt": match["playedAt"],
             "side": match["side"], "opponent": match["opponent"],
             "measures": measures(specs, per_match.get(match["matchId"], Counter()))}
            for match in selection["matches"] if not of or of in match["playerKeys"] or match["matchId"] in per_match]


def player_rows(selection: dict) -> list[dict]:
    rows = []
    for key, player in selection["players"].items():
        if selection["player"] and key != selection["player"]:
            continue
        rows.append({"playerKey": key, "name": player["name"], "number": player["number"],
                     "matches": len(player["matchIds"]),
                     "measures": measures(PLAYER_MEASURES, _combined(_totals(selection, key)))})
    rows.sort(key=lambda row: (row["playerKey"] == UNKNOWN_PLAYER, row["name"].casefold(), row["playerKey"]))
    return rows


def _labels(players: dict[str, dict], matches: list[dict]) -> dict[str, str]:
    """Add match names to players who share a name, so unlinked records can be told apart."""
    names = Counter(player["name"] for player in players.values())
    labels = {}
    for key, player in players.items():
        where = ", ".join(match["name"] for match in matches if match["matchId"] in player["matchIds"])
        labels[key] = f"{player['name']} ({where})" if names[player["name"]] > 1 else player["name"]
    return labels


def analysis(entries: list[dict], aliases: dict, filters: dict, selection: dict | None = None) -> dict:
    selection = selection or select(entries, aliases, filters)
    player = selection["player"]
    matches = selection["matches"]
    versions = sorted({match["rubricVersion"] for match in matches})
    warnings = []
    if len(versions) > 1:
        warnings.append(f"These matches use different rubric versions: {', '.join(versions)}. "
                        "Grades and club measures may not compare.")
    for name in selection["ambiguous"]:
        warnings.append(f"{name} is left out because both of its teams have the chosen name.")
    paths = [path for path in selection["court"] if not player or path["playerKey"] == player]
    court_counts = {}
    for skill in COURT_SKILLS:
        of_skill = [path for path in paths if path["skill"] == skill]
        mapped = sum(1 for path in of_skill if path["origin"] and path["end"])
        court_counts[skill] = {"mapped": mapped, "unmapped": len(of_skill) - mapped}
    team_totals = _totals(selection, "")
    everyone = select(entries, aliases, {"team": selection["team"]})
    all_players = _labels(everyone["players"], everyone["matches"]) if selection["team"] else {}
    rows = player_rows(selection)
    for row in rows:
        row["label"] = all_players.get(row["playerKey"], row["name"])
    return {
        "teams": team_options(entries),
        "tournaments": sorted({entry.get("tournament") for entry in entries}, key=str.casefold),
        "opponents": [{"key": key, "name": name} for key, name in
                      sorted(selection["opponents"].items(), key=lambda item: item[0])],
        "playerOptions": [{"key": key, "name": name} for key, name in
                          sorted(all_players.items(), key=lambda item: (item[1].casefold(), item[0]))],
        "entries": [{"matchKey": entry["matchKey"], "name": entry["project"]["name"],
                     "playedAt": parse_date(entry.get("playedAt"))} for entry in entries],
        "matches": [{key: value for key, value in match.items() if key != "playerKeys"} for match in matches],
        "counts": {"matches": len(matches), "sets": sum(match["sets"] for match in matches),
                   "rallies": sum(match["rallies"] for match in matches),
                   "unknownDates": selection["unknownDates"]},
        "rubricVersions": versions,
        "warnings": warnings,
        "team": measures(TEAM_MEASURES, _combined(team_totals)) if selection["team"] else None,
        "players": rows,
        "matchRows": match_rows(selection, player) if selection["team"] else [],
        "court": {"paths": paths, "counts": court_counts},
    }


def contributing_plays(entries: list[dict], aliases: dict, filters: dict, measure: str, of: str) -> dict | None:
    """List the matches and rallies behind one total. Return None for an unknown measure."""
    specs = PLAYER_MEASURES if of else TEAM_MEASURES
    spec = next((item for item in specs if item[0] == measure), None)
    if spec is None:
        return None
    selection = select(entries, aliases, filters)
    involved = [name for name, _sign in (*spec[3], *(spec[4] or ()))]
    found: dict[str, list[dict]] = {}
    for rally in selection["rallies"]:
        counts = rally["players"].get(of) if of else rally["team"]
        if not counts or not any(counts[name] for name in involved):
            continue
        value = _measure(spec, counts)
        found.setdefault(rally["matchId"], []).append(
            {key: rally[key] for key in ("setId", "setName", "number", "rallyId")}
            | {"numerator": value["numerator"], "denominator": value["denominator"]})
    return {"key": spec[0], "label": spec[1],
            "matches": [{"matchId": match["matchId"], "matchKey": match["matchKey"], "name": match["name"],
                         "sourceName": match["sourceName"], "playedAt": match["playedAt"],
                         "needsBackup": True, "rallies": found[match["matchId"]]}
                        for match in selection["matches"] if match["matchId"] in found]}
