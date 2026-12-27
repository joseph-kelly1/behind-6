"""Regenerate fictional season JSON fixtures from the checked in sample builder."""

import json
from pathlib import Path

from fixtures.sample import sample_project

root = Path(__file__).parent
for filename, name, seed in (
    ("tournament-match-a.json", "North Shore Invitational match one", "a"),
    ("tournament-match-b.json", "North Shore Invitational match two", "b"),
):
    project = sample_project()
    project["name"] = name
    project["revision"] = 1
    project["home"]["name"] = "North Shore"
    project["away"]["name"] = "Pine Ridge"
    # Keep familiar identities explicit. Roster IDs can repeat across teams.
    old_home = project["home"]["players"][0]["id"]
    old_away = project["away"]["players"][0]["id"]
    shared_id = f"{seed}-same-id"
    project["home"]["players"][0]["id"] = shared_id
    project["away"]["players"][0]["id"] = shared_id
    for set_obj in project["sets"]:
        set_obj["homeLineup"][0] = shared_id
        set_obj["awayLineup"][0] = shared_id
        for rally in set_obj["rallies"]:
            for contact in rally["contacts"]:
                if contact["team"] == "home" and contact["playerId"] == old_home:
                    contact["playerId"] = shared_id
                elif contact["team"] == "away" and contact["playerId"] == old_away:
                    contact["playerId"] = shared_id
    for set_obj in project["sets"]:
        set_obj["complete"] = set_obj["id"] == "set-1"
    (root / filename).write_text(json.dumps(project, indent=2) + "\n", encoding="utf-8")
