"""Write expected.json from the Python scorer.

Run from the repository root after a scoring change, then check the difference by hand:
  python -m fixtures.parity.generate
"""

from __future__ import annotations

import json
from pathlib import Path

from scoring.match_stats import match_stats
from scoring.rotations import walk_set
from scoring.rules import rule_warnings
from scoring.stats import team_points_conceded, verified_stats

HERE = Path(__file__).resolve().parent
QUERIES = (
    {},
    {"rotationTeam": "away", "rotation": 2},
    {"setId": "s1", "rotationTeam": "home", "rotation": 1},
    {"rotationTeam": "home", "rotation": 5},
)


def sparse(row: dict) -> dict:
    """Drop empty values to keep the file readable. The web test applies the same rule."""
    return {key: value for key, value in row.items() if value not in (None, [], "0.000") and (value != 0 or value is False)}


def _slice(part: dict) -> dict:
    return {"players": [sparse(row) for row in part["players"]], "teams": [sparse(row) for row in part["teams"]]}


def expected(project: dict) -> dict:
    stats = []
    for query in QUERIES:
        result = match_stats(project, query.get("setId"), query.get("rotationTeam", "home"), query.get("rotation"))
        item = {key: result[key] for key in ("partial", "rubricVersion", "rotationTeam", "rotation")}
        item.update(_slice(result))
        if not query:
            item["rotationRows"] = [{"rotation": row["rotation"], **_slice(row)} for row in result["rotationRows"]]
            keys = (list(result["players"][0]), list(result["teams"][0]))
        stats.append({"query": query, "result": item})
    return {
        "name": project["name"],
        "walks": [walk_set(set_obj, project) for set_obj in project["sets"]],
        "playerKeys": keys[0],
        "teamKeys": keys[1],
        "stats": stats,
        "verified": verified_stats(project),
        "teamPointsConceded": {set_obj["id"]: team_points_conceded(set_obj) for set_obj in project["sets"]},
        "warnings": rule_warnings(project),
    }


def build() -> list[dict]:
    projects = json.loads((HERE / "projects.json").read_text())
    return [expected(project) for project in projects]


if __name__ == "__main__":
    (HERE / "expected.json").write_text(json.dumps(build(), separators=(",", ":")).replace('},{', '},\n{') + "\n")
