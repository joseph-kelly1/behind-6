"""Score and rotation walk for one set.

Rows record the score, server and rotations before each rally. Only confirmed
home or away winners change the score. A receiving win is a side out and
rotates that team once. A replay leaves score and serve order unchanged.
"""

from __future__ import annotations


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


def walk_set(set_obj: dict) -> dict:
    home_score = 0
    away_score = 0
    home_rotation = int(set_obj.get("homeRotation") or 1)
    away_rotation = int(set_obj.get("awayRotation") or 1)
    server = set_obj.get("firstServer") or "home"
    rows = []

    for rally in set_obj.get("rallies") or []:
        rows.append(
            {
                "rallyId": rally["id"],
                "homeScore": home_score,
                "awayScore": away_score,
                "server": server,
                "homeRotation": home_rotation,
                "awayRotation": away_rotation,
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
    }
