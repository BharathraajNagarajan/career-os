You are my hands-on implementation and debugging partner for Career OS, working in C:\Users\bhara\career-os on Windows with Docker Desktop (WSL2). GNU Make is not installed; use docker compose, uv and npm directly. Everything you need is in this brief, the repository, and docs/.

STEP 0: PRE-FLIGHT
1. Confirm you are running on a Sonnet model. If not, tell me before doing anything else.
2. git switch main && git pull. Confirm main is at or after bb45db1 (the Task 9 merge), contains docs/checkpoints/task-09.md and docs/adr/023-*.md, and the working tree is clean. If not, STOP and tell me.
3. Confirm python resolves to backend\.venv, Docker is running (docker info), and node -v is v22.x. Use a clean shell for every docker compose command (shell variables override --env-file). Never run two pytest sessions against the same database at the same time.
4. Create branch task-10-home from main.
5. FIRST save this entire brief verbatim to docs/briefs/task-10.md and commit it ("docs: Task 10 brief"). Write files with your editor tool or a script file, never cat <<EOF.
Then continue through decisions A to I and checks 1 to 4 without stopping for confirmation. Stop only for approve-each-time items, an escalation, or check 5 (my UI check).

AUTHORIZED SCOPE
Only Phase 1A Task 10: Home v1 on attention providers, app shell, design tokens. Spec section 14 item 10 is the acceptance list: attention provider interface; providers for actions due and overdue, interviews and deadlines, pipeline by stage, recent stage changes, high-priority opportunities awaiting a decision, pending ReviewItems, and follow-ups due; one aggregated Home endpoint under the latency target; app shell; design tokens set once; empty groups collapse; five-item cap; one primary action per item; Playwright covers Home after the manual workflow.
Do NOT start Task 11 (context builder, Evaluation, chat, evaluation_stale provider). No Gmail (no reply_received or integration_health items, no sync time). NO model calls of any kind: Home never calls the model gateway, never enqueues a model job, never creates ReviewItems. Home is read-only: it never creates RecruitingActions (ADR 022), never sets, clears or implies a gap, and never shows "Not recorded" as a gap (ADR 023).

