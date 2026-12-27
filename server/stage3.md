# Behind 6 Stage 3 contract

This file is the shared Stage 3 contract for the club pilot. Stage 1 in `server/contract.md` and Stage 2 in `server/stage2.md` still apply. Substitution tracking and libero tracking stay out of scope. Rotation reports stay available.

The club backend worker owns `server/main.py`, `server/store.py`, `server/stage3.md`, and the new auth, club and policy modules with their tests. The transfer worker owns `server/transfer.py` and backup or CSV routes. The web worker owns `web/`. Do not change `e2e/` from this contract.

## Modes

The default process is local single user mode. It listens on loopback, opens the existing sample with no signup, and keeps the Stage 1 and Stage 2 routes working without cookies.

Protected club mode is off until a local owner completes setup. After that, every `/api` route except the public list below requires a valid session. There is no global bypass, no environment switch that restores anonymous access, and no trust in a role sent by the client.

`GET /api/session` always works and returns:

```
{
  mode: "local" | "club",
  user: null | { id, name, role },
  club: null | { id, name },
  owner: boolean,
  policy: {
    ballDetection: boolean,
    rallySuggestions: boolean,
    playerUpload: boolean,
    playerExport: boolean
  }
}
```

In local mode, `user` and `club` are null, `owner` is true, and every policy flag is true. Local callers keep full rights.

In club mode with no valid session, `user` and `club` are null, `owner` is false, and every policy flag is false.

`role` is `"admin"`, `"coach"` or `"player"`. The server reads the role from membership. It ignores any role in a request body or header.

## Public routes

These routes stay reachable without a session:

- `GET /api/session`
- `POST /api/club/setup`
- `POST /api/login`
- `POST /api/logout`
- `GET /api/clubs`
- static UI files that are not under `/api`

Every other `/api` route, including video, reel, history, report and download URLs, requires a live membership in club mode. The server rechecks revocation on each request.

## Setup, login and clubs

`POST /api/club/setup` is allowed only while the server is still in local mode. Body:

```
{ clubName: string, name: string, password: string }
```

On success the server:

1. Creates the first club and an owner admin with that name and password.
2. Moves the current local project, media, reels, uploads and history into that club's isolated store. The existing sample and any saved edits stay intact.
3. Switches the process to club mode.
4. Sets the session cookie and returns the same shape as `GET /api/session`.

A second setup call returns HTTP 409. Password must be at least 8 characters. Names and club names must be nonempty.

`GET /api/clubs` returns `{ clubs: [{ id, name }] }` for the login screen. It does not return members or projects.

`POST /api/login` body `{ clubId, name, password }` sets the session cookie and returns the session shape. A wrong club, name or password returns HTTP 401. A revoked member cannot log in.

`POST /api/logout` clears the session cookie and returns `{ ok: true }`.

`POST /api/clubs` requires an admin session. Body:

```
{ clubName: string, name: string, password: string }
```

It creates a new isolated club with its own owner admin, empty of the caller's project. The new club store seeds a fresh sample. The caller's session stays on the current club. Response: `{ id, name }`.

Each club has its own directory with its own SQLite project, videos, reports, history, reels and later backups. A session is bound to one club. A member of club A cannot read club B film, reports, history, reels or project, even with a guessed id.

## Sessions and writes

Passwords are stored with a memory hard hash. The server never returns a password or hash.

Sessions are opaque random tokens stored on the server. The browser receives the token only in an HttpOnly cookie named `behind6_session` with `Path=/` and `SameSite=Lax`. The cookie is not readable from JavaScript.

Mutating requests (`POST`, `PUT`, `PATCH`, `DELETE`) must be same origin. If the `Origin` or `Referer` header is present, it must match the request host. A mismatch returns HTTP 403. Browser `fetch` calls send `Origin`. Existing local tests that omit the header still work.

On every club request the server loads the session, confirms the member still belongs to that club, and rejects a revoked or missing member with HTTP 401.

## Members, ownership and policy

`GET /api/members` requires a logged in member. Response:

```
{ members: [{ id, name, role, owner, revoked }] }
```

Password hashes are omitted.

`POST /api/members` requires admin. Body `{ name, password, role }` with `role` one of `admin`, `coach`, `player`. Response is the new member object.

`PATCH /api/members/{id}` requires admin. Body may include `name`, `role`, `password` and `revoked`. The current owner cannot be revoked or demoted. Transfer ownership first. Revoking a member ends that member's access on the next request, including downloads.

`POST /api/club/transfer` requires the current owner. Body `{ memberId }`. The target must be an active member of the same club. The target becomes owner and admin. The previous owner stays an admin and loses the owner flag.

