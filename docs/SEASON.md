# Season workflow

The season view stores reviewed match projects in the club database. It does not copy or change the active project. It drops video IDs from imported snapshots, so a tournament bundle contains scores and reviewed contacts but no footage.

## Import matches

Choose a tournament name and select one or more project JSON files. Each file must pass the same project validation as a saved match. The import records only confirmed plays in the verified stat totals. Incomplete sets still show their current score and carry an incomplete label.

The server identifies a match by its supplied `matchKey`. If the caller leaves it out, the server uses a stable hash of the project. Reimporting the same match updates its stored snapshot. An unchanged reimport is skipped. The active project can be included with `updateCurrentProject`; the server keeps one `current-project` entry and replaces it on later updates.

Imported projects never replace the active project or copy media. A club member with edit access can import matches. A club's season data lives in the same per-club SQLite database as its project.

## Player identity

The server keeps players separate by default. A shared name or jersey number does not prove that two records represent the same person. Set `identityId` to a stable club player ID on reviewed project rosters, or send an explicit alias when importing. Alias keys use `matchKey:side:playerId`, such as `game-a:home:h2`. Alias values are the canonical player IDs. The report merges only records that share an explicit identity.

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