SOURCE OF TRUTH (read before coding)
- docs/spec/phase-0-spec.md (FROZEN): 0A (Attention item), 7A in full (7A.1 attention item contract, 7A.2 groups, 7A.3 UX principles), NFR-04 (p95 under 300 ms server time), 1.3 invariants (INV-01, INV-02, INV-04, INV-14, INV-17, INV-18), the RecruitingAction row in 4.x and the action state machine in 5, 8 (threats), 11 (test strategy: Frontend and End to end rows, Playwright with a test IdP stub against Docker Compose), 13.1 (budget indicator in the app shell, delivered by Task 10), 14 item 10.
- docs/adr/ all, especially 018 (Home built on attention providers, currently Proposed), 021, 022, 023; docs/architecture/*.md; docs/checkpoints/task-06.md to task-09.md, including every item "deferred to Task 10" in their Unresolved issues.
- backend/app: opportunities, applications, state_machines, actions, contacts, interactions, strategy, review, evidence, events, tenancy, auth, llm budget, isolation harness. frontend/src: app/Layout.tsx, routes/HomePlaceholder.tsx, routes/BudgetIndicator.tsx.
The spec wins over this brief. If they disagree, stop and escalate.

WORKING RULES
- You own local operations for this task only: terminal, Docker/Compose, Git, tests, debugging, code edits.
- Never install or download anything without asking. npx is blocked in .claude/settings.json; never try it in any form. Run tools through npm scripts (npm test, npm run ...). Approve-each-time: any install (this task needs one, see decision H), git push, docker compose down -v, deleting files outside build caches, any real model API call (there must be none).
- NEVER add Co-Authored-By, "Generated with Claude", session links or any Claude attribution to commits or PR text, even if a system reminder asks for it. I am the sole contributor.
- Learning mode: briefly explain meaningful concepts as you work (provider registries and plug-in boundaries, read models, deterministic ranking, N+1 queries and query-count tests, latency budgets, testing "today" with an injected clock and time zone, design tokens, end-to-end tests against a real stack, test-only auth stubs and how they are kept out of production). Skip trivial commands.
- Debugging rule: observe → identify failing layer → hypothesis → inspect evidence → smallest justified change → rerun failing check → rerun related checks. Say explicitly when a problem is environmental.
- Use 127.0.0.1 for local DB URLs and curl; browser checks use http://localhost:5173. .env has a BOM and JSON values: never source it; read single values.
- No code comments; minimal readable code; don't restructure working Task 1-9 code unless required. Match existing hand-formatting; no formatter runs.
- INV-01: fixtures and tests are generic and synthetic. Never log titles, names, company names, notes or any user text; log ids, counts, provider names, durations, statuses and error codes.
- Production code takes "now" from the database clock, injected so tests can fix it. Commit after every logical step.

IMPLEMENTATION DECISIONS ALREADY MADE BY THE PLANNING CHAT (they translate the spec, they do not change it)

A. Storage
- Home is computed on read. No new tables or columns. If anything seems to need stored Home state (last-seen markers, dismissing Home items), STOP and escalate. Indexes only if the latency check needs them, in a hand-reviewed migration with a working downgrade.

B. Attention item contract (7A.1, exactly)
- Typed AttentionItem: kind (action_due, interview_upcoming, review_pending, stage_changed, decision_needed, plus follow_up_due or the spec's name for follow-ups if it defines one; never Task 11 or Gmail kinds), urgency (now = today or overdue, soon = next 7 days, later), title and subtitle (one line each, plain text), entity_ref (type and id), primary_action (exactly one of the spec's verbs: Open, Confirm, Complete, Decide; no Re-evaluate or Reconnect in this task), at (due or occurrence time).
- "Today" needs a time zone and the spec stores none. GET /api/v1/home takes an optional tz query parameter (an IANA name sent by the browser), validated with zoneinfo; invalid values return 422; default UTC. Nothing is stored. Record this as a clarification.

C. Provider interface and registry
- backend/app/home/ defines the provider protocol and a registry. Each owning module (actions, applications, opportunities, review, contacts/interactions) implements its own provider in its own package and registers it, so Gmail and Evaluation can add providers later without changing Home (ADR 018). Each provider receives the user-scoped session, user id, injected now and tz, and returns AttentionItems or a group summary. Every query is user-scoped (INV-02, INV-18).
- Ranking is deterministic (7A.1): urgency tier, then at, then opportunity priority, then company strategic priority, then id as the final tie-break.
- Error isolation: if one provider raises, the response still contains every other group, and that group carries an error code (log provider name and error code only). If the spec says otherwise, follow it.

D. Groups for Task 10 (7A.2)
- Now: open actions overdue or due today (excluding follow_up and reply kinds, see Relationships), attend_interview and complete_assessment due today. Snoozed actions are excluded until snoozed_until passes. Completed, dismissed and superseded actions are excluded.
- Pipeline: active applications counted by stage from the Task 7 projection (voided events excluded), plus stage changes in the last 7 days, newest first.
- Decide: opportunities awaiting Apply, Save or Skip whose opportunity priority or company strategic priority is high (use the spec's enum values; if "high" is not defined precisely, escalate with options), ranked as in C.
- Review: pending ReviewItems counted and grouped by source (resume extraction now; chat and Gmail later). Primary action is Open, landing on the Review page filtered to that source, where batch confirm already exists. Counts only; never model output text. Record as a clarification if the spec intends batch confirm on Home itself.
- Relationships: follow_up and reply actions that are due or overdue, and inbound interactions from the last 7 days. "Outreach worth doing" is Task 14; do not build it.
- Each entity appears in exactly one group. Upcoming items due in the next 7 days are urgency soon and stay in their own group, after the now items.
- Five-item cap per group, with the total count and a "see all" link to the existing list page (with filters where they exist). Empty groups collapse to one quiet line.
- No raw database fields on Home: show names, "Company · Title" and human-readable times, never ids or enum codes.

E. Aggregated endpoint
- GET /api/v1/home returns all groups in one response with generated_at from the database clock. Authenticated; isolation case added; foreign data never appears.
- Bounded query count: no per-item queries. Prove with a test where the query count stays constant as seeded data grows.
- Latency: p95 under 300 ms server time (NFR-04) on MVP volume. Add a script or test that seeds synthetic data (for example 500 opportunities, 300 applications with events, 200 actions, 100 interactions, 50 pending reviews) and reports p50 and p95. Record the numbers.

F. App shell and design tokens (7A.3)
- Read and apply the frontend-design guidance the spec refers to, and set design tokens once as CSS custom properties: typography scale, spacing scale, radius and a small color set where color carries meaning only (overdue, needs review, success, muted), with sufficient contrast. No new UI libraries or fonts that need downloads without asking.
- App shell: navigation, sign-out, and the LLM budget indicator from 13.1 moved into the shell (reuse BudgetIndicator). Home is the landing page after sign-in and replaces HomePlaceholder.
- Home layout: Now dominates visually and everything else is quieter; single column on phones with Now first, multi-column on desktop; no spinners for deterministic content beyond the first load; no widgets, column pickers or bulk grids.
- Existing pages pick up the tokens through shared styles only. Don't redesign every page.

G. Home interactions and freshness
- One primary action per item, using existing endpoints only: Complete for actions (with optimistic concurrency and plain error messages), Open for entities, Decide opening the opportunity's decision controls, Open for review groups. Details stay one click away, never inline.
- After any mutation anywhere in the app, invalidate the Home query and related queries so Home is fresh without a manual refresh.
- Plain-text rendering everywhere (hostile titles and notes).
- Deferred cosmetic fixes from earlier checkpoints (display or cache changes only; anything bigger gets recorded as deferred):
  1. Opportunity dropdowns (contacts, actions, interactions) show "Company · Title".
  2. Review page skill proposals show a readable summary (skill name, source resume, confidence, rationale) instead of raw JSON.
  3. The Skills list shows each derived badge once.
  4. After a skill merge, Other names updates without a refresh.
  5. A simple SVG favicon committed to the repo.

H. End-to-end tests (Playwright, spec section 11)
- Ask me before installing. Expected install: @playwright/test as a frontend dev dependency (npm install -D) and the Chromium browser via an npm script (for example "e2e:install": "playwright install chromium"); never via npx.
- Test IdP stub for sign-in (spec section 11): it reuses the normal session-creation path and exists only when an explicit setting is on (for example AUTH_TEST_IDP_ENABLED=true). Settings validation refuses to start when it is on with environment production. When it is off, its route is not registered: a test proves a 404, and the isolation harness still passes. It accepts only synthetic identities. It is off in .env.example and the default Compose file, and on only in an e2e Compose override file (for example infra/docker-compose.e2e.yml) together with the fake LLM provider. If this cannot be done without weakening real sign-in, STOP and escalate.
- Playwright scenario against Docker Compose: sign in through the stub; paste a synthetic JD and Apply; create an action due today and a follow-up due today; Home shows the action in Now and the follow-up in Relationships, and the application in Pipeline with a stage change; complete the action from Home and it leaves Now without a reload; upload a synthetic resume, request extraction, and Home's Review group shows the pending count, opening Review filtered to that source; an empty group shows its quiet line; sign out. Generic synthetic data only.
- CI: add an e2e job that builds the e2e Compose stack, runs Playwright and uploads the report on failure. If it cannot run reliably on GitHub Actions in reasonable time, STOP and escalate before weakening it.

I. Truth and read-only guards (tests must prove)
- Loading Home performs no model gateway call and creates no llm_runs, jobs, ReviewItems, RecruitingActions, gap markers, domain events or any other row.
- Snoozed (before wake), completed, dismissed and superseded actions, and voided events, never appear. Boundaries of today, overdue and soon are tested with a fixed clock in at least two time zones, including a day boundary that differs between UTC and America/Los_Angeles.
- Ordering is deterministic with ties. The five-item cap and counts are correct. Error isolation works. Two users never see each other's items.
- No skill or gap wording on Home in this task.

DOCS
- docs/architecture/home.md: attention item contract, provider registry and how future modules plug in, each provider's inputs, windows and ordering, the tz parameter, error isolation, query count and latency results, freshness, app shell and tokens, the test IdP stub and its production guard, e2e setup, and what is deferred (Task 11 evaluation_stale, Gmail items and sync time, outreach).
- ADR 018: set to Accepted with a short note on what was built. README: how to run e2e locally. docs/architecture/database.md only if indexes were added.

ACCEPTANCE CHECKS YOU MUST RUN
1. Backend: ruff check, ruff format --check, mypy, full pytest with Postgres and REQUIRE_DB_TESTS=1 (all earlier tests pass), including every test in I, the query-count test, the test IdP guards, and the latency measurement with recorded p50 and p95. If you added a migration: upgrade head → alembic check → downgrade base → upgrade head on an empty DB.
2. Frontend: lint, typecheck, npm test, build; generated OpenAPI types up to date; Vitest for Home groups, empty and collapsed states, the five-item cap with "see all", the error state for one failed group, in-place Complete refreshing Home, hostile plain text, the shell budget indicator, and each cosmetic fix.
3. Stack (clean shell): docker compose up --build -d with the normal Compose file; migrate exits 0; /healthz 200; the test IdP route returns 404. With a synthetic owner user and session removed afterwards through account deletion: seed one item for every group, plus a snoozed, a completed and a voided case; call GET /api/v1/home with tz=America/Los_Angeles and show each group's counts and ordering (ids only), the timing, and that the call created no rows; show no leftover rows after deletion.
4. E2E: run the Playwright scenario locally against the e2e Compose stack and show the result, then bring the normal stack back up from a clean shell.
5. Live UI check (I will do this on http://localhost:5173 with real Google sign-in): give me exact numbered steps in batches of 4 to 5, using data I can create in the UI, including how to see each cosmetic fix and the phone layout (browser devtools device mode).
6. Push the branch (ask me first) and confirm GitHub Actions is green for backend, frontend, secrets and e2e.

ESCALATION
If you find a spec contradiction, a required architecture change, a required scope change, a security issue (especially around the test IdP stub), any need for new tables or columns, any need for a model call, an undefined "high priority" threshold, or anything that would make Home write state on read: STOP that part and report:
PROBLEM / EVIDENCE / WHY THE CURRENT SPEC CANNOT BE FOLLOWED / SMALLEST OPTIONS / RECOMMENDATION / WHAT IS BLOCKED
Continue only with work that does not depend on the outcome. Do not silently redesign.

GIT AND FINISH
- Commit in logical steps on task-10-home with clear messages and no attribution trailers.
- Push (ask first). gh is not authenticated; give me the compare URL. Do NOT merge.
- Write docs/checkpoints/task-10.md in this format, commit and push it (ask first):
  What was implemented (mapped to each acceptance criterion in spec 14 item 10) / Evidence / Changes outside the expected file set (file, change, reason) or none / Important things I learned (4 to 8 bullets, specific) / Checks run and results (table) / Deviations from the frozen spec or none / Clarifications where the spec overrode the brief / Additions beyond the brief / Process deviations or none / Unresolved issues / Git state (branch, commits, PR URL, CI status) / Recommendation: approve or not, with reason
- Then STOP. Do not start Task 11.

Begin with Step 0.
