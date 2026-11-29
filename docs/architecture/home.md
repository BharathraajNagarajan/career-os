# Home, app shell and design tokens

Spec references: 0A (Attention item), 7A.1 to 7A.3, NFR-04, 1.3 (INV-01, INV-02, INV-04, INV-14, INV-17, INV-18), 8, 11, 13.1, 14 item 10. ADR-018.

Home answers one question, "what deserves my attention now?", from deterministic queries. It is computed on read from existing tables: no new tables or columns, no stored Home state, no dismissal, no model call, and it writes nothing.

## Attention item contract

`app/home/contract.py`. Every module publishes typed items:

| Field | Values and meaning |
| --- | --- |
| `kind` | `action_due`, `interview_upcoming`, `review_pending`, `stage_changed`, `decision_needed`, `follow_up_due`, `inbound_interaction` |
| `urgency` | `now` (today or overdue), `soon` (rest of the next 7 local days), `later` |
| `title`, `subtitle` | One plain-text line each, written for scanning (names, "Company · Title"; never ids or enum codes) |
| `entity_ref` | `{type, id}`: `opportunity`, `application`, `contact`, `action`, `interaction`, `review_source` |
| `entity_version` | Optional `state_version` of the entity, so Complete can send its optimistic-concurrency check without another read |
| `primary_action` | Exactly one of `open`, `confirm`, `complete`, `decide` (no Re-evaluate or Reconnect yet) |
| `at` | Due or occurrence time, used for ordering |

`GET /api/v1/home?tz=<IANA name>` returns `generated_at` (database clock), `tz` and the five groups in a fixed order (Now, Pipeline, Decide, Review, Relationships). Each group has `items` (at most five), `total`, `counts` (pipeline stages, pending reviews by source) and `error_code`.

## Providers and the registry

A provider is `name`, `group`, `newest_first` and `collect(context) -> ProviderResult`. The context carries the user-scoped session, the user id and a `Window` computed from the injected "now" and the time zone. A result holds up to five ranked candidates, a total and optional counts. `app/home/registry.py` merges the candidates of all providers of a group, ranks them and keeps five.

Each owning module implements its provider in its own package and registers it in `app/home_registry.py` (the same pattern as the review handler registry), so Gmail and Evaluation add providers without changing Home. The router, service and registry import no model gateway, job queue or enqueue code; a test scans the sources for it.

| Provider (module) | Group | Selects | Order |
| --- | --- | --- | --- |
| `actions_due` (actions) | Now | Open actions that are not `follow_up` or `reply`, due before the end of today (overdue or today); `attend_interview` and `complete_assessment` are also included for the rest of the next 7 local days as `soon` (`interview_upcoming`). A snoozed action counts only once `snoozed_until` has passed. Done, dismissed, superseded and undated actions never appear | urgency, due time ascending |
| `pipeline` (applications) | Pipeline | Counts of non-terminal applications by stage (the stored Task 7 projection), plus the newest live stage-effect event of each application in the last 7 days. Voided events and voiding events are excluded; one item per application | newest first |
| `decisions` (opportunities) | Decide | Opportunities with status `new` (awaiting Apply, Save or Skip) whose own priority or company strategic priority is `high` | discovered time ascending, then priorities |
| `pending_review` (review) | Review | One item per source with pending ReviewItems (title carries the count only; never proposal text) | oldest pending first |
| `follow_ups_due` (actions) | Relationships | Open `follow_up` and `reply` actions due before the end of today | due time ascending |
| `inbound_interactions` (interactions) | Relationships | The latest inbound interaction per contact in the last 7 days | newest first |

Each entity appears once: an action is in Now or Relationships by kind, an application only in Pipeline, an opportunity only in Decide, and inbound interactions are one item per contact.

Ranking is deterministic (`rank_key`): urgency tier, then time, then opportunity priority, then company strategic priority, then the entity id as the final tie-break. Items with no linked opportunity count as normal priority.

## Time zones and "today"

The spec stores no time zone. `tz` is an optional query parameter (an IANA name the browser sends, validated with `zoneinfo`; an invalid or oversized name returns 422 `invalid_timezone`; default UTC). Nothing is stored. Today is the local calendar day of "now" in that zone; `soon` runs to the end of the seventh local day after today; "recent" is the last 7 \* 24 hours. "Now" comes from the database clock and is injected (`create_app(home_clock=...)`), so tests fix it. Tests cover a day boundary that differs between UTC and America/Los_Angeles.

## Failure isolation

Each provider runs in a savepoint. If one raises, its group carries `error_code: "provider_failed"`, every other group is unaffected and the log records the provider name, error code and exception type only (INV-01). The page shows one plain error line in that group.

## Query count and latency

The number of statements is constant: each provider issues a fixed number of queries (a count and a page for each group, one aggregate for stage counts and one for review sources), no per-item queries. A test seeds 3 then 63 copies of every kind of row and asserts the same statement count; it was 26 statements per request, including authentication, the clock read and the per-provider savepoints.

