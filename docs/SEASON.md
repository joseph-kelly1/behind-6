# Season workflow

The season view stores reviewed match projects in the club database. It does not copy or change the active project. It drops video IDs from imported snapshots, so a tournament bundle contains scores and reviewed contacts but no footage.

## Import matches

1. Open Season. Enter a tournament name, then choose the two [sample project files](#sample-projects) under "Project JSON files".
2. Choose "Import matches". Check that the report lists two matches. Repeat the import with the same files and tournament. Both matches should stay unchanged.
3. Choose "All tournaments" to see the season totals. A partial match still shows its score. Only complete sets contribute to the point totals above the table. Player totals use confirmed plays.
4. Choose "Export season bundle" before handing the season to another officer. Restoring a bundle replaces every tournament in the destination season. Keep a separate [match backup with media](OFFICER.md#handoff-to-the-next-officer) for playback.

The file picker identifies projects by their contents. A changed file can create another match. To update an existing match through the API, supply the same `matchKey` on every import. The "Include saved current project" checkbox updates a single `current-project` entry. Save the active match first. The server also uses that entry when an imported file matches the saved project.

Imported projects never replace the active project or copy media. A club member with edit access can import matches. A club's season data lives in the same per-club SQLite database as its project.

## Player identity

The server keeps players separate by default. A shared name or jersey number does not prove that two records represent the same person. Open "Link player records", check the match and team, choose the matching player and save the links. To undo a link, choose "Keep separate" and save again.

For imports through the API, set `identityId` to a stable club player ID on reviewed project rosters or send an explicit alias. Alias keys use `matchKey:side:playerId`, such as `game-a:home:h2`. Use a shared player ID as the value to merge records, or `null` to remove an alias.

Unknown contacts remain in the unknown player row for their team. The report does not assign them to a named player. Home and away records remain separate even when both rosters use the same local player ID.

## API

`GET /api/season` returns tournament groups and the season report.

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
