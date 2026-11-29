# Task 10 checkpoint: Home v1, app shell and design tokens

## What was implemented (spec 14 item 10)

| Acceptance item | Where |
| --- | --- |
| Attention provider interface | `backend/app/home/contract.py` (item, provider protocol, window), `registry.py` (merge, rank, isolate failures). Modules register in `app/home_registry.py` |
| Providers: actions due and overdue, interviews and deadlines | `app/actions/home.py` (`actions_due`; `attend_interview` and `complete_assessment` also as `soon` for the next 7 local days) |
| Pipeline by stage, recent stage changes | `app/applications/home.py` (counts from the stored projection; newest live event per application, voided events excluded) |
| High-priority opportunities awaiting a decision | `app/opportunities/home.py` (status `new`, own priority or company strategic priority `high`) |
| Pending ReviewItems | `app/review/home.py` (counts by source, no proposal text) |
| Follow-ups due | `app/actions/home.py` (`follow_ups_due`) and `app/interactions/home.py` (recent inbound interactions) |
| One aggregated endpoint under the latency target | `GET /api/v1/home?tz=`; 26 statements per request regardless of data; warm p95 88.8 ms |
| App shell | `frontend/src/app/AppShell.tsx` (navigation, budget indicator from 13.1, sign-out); `Layout.tsx` keeps brand and attribution |
| Design tokens set once | CSS custom properties at the top of `frontend/src/styles.css` (type, spacing, radius, meaning-only colors, dark variant) |
| Empty groups collapse, five-item cap, one primary action | `frontend/src/routes/Home.tsx`; cap enforced by the registry and tested |
| Playwright covers Home after the manual workflow | `frontend/e2e/home.spec.ts`, test sign-in stub `backend/app/auth/synthetic_login.py`, `infra/docker-compose.e2e.yml`, CI job `e2e` |

Also: the five cosmetic fixes from earlier checkpoints, ADR 018 accepted, `docs/architecture/home.md`, README section.

## Evidence

