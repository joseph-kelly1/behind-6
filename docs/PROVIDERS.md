# Provider tools

Provider checks default to a local simulation. An administrator can separately enable external OpenAI match summaries. The external path sends only anonymous rally and contact counts from the saved set. It never sends names, member IDs, set IDs, rally IDs or film.

## Try a simulation spending limit

1. Use a fresh test club with the sample match. In Team, add a coach.
2. As an admin, open Providers. Enable simulated provider tools, Match summary and Aggregate statistics. Leave image and clip permissions off.
3. Enter 50 cents for each limit and save. Grant the coach a match summary with aggregate statistics and a 50 cent maximum.
4. Sign in as the coach. Run a simulated check on Set 1. The server reserves 30 cents, records 12 cents of simulated use and releases the other 18 cents.
5. Run the same check on Set 2. The receipts total 24 cents. A third check needs a 30 cent reservation and fails because only 26 cents remain.

The concurrency test in [test_providers.py](../server/test_providers.py) starts two 30 cent reservations against a fresh 50 cent cap. Only one can succeed before settlement.

## External summary setup

An operator configures a server side key reference for each club. `BEHIND6_OPENAI_KEY_REFS` is a JSON object that maps club IDs to reference names. For each reference name, the operator sets `BEHIND6_SECRET_<REFERENCE>` to the API key. Reference names can contain letters, digits and underscores. The app resolves the secret in memory. It does not store the key or reference in the club database, browser bundle, receipt or log. For example, a deployment can map `club-123` to `league_openai` and set `BEHIND6_SECRET_league_openai` in its secret manager.

The adapter uses the fixed `https://api.openai.com/v1/responses` endpoint, model `gpt-6-luna`, Standard service tier, `reasoning.effort: none`, `store: false`, and a 160 token output cap. The input cap is 256 tokens. The one cent reservation uses the higher 30 minute cache write input price and the Standard output price, then rounds up. Actual settlement also charges all input at the cache write rate to cover cache writes. Missing usage, malformed responses, timeouts and uncertain provider outcomes leave the full reservation unresolved. The adapter does not retry or follow redirects.

An administrator must enable external summaries and separately grant a coach external summary permission. Existing simulation grants do not include that permission. The coach selects OpenAI and confirms the displayed model and maximum estimate before the server sends a request. The server checks the model, estimate, live club session, current settings, grant and budgets again before dispatch.

OpenAI documents the Responses endpoint and GPT-6 Luna pricing, including its $0.10 input, $0.01 cached input, $0.125 30 minute cache write and $0.50 output rates at [the GPT-6 Luna model page](https://developers.openai.com/api/docs/models/gpt-6-luna) and [the pricing page](https://developers.openai.com/api/docs/pricing).

## Permission and budget flow

Provider use is unavailable in local mode. Admins choose tools, data permissions and limits. An active coach needs a normal grant for the selected tool and data. External summaries also need the separate external summary grant. Coaches cannot make or change grants. The server checks settings and grants when it reserves funds and again before dispatch.

The server derives the account from the resolved club Store path. Callers cannot supply club, match, tournament, month or budget keys. The project does not model multiple matches or tournaments, so all sets in one project share the `active-project` match and tournament limits. Monthly usage is scoped to that club project database and the server month.

The simulation reserves 30 cents. An external summary reserves its one cent maximum. Each reservation applies against all three limits in one SQLite `BEGIN IMMEDIATE` transaction. If any limit cannot cover it, the request returns a conflict. Turning off a tool cancels its unsent requests and releases their reservations. Turning off external summaries also cancels unsent external reservations. A request already in flight can still settle. An unresolved timeout holds the full reservation.

## Routes

| Method and path | Access | Purpose |
| --- | --- | --- |
| `GET /api/providers/settings` | Coach or admin | Return settings, grants and sanitized receipts. |
| `PUT /api/providers/settings` | Admin | Set global enablement, per-tool switches, external summary enablement, data permissions and integer-cent limits. |
| `PUT /api/providers/grants` | Admin | Grant an active coach a tool, its data types, maximum cents and optional external summary permission. |
| `DELETE /api/providers/grants/{memberId}/{tool}` | Admin | Revoke a coach grant. |
| `POST /api/providers/check` | Member with a coach grant and edit access | Run one check on a project set and optional rally. |
| `GET /api/providers/receipts` | Coach or admin | Read club project receipts. |
| `DELETE /api/providers/requests/{requestId}` | Requesting coach | Cancel an unsent reservation. |

A check body has `tool`, `setId`, optional `rallyId` and optional `provider`. The default provider is `simulated`. External checks require the `openai` provider, `confirmedModel` and `confirmedMaxCents`. The body accepts no budget identity or arbitrary provider prompt. External checks support only `summary`.
