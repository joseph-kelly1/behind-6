# Season workflow

The season view stores reviewed match projects in the club database. It does not copy or change the active project. It drops video IDs from imported snapshots, so a tournament bundle contains scores and reviewed contacts but no footage.

## Import matches

1. Open Season. Enter a tournament name, then choose the two [sample project files](#sample-projects) under "Project JSON files".
2. Choose "Import matches". Check that the report lists two matches. Repeat the import with the same files and tournament. Both matches should stay unchanged.
3. Choose "All tournaments" to see the season totals. A partial match still shows its score. Only complete sets contribute to the point totals above the table. Player totals use confirmed plays.
4. Choose "Export season bundle" before handing the season to another officer. Restoring a bundle replaces every tournament in the destination season. Keep a separate [match backup with media](OFFICER.md#handoff-to-the-next-officer) for playback.

The file picker identifies projects by their contents. A changed file can create another match. To update an existing match through the API, supply the same `matchKey` on every import. The "Include saved current project" checkbox updates a single `current-project` entry. Save the active match first. The server also uses that entry when an imported file matches the saved project.

Imported projects never replace the active project or copy media. A club member with edit access can import matches. A club's season data lives in the same per-club SQLite database as its project.

## Team and player measures

Open "Team and player measures" and choose "Our team". The season view does not guess which team is yours. It matches team names after ignoring case and extra spaces, lists the spellings it counted as one team, and lists every included match with the side you played. A match where both teams have the chosen name is left out with a warning.

Filters combine: tournament, opponent, date range, player and set status. The counts under the filters describe the current selection.

- "All sets" counts confirmed plays from every set, including incomplete sets. This matches the player totals in the report below. "Complete sets only" counts sets that are marked complete and have no scoring conflicts.
- Only confirmed rallies with a winner count. Replays and unconfirmed rallies add nothing.
- A date filter leaves out matches with an unknown date and says how many. An officer with edit access can set each date under "Match dates".
- A blank opponent name shows as unknown.
- The player filter narrows the player table, the match by match table, the court map and the CSV player rows. Team measures still cover every selected match.

Each rate divides the summed numerator by the summed denominator across matches. It is never an average of match or player rates. An empty denominator shows as "Not available". The counts come from the same counters as the [match statistics](../scoring/match_stats.md). The team's reviewed dig rate is successful digs on assigned opportunities divided by those opportunities. A player's reviewed dig rate is all their successful digs divided by their assigned opportunities, as in the match report, so it can exceed 1 when digs were not marked as opportunities.

If the selected matches use different rubric versions, the report says so.

"Show" and the player table cells list the matches and rally IDs behind a total. The season bundle has no film. Open the [match backup](OFFICER.md#handoff-to-the-next-officer) of a listed match to play its rallies.

The court map draws confirmed attacks and serves with our team on the left in every match. A path is mapped when it has both a start and an end. The rest are counted as unmapped. An attack that touched a block and has no other end ends at the block. A path with an estimated point is dashed.

"Download season CSV" needs export access and a chosen team. It holds the filters, the included matches, one row per player and one table per team measure. Cells that a spreadsheet would read as formulas start with an apostrophe.

## Player identity

The server keeps players separate by default. A shared name or jersey number does not prove that two records represent the same person. Open "Link player records", check the match and team, choose the matching player and save the links. To undo a link, choose "Keep separate" and save again.

For imports through the API, set `identityId` to a stable club player ID on reviewed project rosters or send an explicit alias. Alias keys use `matchKey:side:playerId`, such as `game-a:home:h2`. Use a shared player ID as the value to merge records, or `null` to remove an alias.

Unknown contacts remain in the unknown player row for their team. The report does not assign them to a named player. Home and away records remain separate even when both rosters use the same local player ID.

## API

`GET /api/season` returns tournament groups and the season report.

`GET /api/season/analysis` returns the filtered measures. The query parameters are `team`, `tournament`, `opponent` (`?unknown` for a blank name), `dateFrom`, `dateTo` (both `YYYY-MM-DD`), `player` and `sets` (`all` or `complete`). Without `team` it returns the filter choices and no measures.

`GET /api/season/plays` takes the same parameters plus `measure` and, for a player total, `of` with the player key.

`GET /api/season/export.csv` takes the same parameters and requires export access.

`POST /api/season/date` accepts `{"matchKey": "game-a", "playedAt": "2026-11-07"}` and requires edit access. A null `playedAt` clears the date. The date is stored in the existing `playedAt` field of the season entry, so the bundle format stays at version 1.

`POST /api/season/import` accepts this JSON body:

```json
{
  "tournament": "North Shore Invitational",
  "imports": [
    {
      "matchKey": "game-a",
      "sourceName": "match-a.json",
      "project": {}
    }
  ],
  "updateCurrentProject": false,
  "playerAliases": {
    "game-a:home:h2": "club-player-17"
  }
}
```

The `project` value must contain a full valid project. The response lists imported, updated and skipped match keys, then returns the updated tournament groups and report.

`POST /api/season/export` returns a `behind6-season` JSON bundle. `POST /api/season/restore` accepts that bundle and replaces the season registry. Restore requires admin access. It validates all entries and builds the report before saving anything.

## Sample projects

`fixtures/season/tournament-match-a.json` and `fixtures/season/tournament-match-b.json` are fictional North Shore Invitational matches. Regenerate them with:

```sh
PYTHONPATH=. python3 fixtures/season/build_samples.py
```

They include the same local ID on opposite teams, incomplete sets, confirmed scores and reviewed contacts. They contain no video IDs.