- Backend tests for Home (`tests/db/test_home.py`, 22 tests): fixed clock in UTC and America/Los_Angeles with a boundary that differs between them; soon window edges; snoozed (before and after wake), done, dismissed, superseded and undated actions excluded; voided events excluded; ordering with ties; five-item cap with totals; two users isolated; error isolation with a failing provider; constant statement count (26) between 3 and 63 copies of every row kind; no rows written in any table and no model or queue imports; isolation harness case for `/api/v1/home`.
- Test sign-in: 404 when off, not in OpenAPI, production refused for `Settings` and `AuthSettings`, only `@example.test` identities, default Compose and `.env.example` keep it off.
- Full backend run: all tests passed except `test_boundaries` (the new `review/home.py` was treated as review core); fixed by checking it with its own allow-list, then re-run green.
- Stack check (normal Compose file, synthetic user removed by account deletion): `migrate` exit 0, `/healthz` 200, `test-login` 404. With `tz=America/Los_Angeles` Now listed the overdue action, the due-today action and the interview in 3 days (`soon`) in that order; Relationships the due follow-up then the inbound contact; Pipeline one application (`applied 1, interviewing 1`, one item: the newest live event); Decide the strategic-company opportunity; Review `extraction 2, chat 1`. The snoozed, done, dismissed and voided cases and the normal-priority opportunity did not appear. 10 calls: 716 ms first, then 58 to 137 ms. Row counts in all 24 tables were identical before and after the calls, and after deletion the user and every owned row were gone.
- Playwright scenario passed on the e2e stack (21 s, then again 26 s on the final code).
- Constant statement count is asserted by `tests/db/test_home.py::test_query_count_does_not_grow_with_the_amount_of_data` (same count with 3 and with 63 copies of every row kind; 26 statements per request including authentication, the clock read and savepoints).
- Latency (60 calls through the HTTP stack, 500 opportunities, 300 applications, 200 actions, 100 interactions, 50 pending reviews): warm p50 67 ms, p95 89 ms. Cold (no planner statistics right after a bulk load) p50 about 508 ms, p95 about 723 ms. The first run showed p95 near 900 ms because a correlated `NOT EXISTS` for voided events became a nested loop without statistics (55 ms versus 1 ms after `ANALYZE`); the filter is now a hashed `NOT IN`, which is stable either way.
- Live UI check (owner, real Google sign-in, http://localhost:5173) passed, all four batches:
  - Shell: navigation, budget meter and Sign out; favicon; phone layout is one column with Now first; budget still shown on Settings.
  - Data: Decide listed a high-priority opportunity; Now ranked overdue, then today, then an interview in 3 days; follow-ups went to Relationships; Apply moved the opportunity into Pipeline (Applied 1, Application submitted) and out of Decide.
  - Freshness and safety: Complete removed the item without a reload; a new action appeared on Home immediately; an inbound email interaction appeared in Relationships; extraction raised the Review count; Open went to `/review?source=extraction`; an action titled `<img src=x onerror=alert(1)>` rendered as plain text with no alert.
  - Cosmetic fixes: Company · Title in the contact opportunity dropdown; each badge once; merge updated Other names without a refresh ("Skills merged."); Sign out works. The readable skill-proposal summary could not be seen live because no skill proposals were pending; it is covered by Vitest only.
  - The owner noted that the Actions form defaults Kind to "Follow up" and created three follow-ups by mistake; Home handled them correctly.

## Changes outside the expected file set

| File | Change | Reason |
| --- | --- | --- |
| `backend/app/config.py`, `app/main.py` | `auth_test_idp_enabled` setting with production refusal; conditional router | Test sign-in stub (decision H) |
| `backend/tests/test_boundaries.py` | `review/home.py` checked with its own allow-list | The provider imports the Home contract, as the router imports auth |
| `backend/tests/db/test_isolation.py`, `conftest.py` | Home isolation case; shared `home_app` and `clock` fixtures | Harness requires a classification for every route |
| `frontend/package.json`, `package-lock.json`, `vite.config.ts`, `tsconfig.node.json`, `.gitignore` | `@playwright/test` (approved), e2e scripts, vitest excludes `e2e/`, DOM lib for e2e code, report folders ignored | Decision H |
| `frontend/src/routes/{Review,Skills,SkillDetail,ContactDetail}.tsx` and tests | Cosmetic fixes | Decision G |
| `frontend/src/api/actions.ts` | `commandAction(id, version, command)`; `finishAction` delegates | Home completes by id and version |
| `.github/workflows/ci.yml`, `.env.example`, `README.md`, ADR 018 and index | e2e job, flag documented, docs | Decision H, docs |

## Important things I learned

- Home is a read model: six small provider queries merged and ranked in the registry. The plug-in boundary is the registry, so future modules add a provider and Home does not change.
- "Today" depends on a time zone the spec does not store. Passing the browser's IANA name per request and computing local midnights with `zoneinfo` keeps Home stateless and testable with a fixed clock.
- A savepoint around each provider is what makes error isolation real: a failed SQL statement would otherwise abort the whole transaction and take every group down.
- The first latency run showed p95 of about 900 ms. The cause was PostgreSQL planning a correlated `NOT EXISTS` as a nested loop because freshly bulk-loaded tables have no statistics (55 ms versus 1 ms after `ANALYZE`). A hashed `NOT IN` is stable either way; the remaining cold cost (about 500 ms) disappears once autovacuum analyzes.
- Query-count tests (count statements, compare small and large data) catch N+1 problems that latency tests on small data miss.
- A test sign-in stub is safe only if the route does not exist when off, the settings refuse production, and the default Compose never passes the flag. Each of those has a test.
- The e2e run exposed real optimistic concurrency: applying right after load fails with "changed since you opened it" if extraction finishes in between, so the scenario waits for "Extraction finished.".
- Inline Python edits on this Windows host default to cp1252 and corrupted one non-ASCII test string; I caught it by scanning changed files for undecodable bytes.

## Checks run and results

| Check | Result |
| --- | --- |
| `ruff check`, `ruff format --check`, `mypy` (252 files) | Pass |
| Full pytest with Postgres, `REQUIRE_DB_TESTS=1` | Pass after the boundary-test fix (the one failure was re-run green; the rest of the earlier run passed) |
| Migration cycle | Not applicable: no migration was added |
| OpenAPI and generated types | Regenerated, no diff |
| Frontend lint, typecheck, vitest (26 files, 203 tests), build | Pass |
| Stack check with synthetic user | As described above |
| Playwright on the e2e stack | Pass; normal stack restored afterwards (`test-login` 404) |
| Latency (60 calls, 500 opportunities, 300 applications, 200 actions, 100 interactions, 50 reviews) | Warm p50 67.3 ms, p95 88.8 ms; cold p50 507.7 ms, p95 723.3 ms |
| Query-count test | `test_query_count_does_not_grow_with_the_amount_of_data`: pass, 26 statements |
| Live UI check (owner) | Pass, four batches |
| GitHub Actions | Backend, frontend, secrets and e2e green on `7fcc144` (run 46137602316); see Git state for the final head |

## Deviations from the frozen spec

None.

## Clarifications where the spec overrode the brief

- Brief says Review items open the Review page. Spec 7A.2 says "with batch confirm"; Home shows counts and opens Review filtered by source, where batch confirm exists. Confirming from Home itself is not built.
- Spec 7A.1 lists kinds as "e.g."; I added `follow_up_due` and `inbound_interaction`. No Gmail or Task 11 kinds exist.
- The spec stores no time zone, so `tz` is a request parameter (default UTC, 422 when invalid). Nothing is stored.
- "Soon" items: only `attend_interview` and `complete_assessment` due in the next 7 local days appear (inside Now, after the due-now items); other future actions appear once due.
- The spec's "frontend-design guidance" is not a file in the repository; 7A.3 was applied directly.
- ADR 018 is now Accepted; the frozen spec's own table still says Proposed and was not edited.

## Owner decisions

- The footer "Created by Bharathraaj Nagarajan" stays by owner decision (2026-11-28) and may change later. The only creator-term test in the repository (`test_the_prompt_and_fixtures_contain_no_creator_specific_content`) scans the JD extraction prompt, not the frontend, and CI is green with the footer in place, so nothing flags it.

## Additions beyond the brief

- `entity_version` on attention items so Complete carries its optimistic-concurrency check.
- Review page filter by `?source=` with a "Show all" link (needed for the Home link to land filtered).
- Latency test reports cold and warm numbers; the budget is enforced on the warm run.

## Process deviations

- I created several files with shell heredocs early on (the brief said to use the editor tool); later files used the editor tool.
- The shell heredocs mentioned above went against the brief's instruction to use the editor tool.
- Playwright (`@playwright/test` and the Chromium download) was installed after asking and with the owner's approval.
- A full DB test run was started while other Docker work ran, which slowed it; no two pytest sessions overlapped.

## Unresolved issues

- Cold-statistics latency (about 500 ms) on a freshly bulk-loaded database until autovacuum runs. No index was added.
- The "Other names after merge" bug from Task 9 could not be reproduced in tests (it passed before and after my change). I made the merge write its response into the query cache; please confirm in the live check.
- The opportunity dropdown in the interaction form and actions page does not exist; only the contact page has one, and it is fixed.
- Task 7's "no warning for events dated before the applied date" remains deferred.
- Home does not confirm review proposals itself.
- The README sentence that the fake provider extracts no proposals is stale (the e2e run produced proposals); not changed here.
- Cosmetic, deferred: the Review group on Home shows the age of the oldest pending proposal, not the newest.
- Cosmetic, deferred: the Actions form defaults Kind to "Follow up", which is easy to miss.

## Git state

Branch `task-10-home` from `main` at bb45db1. Commits: brief, providers and endpoint, shell and Home page, test sign-in and e2e, e2e CI job, latency, docs and boundary fix, this checkpoint. Not merged. Pushed to `origin`; no PR. Compare URL: https://github.com/BharathraajNagarajan/career-os/compare/main...task-10-home. CI on `7fcc144` (run 46137602316): backend, frontend, e2e and secrets succeeded; the head after this documentation commit is reported in the hand-off message.

## Recommendation

Approve. The live UI check passed and GitHub Actions is green for backend, frontend, secrets and e2e.
