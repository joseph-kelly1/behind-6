# Provider tools

Provider routes are installed with `register_provider_routes(app, resolve_store, require_access)` from `server.providers`. The application can opt in without putting provider code in its request handlers.

The current adapter is local simulation. It does not make network calls, use credentials, send film, or incur a real charge. It reads only selected set and rally fields from the resolved project. Its receipt records a 30 cent reservation and a 12 cent simulated charge.

## Permission and budget flow

Provider use is unavailable in local mode. A signed in club administrator must enable external tools, enable each tool separately, enable the data types separately, set nonzero integer cent limits, and grant an active club coach one tool, data types and a maximum spend. Coaches cannot make or change grants. Revoking a grant or a data permission prevents dispatch. Settings and grants are checked again in the transaction that reserves funds.

The server derives the account from the resolved club Store path. Callers cannot supply club, match, tournament, month or budget keys. The project currently has no stable match or tournament entity. Until that model exists, all sets in one project share the `active-project` match limit and tournament limit. Monthly usage is scoped to that same club project database and the server month.

A 30 cent maximum is reserved against all three limits inside one SQLite `BEGIN IMMEDIATE` transaction before the adapter runs. If any limit cannot cover the reservation, the request returns a conflict. The simulated adapter settles at 12 cents and releases the rest. An unresolved timeout keeps its full reservation. Turning off a tool cancels its unsent reservations and releases them. Settlement updates only a still-reserved request, so cancellation cannot be overwritten by a late result.

## Routes

| Method and path | Access | Purpose |
| --- | --- | --- |
| `GET /api/providers/settings` | Coach or admin | Return settings, grants and sanitized receipts. |
| `PUT /api/providers/settings` | Admin | Set global enablement, per-tool switches, independent data permissions and integer-cent limits. |
| `PUT /api/providers/grants` | Admin | Grant an active coach a tool, its allowed data types and maximum cents. |
| `DELETE /api/providers/grants/{memberId}/{tool}` | Admin | Revoke a coach grant. |
| `POST /api/providers/check` | Coach or admin | Run one check on a project set and optional rally. |
| `GET /api/providers/receipts` | Coach or admin | Read club project receipts. |
| `DELETE /api/providers/requests/{requestId}` | Requesting coach | Cancel an unsent reservation. |

A check body has `tool`, `setId`, and optional `rallyId`. It accepts no budget identity or arbitrary provider prompt. Supported tools are `summary`, `ambiguous_action_review`, and `jersey_review`. The adapter reports aggregate counts and IDs from the project. It does not transmit player names or media content.

## Limits

The app currently stores one project per club Store. The project does not model multiple matches or tournaments, so their limits share the active project identity. The synchronous simulated adapter has no background worker. Timeout and cancellation accounting are supported in the accounting layer, while a future real adapter will need an asynchronous dispatch boundary and provider-specific pricing bounds before any external requests are enabled.
