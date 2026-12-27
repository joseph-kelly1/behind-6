# Provider tools

The Providers view runs a simulation on the club computer. It uses selected set and rally fields from the saved project. It makes no external requests, needs no credentials and incurs no real charges.

## Try a spending limit

1. Use a fresh test club with the sample match. In Team, add a coach.
2. As an admin, open Providers. Select "Enable simulated provider tools", "Match summary" and "Aggregate statistics". Leave image and clip permissions off.
3. Enter 50 cents for each of the three limits and save the settings. Grant the coach permission to run a match summary with aggregate statistics and a maximum of 50 cents per check.
4. Sign in as the coach. Open Providers and run a simulated check on Set 1. The server reserves 30 cents, records 12 cents of simulated use and releases the other 18 cents.
5. Run the same check on Set 2. The two receipts now total 24 cents. A third check needs a 30 cent reservation and should fail because only 26 cents remain.

The concurrency test in [test_providers.py](../server/test_providers.py) starts two 30 cent reservations against a fresh 50 cent cap. Only one can succeed before settlement.

## Permission and budget flow

Provider use is unavailable in local mode. Admins choose the tools, data permissions and spending limits. An active coach needs a grant for the selected tool and data. Coaches cannot make or change grants. The server checks settings and grants when it reserves funds and again before dispatch.

The server derives the account from the resolved club Store path. Callers cannot supply club, match, tournament, month or budget keys. The project currently has no stable match or tournament entity. Until that model exists, all sets in one project share the `active-project` match limit and tournament limit. Monthly usage is scoped to that same club project database and the server month.

The server reserves 30 cents against all three limits in one SQLite `BEGIN IMMEDIATE` transaction. If any limit cannot cover the reservation, the request returns a conflict. Turning off a tool cancels its unsent requests and releases their reservations. A request already in flight can still settle. An unresolved timeout holds the full reservation.

## Routes

| Method and path | Access | Purpose |
| --- | --- | --- |
| `GET /api/providers/settings` | Coach or admin | Return settings, grants and sanitized receipts. |
| `PUT /api/providers/settings` | Admin | Set global enablement, per-tool switches, independent data permissions and integer-cent limits. |
| `PUT /api/providers/grants` | Admin | Grant an active coach a tool, its allowed data types and maximum cents. |
| `DELETE /api/providers/grants/{memberId}/{tool}` | Admin | Revoke a coach grant. |
| `POST /api/providers/check` | Member with a coach grant and edit access | Run one check on a project set and optional rally. |
| `GET /api/providers/receipts` | Coach or admin | Read club project receipts. |
| `DELETE /api/providers/requests/{requestId}` | Requesting coach | Cancel an unsent reservation. |

A check body has `tool`, `setId`, and optional `rallyId`. It accepts no budget identity or arbitrary provider prompt. Supported tools are `summary`, `ambiguous_action_review`, and `jersey_review`. The adapter reports aggregate counts and IDs from the project. It does not transmit player names or media content.

## Limits

The app currently stores one project per club Store. The project does not model multiple matches or tournaments, so their limits share the active project identity. The synchronous simulated adapter has no background worker. Timeout and cancellation accounting are supported in the accounting layer, while a future real adapter will need an asynchronous dispatch boundary and provider-specific pricing bounds before any external requests are enabled.
