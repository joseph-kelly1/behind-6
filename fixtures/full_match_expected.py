"""Independent scorebook totals for the fictional full match.

These helpers count winners and stored contact outcomes. They do not import
match_stats.
"""

from __future__ import annotations

SET_SCORES = (
    {"id": "fm-set-1", "homeScore": 25, "awayScore": 21},
    {"id": "fm-set-2", "homeScore": 22, "awayScore": 25},
    {"id": "fm-set-3", "homeScore": 15, "awayScore": 13},
)

MATCH_SETS = {"home": 2, "away": 1}


def scorebook_scores(project: dict) -> list[dict]:
    rows = []
    for set_obj in project.get("sets") or []:
        home = 0
        away = 0
        for rally in set_obj.get("rallies") or []:
            if not rally.get("confirmed"):
                continue
            winner = rally.get("winner")
            if winner == "home":
                home += 1
            elif winner == "away":
                away += 1
        rows.append({"id": set_obj.get("id"), "homeScore": home, "awayScore": away})
    return rows


def verified_skill_counts(project: dict, set_id: str | None = None) -> dict:
    counts = {
        "home": _blank_counts(),
        "away": _blank_counts(),
        "players": {},
    }
    for set_obj in project.get("sets") or []:
        if set_id is not None and set_obj.get("id") != set_id:
            continue
        for rally in set_obj.get("rallies") or []:
            if not rally.get("confirmed") or rally.get("winner") not in ("home", "away"):
                continue
            winner = rally["winner"]
            counts[winner]["points"] += 1
            for contact in rally.get("contacts") or []:
                team = contact.get("team")
                if team not in ("home", "away"):
                    continue
                player_id = contact.get("playerId")
                skill = contact.get("skill")
                outcome = (contact.get("outcome") or "").lower()
                _add_skill(counts[team], skill, outcome, contact)
                key = (team, player_id)
                counts["players"].setdefault(key, _blank_counts())
                _add_skill(counts["players"][key], skill, outcome, contact)
    return counts


def _blank_counts() -> dict:
    return {
        "points": 0,
        "attacks": 0,
        "kills": 0,
        "attackErrors": 0,
        "serves": 0,
        "aces": 0,
        "serveErrors": 0,
        "receptions": 0,
        "sets": 0,
        "assists": 0,
        "digs": 0,
        "blocks": 0,
        "solos": 0,
        "blockAssists": 0,
    }


def _add_skill(row: dict, skill: str, outcome: str, contact: dict) -> None:
    if skill == "attack":
        row["attacks"] += 1
        if outcome == "kill":
            row["kills"] += 1
        elif outcome == "error":
            row["attackErrors"] += 1
    elif skill == "serve":
        row["serves"] += 1
        if outcome == "ace":
            row["aces"] += 1
        elif outcome == "error":
            row["serveErrors"] += 1
    elif skill == "reception":
        row["receptions"] += 1
    elif skill == "set":
        row["sets"] += 1
        if contact.get("assist") is True:
            row["assists"] += 1
    elif skill == "dig" and (outcome in ("dig", "play") or contact.get("controlled") is True):
        row["digs"] += 1
    elif skill == "block":
        row["blocks"] += 1
        if contact.get("blockCredit") == "solo":
            row["solos"] += 1
        elif contact.get("blockCredit") == "assist":
            row["blockAssists"] += 1
