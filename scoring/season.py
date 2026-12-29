"""Season summaries built from reviewed match projects."""

from __future__ import annotations

from collections import defaultdict
import hashlib
import json

from scoring.match_stats import DEFAULT_RUBRIC, match_stats
from scoring.rotations import walk_set


def project_digest(project: dict) -> str:
    """Hash the project content without its mutable storage revision."""
    clean = dict(project)
    clean.pop("revision", None)
    encoded = json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def player_key(side: str, player: dict, match_id: str) -> str:
    identity = player.get("identityId")
    if isinstance(identity, str) and identity.strip():
        return f"identity:{identity.strip().casefold()}"
    # Names and jersey numbers can collide. Keep unlinked players separate until
    # a reviewer gives them a shared identityId or an explicit alias.
    return f"match:{match_id}:{side}:{player['id']}"


def roster_key(entry: dict, side: str, player: dict, aliases: dict) -> str:
    """Apply the saved aliases to one roster player of one season match."""
    return aliases.get(f"{entry['matchKey']}:{side}:{player['id']}",
                       aliases.get(f"{side}:{player['id']}", player_key(side, player, entry["id"])))


def rubric_version(project: dict) -> str:
    value = project.get("rubricVersion")
    return value if isinstance(value, str) and value else DEFAULT_RUBRIC


def season_report(entries: list[dict], aliases: dict[str, str] | None = None) -> dict:
    """Aggregate scores and verified stats across registered match snapshots."""
    aliases = aliases or {}
    players: dict[str, dict] = {}
    matches = []
    totals = {"homeWins": 0, "awayWins": 0, "sets": 0, "homePoints": 0, "awayPoints": 0}
    for entry in sorted(entries, key=lambda item: (item.get("playedAt") or "", item["id"])):
        project = entry["project"]
        team_names = {side: project[side]["name"] for side in ("home", "away")}
        match = {"id": entry["id"], "matchKey": entry["matchKey"], "sourceName": entry.get("sourceName"),
                 "name": project["name"], "playedAt": entry.get("playedAt"), "sets": [],
                 "stats": {"players": [], "teams": []}, "complete": True}
        stats = match_stats(project)
        aggregate_teams = {side: defaultdict(int) for side in ("home", "away")}
        for side in ("home", "away"):
            for p in project[side].get("players", []):
                key = roster_key(entry, side, p, aliases)
                row = players.setdefault(key, {"playerKey": key, "name": p["name"], "team": team_names[side], "matches": 0,
                                                "stats": defaultdict(int), "identitySources": []})
                row["identitySources"].append({"matchId": entry["id"], "side": side, "playerId": p["id"]})
        for line in stats["players"]:
            side = line["team"]
            found = next((p for p in project[side].get("players", []) if p["id"] == line["playerId"]), None)
            if line["playerId"] is None:
                key = f"match:{entry['id']}:{side}:unknown"
            else:
                key = roster_key(entry, side, found, aliases) if found else aliases.get(
                    f"{entry['matchKey']}:{side}:{line['playerId']}", aliases.get(f"{side}:{line['playerId']}", f"match:{entry['id']}:{side}:unknown"))
            row = players.setdefault(key, {"playerKey": key, "name": found["name"] if found else "Unknown", "team": team_names[side], "matches": 0,
                                           "stats": defaultdict(int), "identitySources": []})
            for stat in ("attackAttempts", "attackKills", "attackErrors", "serveAces", "digs", "setAssists", "blockSolos", "blockAssists", "blockShares", "receptionGraded", "receptionPositive"):
                row["stats"][stat] += line.get(stat, 0) or 0
            row["matches"] += 1
            for stat in ("attackAttempts", "attackKills", "attackErrors", "serveAces", "digs", "setAssists", "blockSolos", "blockAssists", "blockShares", "receptionGraded", "receptionPositive"):
                aggregate_teams[side][stat] += line.get(stat, 0) or 0
        for set_obj in project.get("sets", []):
            walked = walk_set(set_obj, project)
            hs, aw = int(walked.get("homeScore", 0)), int(walked.get("awayScore", 0))
            complete = bool(set_obj.get("complete")) and not walked.get("conflicts")
            match["complete"] = match["complete"] and complete
            match["sets"].append({"setId": set_obj["id"], "name": set_obj["name"], "homeScore": hs, "awayScore": aw,
                                  "complete": complete, "conflicts": walked.get("conflicts", [])})
            if complete:
                totals["sets"] += 1
                totals["homePoints"] += hs
                totals["awayPoints"] += aw
                if hs > aw: totals["homeWins"] += 1
                elif aw > hs: totals["awayWins"] += 1
        match["stats"]["teams"] = [{"team": side, **dict(aggregate_teams[side])} for side in ("home", "away")]
        match["stats"]["players"] = stats["players"]
        matches.append(match)
    player_rows = []
    for row in players.values():
        values = dict(row["stats"])
        attempts = values.get("attackAttempts", 0)
        values["hittingPct"] = (values.get("attackKills", 0) - values.get("attackErrors", 0)) / attempts if attempts else None
        player_rows.append({**row, "stats": values})
    player_rows.sort(key=lambda row: (row["team"].casefold(), row["name"].casefold(), row["playerKey"]))
    return {"matches": matches, "players": player_rows, "totals": totals, "matchCount": len(matches),
            "rubricVersions": sorted({rubric_version(entry["project"]) for entry in entries})}
