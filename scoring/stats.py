"""Verified player totals from confirmed contacts.

Outcomes count only when a reviewer stored them. A lone serve tag cannot earn
an inferred ace. Unconfirmed rallies and replay rallies stay out of the totals.
The errors column counts attack errors only, so hitting percentage stays valid.
Unknown credited contacts roll into a null player row for that team.
"""

from __future__ import annotations

from scoring.match_stats import terminal_point

STAT_KEYS = ("attacks", "kills", "errors", "digs", "aces", "pointsConceded")


def _blank(team: str, player_id: str | None) -> dict:
    row = {"team": team, "playerId": player_id}
    for key in STAT_KEYS:
        row[key] = 0
    return row


def verified_stats(project: dict, set_id: str | None = None) -> list[dict]:
    rows: dict[tuple[str, str | None], dict] = {}
    unknown_teams: set[str] = set()
    for team in ("home", "away"):
        for player in project.get(team, {}).get("players") or []:
            rows[(team, player["id"])] = _blank(team, player["id"])

    for set_obj in project.get("sets") or []:
        if set_id is not None and set_obj.get("id") != set_id:
            continue
        for rally in set_obj.get("rallies") or []:
            if not rally.get("confirmed"):
                continue
            winner = rally.get("winner")
            if winner == "replay":
                continue
            fault = None
            if winner in ("home", "away"):
                _, fault = terminal_point(rally, "away" if winner == "home" else "home")
            for contact in rally.get("contacts") or []:
                team = contact.get("team")
                if team not in ("home", "away"):
                    continue
                player_id = contact.get("playerId")
                if player_id is None:
                    unknown_teams.add(team)
                key = (team, player_id)
                if key not in rows:
                    rows[key] = _blank(team, player_id)
                line = rows[key]
                skill = contact.get("skill")
                outcome = (contact.get("outcome") or "").lower()
                if skill == "attack":
                    line["attacks"] += 1
                    if outcome == "kill":
                        line["kills"] += 1
                    elif outcome == "error":
                        line["errors"] += 1
                elif skill == "serve" and outcome == "ace":
                    line["aces"] += 1
                elif skill == "dig" and outcome in ("dig", "play", ""):
                    line["digs"] += 1
                if contact is fault:
                    line["pointsConceded"] += 1

    for team in unknown_teams:
        rows.setdefault((team, None), _blank(team, None))

    order = []
    for team in ("home", "away"):
        for player in project.get(team, {}).get("players") or []:
            order.append(rows[(team, player["id"])])
        if (team, None) in rows:
            order.append(rows[(team, None)])
    extras = [row for key, row in rows.items() if row not in order]
    extras.sort(key=lambda row: (row["team"], row["playerId"] or ""))
    return order + extras


def team_points_conceded(set_obj: dict) -> dict[str, int]:
    """Count each confirmed opposing win once. Replays do not concede a point."""
    home = 0
    away = 0
    for rally in set_obj.get("rallies") or []:
        if not rally.get("confirmed"):
            continue
        winner = rally.get("winner")
        if winner == "home":
            away += 1
        elif winner == "away":
            home += 1
    return {"home": home, "away": away}