`tests/db/test_home_latency.py` seeds 500 opportunities, 300 applications with two events each, 200 actions, 100 interactions with 100 contacts and 50 pending ReviewItems for one user and times 60 calls through the HTTP stack (including authentication):

- Cold, right after the bulk load and before PostgreSQL has statistics (10 calls): p50 507.7 ms, p95 723.3 ms.
- After `ANALYZE`, as autovacuum leaves a live database (60 calls): **p50 67.3 ms, p95 88.8 ms**, max 110.0 ms.
- Against the running Compose stack with a small synthetic dataset (10 calls over HTTP): 58 to 137 ms after a 716 ms first call.

The target (NFR-04) is p95 under 300 ms on the analyzed database. PostgreSQL chooses join strategies from table statistics, and a table that was just bulk-loaded has none until autovacuum analyzes it (about a minute after a large write). The voided-event filter is therefore written as a hashed `NOT IN` rather than a correlated `NOT EXISTS`, which is stable without statistics (a nested loop took 55 ms before, 1 ms after in isolation). The remaining cold-start cost applies only to a freshly loaded database; no index was added.

## Freshness

The Home query has `staleTime` 0 and refetches on mount. Any successful mutation anywhere in the app invalidates the Home query through the query client's mutation cache (`app/queryClient.ts`), and Home's own Complete invalidates Home and the Actions list. Home polls nothing and shows no spinner after the first load.

## Interactions

Every item has one primary action using existing endpoints: Complete (`POST /api/v1/actions/{id}/complete` with the item's `entity_version`; a conflict shows the plain message and refetches), Open (opportunity, application list, contact, or Review filtered with `?source=`), Decide (the opportunity page, where the decision controls are). Details stay one click away. Review shows counts and opens the Review page, where batch confirm already exists; confirming on Home itself is not built (see the checkpoint's clarifications). All text is rendered as plain text.

## App shell and design tokens

`AppShell` wraps every signed-in route: navigation, the AI budget indicator (the same `BudgetIndicator`, 13.1) and Sign out. `Layout` keeps the wordmark and attribution, including on the sign-in page. Tokens are CSS custom properties at the top of `frontend/src/styles.css`, set once: a type scale (`--text-*`), a spacing scale (`--space-*`), radii, and a small set of colors that carry meaning only (`--color-overdue`, `--color-review`, `--color-success`, `--color-muted`, plus text, surface, border and the accent used for links and primary buttons), with a dark variant. Contrast of text, muted, accent, overdue, review and success colors is at least 6:1 on both backgrounds in both themes. Existing pages pick the tokens up through element selectors (links, buttons, inputs, headings) without markup changes. The layout is one column on phones with Now first, and two columns from 56rem with Now dominant (larger type, a surface card, a filled primary action) and the rest quieter. No UI library or downloaded font was added; the spec's "frontend-design guidance" is not a file in the repository, so 7A.3 itself was the guide.

## Test sign-in stub and its production guard

For end-to-end tests only. `POST /api/v1/auth/test-login` (`app/auth/synthetic_login.py`) takes `{email, name?}` and goes through the normal `AuthService.sign_in` and cookie code, so the session is a real session. It accepts only `^[a-z0-9][a-z0-9._-]{0,63}@example\.test$` (anything else is 422) and rejects unknown fields. The route is registered only when `AUTH_TEST_IDP_ENABLED=true`; with it off the route does not exist (a test proves 404 and that it is not in the OpenAPI document), and the isolation harness runs with it off. `BaseAppSettings` refuses to start (`Settings` and `AuthSettings`) when it is on and `ENVIRONMENT=production`. `.env.example` sets it to false, the default Compose file never passes it to a container, and only `infra/docker-compose.e2e.yml` sets it, together with the fake model provider, cookie `Secure` off for http and a one-second worker poll. A test reads those files to keep it that way.

## End-to-end tests

`frontend/e2e/home.spec.ts` (Playwright, Chromium, browser time zone America/Los_Angeles) runs against the e2e Compose stack: sign in through the stub; Home starts with every group quiet; paste a synthetic job description and Apply; add a follow-up and a custom action due today; Home shows the action in Now, the follow-up in Relationships and the application in Pipeline with its stage change; Complete from Home removes the item without a page reload (a marker on `window` survives); upload a synthetic PDF with extraction, and Home's Review group shows the pending count and opens Review filtered to resume extraction; sign out. See the README for how to run it and `.github/workflows/ci.yml` for the `e2e` job.

## Deferred

- Evaluation items (`evaluation_stale`) and chat: Task 11.
- Gmail items (`reply_received`, `integration_health`) and the last sync time: Tasks 12 and 13.
- Outreach worth doing: Task 14.
- Confirming review proposals from Home itself (Home opens the Review page, which has batch confirm).