`PATCH /api/policy` requires admin. Body may include any of `ballDetection`, `rallySuggestions`, `playerUpload`, `playerExport` as booleans. Response is the policy object. New clubs start with ball detection and rally suggestions on, and player upload and player export off.

## Roles

Admin manages members, roles, revocation, ownership transfer and analysis settings. Admin can also do every coach action.

Coach can read, edit, review, upload, export, save project history and use bulk `PUT /api/project`.

Player can read permitted film, reports, project and history. Player may submit correction suggestions and save private playlists. Player cannot overwrite the project. Player upload is allowed only when `playerUpload` is true. Player export is allowed only when `playerExport` is true.

Local mode treats the caller as having every right.

## Analysis switches

Ball detection and rally suggestions are independent server switches. Manual review stays available when both are off. There is no external processing and no paid service in this stage.

`POST /api/suggestions` without a file runs local ball detection and then rally grouping. The server rejects that call with HTTP 403 when `ballDetection` is false or `rallySuggestions` is false.

`POST /api/suggestions` with a `manifest.json` or `ball.csv` file imports suggested intervals and does not run the detector. The server rejects that call with HTTP 403 when `rallySuggestions` is false. `ballDetection` may be off.

`PUT /api/project`, reports, film playback, calibration and manual reel cuts stay available when both switches are off, subject to role.

## Project, history and conflicts

`GET /api/project` and `PUT /api/project` keep the Stage 2 shapes. `PUT` still requires the current `revision`, still increments it by one, and still returns HTTP 409 with `{ detail, revision }` on a stale write. Coaches and admins use that PUT for bulk UI actions. Players receive HTTP 403 on PUT.

`GET /api/history` and `GET /api/history/{revision}` stay as in Stage 2 and are readable by any member of the club. Restore still goes through `PUT /api/project`.

## Playlists

Playlists are private to the member who saved them. They do not change the project.

`GET /api/playlists` returns `{ playlists: [{ id, name, videoId, intervals, before, after, createdAt }] }` for the current member only.

`POST /api/playlists` body `{ name, videoId, intervals: [{ id, start, end }], before, after }` saves a private playlist and returns that object. Any logged in member may save one.

`GET /api/playlists/{id}` returns one playlist owned by the current member. Another member's playlist returns HTTP 404.

`DELETE /api/playlists/{id}` deletes a playlist owned by the current member.

## Correction suggestions

`POST /api/corrections` body `{ rallyId, note, patch? }` lets a player, coach or admin submit a suggestion. `note` is required. `patch` is an optional object the reviewer may later apply by editing the project. Response:

```
{ id, rallyId, note, patch, status, authorId, authorName, createdAt }
```

`status` starts as `"open"`.

`GET /api/corrections` returns `{ corrections: [...] }`. A player sees only their own rows. A coach or admin sees every row for the club.

`PATCH /api/corrections/{id}` requires coach or admin. Body `{ status: "accepted" | "rejected" }`. Accepting a suggestion does not rewrite the project. The reviewer still saves the actual edit through `PUT /api/project`.

## Transfer integration

When `server/transfer.py` is ready it must export:

```
register_transfer_routes(app, resolve_store, require_access)
```

`create_app` imports that function and calls it when the module exists.

`resolve_store(request)` returns the authenticated club `Store`, or the local `Store` in local mode. It raises HTTP 401 when club mode has no valid session.

`require_access(request, action)` raises `HTTPException` on denial. Supported actions for the transfer worker:

- `"export"` for CSV and other report downloads. Admin and coach pass. A player passes only when `playerExport` is true.
- `"admin"` for full backup and restore. Only admin passes. Local mode passes.

Team membership, password hashes, sessions and policy live outside the project backup. Restore replaces project events, history and media for that club. It must leave membership, roles, ownership and policy unchanged.

## Existing local flow

Until setup runs, `GET /api/project`, video import, suggestions, reels, reports and history keep working with no cookie. The sample still seeds on a clean install. Restarting a local install keeps local mode. Restarting after setup keeps club mode, membership and isolated club stores.

## Checks the club backend will cover

- Two clubs cannot read each other's project, film or reports.
- Revoked members lose API access, including video downloads.
- Player, coach and admin rights match this contract.
- Ownership transfer moves the owner flag and keeps one owner.
- Policy switches block detection, suggestions, player upload and player export on the server.
- An existing local project survives first setup and a later restart.
- The old local flow still passes the Stage 1 and Stage 2 API tests before setup.
