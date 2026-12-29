"""Season CSV: one row per player and one table per team measure."""

from __future__ import annotations

import csv
import io

from server.transfer_csv import csv_safe


def build_season_csv(report: dict, filters: dict) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")

    def row(*values) -> None:
        writer.writerow([csv_safe(value) for value in values])

    row("recordType", "field", "value")
    for key, value in filters.items():
        row("filter", key, value)
    for key, value in report["counts"].items():
        row("count", key, value)
    for warning in report["warnings"]:
        row("warning", "", warning)
    row()
    row("match", "date", "ourSide", "opponent", "rubricVersion")
    for match in report["matches"]:
        row(match["name"], match["playedAt"] or "unknown", match["side"],
            match["opponent"] or "unknown", match["rubricVersion"])
    row()

    players = report["players"]
    if players:
        header = ["playerName", "playerNumber", "matches", "record"]
        for item in players[0]["measures"]:
            if item["denominator"] is None:
                header.append(item["label"])
            else:
                header += [item["label"], f"{item['label']} numerator", f"{item['label']} denominator"]
        row(*header)
        for player in players:
            values = [player["name"], player["number"], player["matches"], player["label"]]
            for item in player["measures"]:
                if item["denominator"] is None:
                    values.append(item["numerator"])
                else:
                    values += [item["display"], item["numerator"], item["denominator"]]
            row(*values)
        row()

    # The team tables always cover the team, also when a player filter is set.
    for index, total in enumerate(report["team"]):
        row("teamMeasure", total["label"])
        row("match", "date", "opponent", "numerator", "denominator", "value")
        for match in report["teamMatchRows"]:
            item = match["measures"][index]
            row(match["name"], match["playedAt"] or "unknown", match["opponent"] or "unknown",
                item["numerator"], item["denominator"], item["display"])
        row("Total", "", "", total["numerator"], total["denominator"], total["display"])
        row()
    return buffer.getvalue()
