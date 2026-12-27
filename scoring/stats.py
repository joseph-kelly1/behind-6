"""Verified player totals from confirmed contacts.

Outcomes count only when a reviewer stored them. A lone serve tag cannot earn
an inferred ace. Unconfirmed rallies stay out of the totals.
"""

from __future__ import annotations

STAT_KEYS = ("attacks", "kills", "errors", "digs", "aces", "pointsConceded")


def _blank(team: str, player_id: str) -> dict:
    row = {"team": team, "playerId": player_id}
    for key in STAT_KEYS:
        row[key] = 0
    return row


def verified_stats(project: dict, set_id: str | None = None) -> list[dict]:
    rows: dict[tuple[str, str], dict] = {}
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
            for contact in rally.get("contacts") or []:
                player_id = contact.get("playerId")
                team = contact.get("team")
                if not player_id or team not in ("home", "away"):
                    continue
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
                elif skill == "serve":
                    if outcome == "ace":
                        line["aces"] += 1
                    elif outcome == "error":
                        line["errors"] += 1
                elif skill == "dig" and outcome in ("dig", "play", ""):
                    line["digs"] += 1
                elif outcome == "error":
                    line["errors"] += 1
                if (
                    winner in ("home", "away")
                    and winner != team
                    and outcome == "error"
                ):
                    line["pointsConceded"] += 1

    order = []
    for team in ("home", "away"):
        for player in project.get(team, {}).get("players") or []:
            order.append(rows[(team, player["id"])])
    extras = [row for key, row in rows.items() if row not in order]
    extras.sort(key=lambda row: (row["team"], row["playerId"]))
    return order + extras
