# Progress Log

Update at the end of every working session: what changed, what's next, blockers.

## Current phase
**Core business workflows (Prompt 5), built in six increments:** (1) sign-in + catalogue & inventory ✅, (2) CRM leads ✅, (3) quotations ✅, (4) orders & payments ✅, (5) installation (5a ✅) & service (5b ✅), (6) recommendations (6a ✅), AI triage (6b ✅), analytics (6c ✅) and the end-to-end scenario (6d ✅). **Prompt 5 complete.** **Prompt 6 (recommendation engine v2):** 6.1 engine, evaluation and API ✅; 6.2 outcome tracking, weights settings and the comparison UI ✅ — **Prompt 6 complete** (731 backend + 111 web tests, browser check, 2026-11-01). **Prompt 7 (AI sales assistant and service intelligence):** 7.1 assistant, knowledge base and chat UI ✅ (853 backend tests after two small fixes, web tests, browser check); 7.2 service intelligence ✅ (871 backend tests after two small fixes, browser check); 7.3 evaluation, knowledge admin page and docs ✅ — **Prompt 7 complete** (876 backend + 129 web tests, evaluations, browser check, 2026-11-02). **Prompt 8 (analytics, polish, production readiness):** 8.1 analytics and customer feedback ✅ (898 backend + 135 web tests after one test fix); 8.2 frontend quality review ✅ (119 targeted backend + 147 web tests, lint, type-check); 8.3 Playwright tests ✅ (22 browser tests pass on the developer machine in 3.7 min; lint and type-check clean); 8.4 engineering checks ← *current*. GitHub is deferred until the whole project is finished (a first push on 2026-11-01 was removed at the developer's request; the local Git history and commits are kept). README rewritten for the finished scope; `.gitignore` also ignores saved command output (`*.log`, `apps/*/*.txt`).

## Status by phase
| Phase | Status |
|---|---|
| Architecture & docs | ✅ Draft v0.1 — pending decisions P1–P5 still open (defaults in effect) |
| 0 Foundation | ✅ Verified locally (Windows + Neon): 37 API tests, ruff, mypy, import-linter, web lint/typecheck/test/build |
| UI slice: app shell + sales CRM | 🟡 Built on demo data; needs `pnpm lint/typecheck/test/build` + browser check on the developer machine |
| 1 Identity, catalogue, inventory | 🟡 Increment 1 built (sign-in, catalogue, stock UI + API); awaiting local verification |
| 2 CRM & recommender | ✅ CRM leads (step 2) and recommender (6a) verified on the developer machine (589 backend tests, browser check) |
| 3 Quotations, orders, payments | ✅ Verified on the developer machine (steps 3 and 4) |
| 4 Field service | ✅ Installation and maintenance visits verified on the developer machine (115 integration tests, browser check); full backend suite 476 passed (2026-10-31) |
| 5 Support & triage | ✅ Service tickets (5b) and triage (6b) verified on the developer machine |
| 6 Assistant | ✅ Prompt 7 verified on the developer machine: assistant, knowledge base, service intelligence, evaluations (876 backend + 129 web tests) |
| 7 Reporting & polish | 🟡 Business reports page verified on the developer machine (step 6c); polish later |

## Log

### 2026-11-02 — Prompt 8, step 8.4: engineering checks (tools)
**Built**
- `app/scripts/secret_scan.py` (`uv run python -m app.scripts.secret_scan --history`): scans what Git would publish (tracked files plus new files .gitignore does not exclude) and, with `--history`, every line ever committed, for provider keys, private keys, tokens, database URLs with a password for a non-local host, and committed `.env` files. Prints file, line and rule, never the value. Standard library only, so CI runs it without installing anything (new `secret-scan` job beside gitleaks in `security.yml`). Unit tests use samples assembled at run time.
- `.github/workflows/e2e.yml`: the Playwright suite in CI with a PostgreSQL service (written; runs on the first push).
- Here: the scan of this copy's files and history finds nothing.

**First full run on the developer machine:** ruff, format, mypy (218 files), import contracts (2 kept) clean; **922 passed, 1 failed**; coverage 79.54 % against the 80 % gate.
- *The failure was a real guard weakness, not a test problem.* The grounding check took every number in tool results as evidence, including the digits of record ids and timestamps, so whether "20% off" counted as traceable depended on a random uuid and the time of day. Fixed at the root: ids and machine timestamps are not evidence; dates inside timestamps now count, read as the IST day (they were not recognised before). Regression tests added; the guard evaluation is unchanged (grounding recall 0.80 / precision 0.89).
- *Coverage was mismeasured, not missing.* Services with dozens of tests showed about 50 % with the missing lines right after database calls: coverage loses track across SQLAlchemy's greenlet switches. `concurrency = ["greenlet", "thread"]` in the coverage settings; the gate stays at 80 %.

**Checks run on the developer machine:** full backend suite with coverage, ruff format check, mypy, import contracts; web format check, lint, type-check, tests, production build; `pnpm audit --prod`; `pip-audit` on the locked runtime dependencies; the secret scan with history. Results and the final limitations follow.

### 2026-11-02 — Prompt 8, step 8.3b: Playwright business journeys
**Built:** four journey tests (`e2e/06`–`09`): recommendation → quote request → lead; quotation built in the form → sent → accepted by the customer → order with the same total and reserved stock → payment recorded → report figures rise by exactly those amounts; inventory adjustment (refused when it would remove reserved units, recorded in the history when valid); service ticket raised → assigned → started → resolved → rated → counted in the reports with its comment. Report and stock checks compare exact paise and unit counts read through the API before and after, so they do not depend on what earlier tests created. The e2e server's progress lines use ASCII ("...") so the Windows console shows them correctly.

**Verification status:** first run on the developer machine: 19 of 22 passed (7.3 min). Failures were in the tests: the quotation form's "Customer" label also names its section (now found as a search box); the star radios are visually hidden inside their labels (now clicked through the label, as a person would); and the session-ended test raced the dashboard's own requests, which (correctly) redirected to sign-in before the test clicked (it now waits for the page to finish loading). Fixed in fix1 (tests only). Second run: 21 of 22; the last line of the quotation journey matched both "Sales" and "Sales forecast" headings (now exact); fix2. Third run: **22 of 22 passed** (3.7 min); web format, lint and type-check clean.

### 2026-11-02 — Prompt 8, step 8.3a: Playwright end-to-end tests (infrastructure and first suite)
**Built**
- `apps/web/playwright.config.ts` and `apps/web/e2e/`: 18 browser tests in five files — authentication, role permissions and customer data isolation, product discovery, AI provider failure, invalid input (details in TEST_PLAN §4). `pnpm e2e` runs them; `pnpm e2e:report` opens the HTML report.
- `app/scripts/e2e_server.py`: recreates and seeds the throwaway `voltline_e2e` database (refuses any other name and `APP_ENV=production`) and serves the API on :8001 with its own settings.
- Settings: `VOLTLINE_ENV_FILE=none` ignores `apps/api/.env` (so the e2e server can never use the Neon URL or a real AI key); `ANTHROPIC_BASE_URL` (default the real API; must be https in production) lets the tests point the provider at a dead address.
- Tests: unit tests for the e2e server's safety checks, the env-file switch and the provider URL.

**Verification status:** first run on the developer machine: 15 of 18 passed in 3 minutes. The failures were test mistakes: the sign-in helper did not sign out first (the sign-in page sends a signed-in user on to the app), `getByRole("alert")` also matched the empty Next.js route announcer, and the product test changed the category before the cleared search had reached the address. Fixed in fix1 (tests only).

### 2026-11-02 — Prompt 8, step 8.2: frontend quality review
**Method.** Every page under `/app` was reviewed for the Prompt 8 list (responsive layout, navigation, accessible controls, loading/empty/error states, validation messages, API errors, filtering and pagination, keyboard use, date and money formats, dead or misleading actions). The mechanical rules are now enforced by `src/ui-conventions.test.ts`, which scans the source: every button has an action, icon-only buttons have a name, only native controls take clicks, no placeholder links or "coming soon" items, dates/times only through `lib/format`, every in-app link points at an existing page. The visual and keyboard checks are in the browser checklist below.

**Already in place (confirmed, not changed):** all nine record lists use the shared `DataTable` (real table semantics, `aria-sort`, skeleton/empty/error states) with search, filters and pagination; dialogs are native `<dialog>` (focus trapped, Escape closes); forms use `FormField` (label, hint and error wired with `aria-describedby`); toasts are announced; money and dates go through `formatMoney`/`formatDate` (en-IN, IST); wide tables scroll horizontally on phones.

**Fixed**
- *Misleading placeholder:* the sidebar showed a disabled "Settings — Phase 1" item for a page that does not exist; removed (with the unused "planned phase" mechanism). Account settings are listed in the new `docs/KNOWN_LIMITATIONS.md`.
- *Session expiry:* a 401 from any app request (expired, revoked or deactivated session) now ends the session in the browser and sends the user to sign-in with "Your session has ended", returning to the same page afterwards; before, every panel showed an error and "Try again" could never succeed. Auth endpoints are excluded (their 401s are ordinary answers).
- *Sign-out:* if the sign-out request fails, the user is told and stays signed in, instead of appearing signed out while the session cookie still works; an already-expired session counts as signed out.
- *Notifications:* the page showed only the newest 50 with no way to see older ones; now paged (20 a page) with an All/Unread filter, and an icon per area (stock, sales, service, feedback) instead of a "bell off" icon for everything. API: `GET /notifications` takes `offset` and returns `total`.
- *Mobile navigation drawer:* now a labelled modal: focus moves into it, Tab stays inside, Escape closes it and focus returns to the menu button; the menu button reports `aria-expanded`.
- *Validation messages:* the Reports custom period explains visibly why Apply is disabled (missing date, start after end, more than 24 months — the server's rules); scoring weights show "Each category must add up to 100%" next to the disabled Save button instead of only in a tooltip.
- *API errors in forms:* if the categories, the sales team or the customer's products cannot be loaded, the new-lead and new-ticket forms say so instead of showing an empty list.
- *Formats:* the recommendation answer summary formatted money itself; now uses `formatMoney`.

**Tests:** backend `test_paging_and_unread_filter` (notifications); web: UI convention scan (7), session-ended announcement in the API client, report period validation, notification grouping and safe links.

**Verification status:** developer machine: ruff, mypy clean; notification and authorisation tests 119 passed; web format, lint, type-check, 147 tests passed. Here: the convention scan was checked to catch deliberately broken code.

### 2026-11-02 — Prompt 8, step 8.1: analytics definitions, new report sections, customer feedback
**Built**
- `docs/METRICS.md`: precise definitions for every report figure (period and month boundaries in IST, snapshots, cancelled orders, voided payments as refunds, missing data).
- Reports API: quotations (sent/accepted/rejected/expired/awaiting, conversion, won of decided, time to decision; superseded versions excluded), product performance (top ten with units, orders, share, times quoted), voided payments, inventory alerts (snapshot), open and overdue tickets (snapshot by priority, unassigned, oldest), customer feedback (ratings, distribution, low ratings, response rate, by technician, latest comments).
- Customer feedback (ADR-041, migration 0015, new `app/feedback` module): rate a completed installation or a resolved/closed ticket once; low ratings notify admins; permissions `feedback:submit` (customers) and `feedback:read` (admins, sales); finished-job lookups through the support and field-service services.
- Web: Reports page sections for quotations, product performance, inventory alerts, open tickets, feedback; voided payments on Collected; feedback form (keyboard-accessible star radios) on resolved tickets and completed installations; "Tell us how we did" card on the customer dashboard.
- Charts: kept the in-house accessible charts (ADR-041 explains why not Chart.js).
- Tests: integration (feedback: rules, duplicates, other customers, staff, invalid input, low-rating alerts, pending, who can read, report figures; report sections: conversion with revisions and drafts, empty rates, product performance and voids, inventory alerts, open/overdue tickets, IST day boundary), authorisation cases; web tests for the new report helpers and the feedback form.
- Docs: METRICS.md, ADR-041, DATABASE_DESIGN, API_SPECIFICATION, DESIGN_SYSTEM, SECURITY R47.

**Verification status:** developer machine: migration 0014→0015, ruff, mypy clean; 897 of 898 backend tests passed — the failing test moved a ticket's deadline before its creation time, which a database check forbids; fix1 moves the report's clock instead (test-only change); after fix1 the report-section tests pass (6) and the web checks pass (135 tests). Here: migration 0015 up/down/up on PostgreSQL 16; report and feedback web helper tests pass; stub type-check passes. Full test runs and the browser check on the developer machine.

### 2026-11-02 — Prompt 7, step 7.3: evaluation, knowledge administration, documentation
**Built**
- Retrieval evaluation: `evals/knowledge_retrieval_v1.json` (38 questions incl. 5 deliberate paraphrases, 3 leakage probes), `app/knowledge/evaluation.py`, `python -m app.scripts.knowledge_eval`. Measured on PostgreSQL 16: Hit@1 0.89, Recall@3 0.95, MRR@5 0.93, leaks 0; misses are two paraphrases with no shared words.
- Guard evaluation: `evals/assistant_guards_v1.json` (20 grounding answers, 20 requests, 8 answers), `app/ai/assistant/evaluation.py`, `python -m app.scripts.assistant_eval` (offline): grounding recall 0.80 / precision 0.89, safety recall 0.91 with no false alarms, unsafe answers recall 0.75 / precision 1.00; known misses documented.
- Rules changed by the evaluation: quantities must match the same unit in the evidence (grounding recall 0.70 → 0.80); "smell … burning" is a hazard phrase (safety recall 0.82 → 0.91; shared with triage).
- Web: Knowledge base page for admins (documents with status, audience, version, approver, passages; withdraw/approve; "Try a search"), nav item.
- Tests: unit (guard evaluation with pinned misses, retrieval scoring, dataset), integration (retrieval evaluation thresholds on the real search, no leaks); web tests for the knowledge helpers and navigation.
- Docs: AI_DESIGN §B evaluation table, before/after numbers and the not-yet-run live model evaluation; README (assistant, knowledge, evaluations, AI setup); DEMO walkthrough steps 8–9.

**Verification status:** guard evaluation, triage evaluation and assistant guard/loop unit tests pass here; the retrieval numbers were measured on PostgreSQL 16 with the same ranking; knowledge web tests (5) pass; stub type-check passes. Browser check passed on the developer machine (2026-11-02): Knowledge base page, Try a search, withdraw/approve reflected in the assistant's sources. On the developer machine: ruff and mypy (207 files) clean, **876 backend tests passed**, **129 web tests passed** (format, lint, typecheck clean); `assistant_eval` and `knowledge_eval` printed exactly the figures above. **Prompt 7 complete.**

**Next:** verify 7.3 — then Prompt 7 is complete. Remaining roadmap: polish (feedback, accessibility/performance, E2E tests, demo reset, README screenshots), deployment with new demo passwords, and the GitHub push.

### 2026-11-01 — Prompt 7, step 7.2: service intelligence
**Built**
- Priority explanations on every triage suggestion (`priority_reason`, deterministic, ADR-040).
- `GET /tickets/{id}/guidance`: approved troubleshooting passages per ticket, filtered by audience; possible hazards give customers only the safety notice and safety passages.
- `GET /tickets/{id}/brief`: technician brief (staff only) from the ticket, product, warranty, earlier tickets on the same product, visits, parts and matching technician checks, with a copyable text version; no AI call.
- Catalogue: category of any product; support uses the knowledge service for passages.
- Web: "Why this priority" in the triage panel; Troubleshooting guidance card for everyone on the ticket page (safety notice first, technician checks in their own section); Technician brief card with Copy for staff.
- Tests: unit (priority explanations), integration (explanation on triage, customer-safe guidance, technician checks, hazard → safety only, privacy, no documents, brief content and safety note, sales vs customers, earlier tickets), authorisation cases; web tests for the guidance helpers.
- Docs: ADR-040, AI_DESIGN §C, API_SPECIFICATION, SECURITY R46.

**Verification status:** fix1: the first run on Windows stopped at import because the brief formatted times with `ZoneInfo("Asia/Kolkata")` and Windows has no time-zone database; it now uses the fixed India offset from `timeutil` (a unit test keeps `ZoneInfo` out of the app). Second run: 870 of 871 passed; the failing test raised its second ticket with a description shorter than the 10-character minimum (test bug, fixed in fix2). Priority explanation unit tests (4) and web helper tests pass here; the guidance searches were checked against the shipped documents in PostgreSQL; stub type-check passes. Full test runs and the browser check on the developer machine.

**Next:** verify 7.2; then 7.3 (retrieval and grounding evaluation, knowledge admin page, final AI docs).

### 2026-11-01 — Prompt 7, step 7.1: sales assistant, knowledge base and chat
**Built**
- Knowledge base (ADR-038, migration 0014): approved Markdown documents in `apps/api/knowledge/` (warranty, installation, safety, ticket priorities, solar/CCTV/purifier care and troubleshooting with technician-only sections, a staff sales guide — sample wording), chunked at headings, PostgreSQL full-text search with audiences (customer < staff < technician), `knowledge_ingest` script (also run by the seed), admin list/withdraw/approve API, search API.
- Assistant (ADR-039): conversations, messages and confirmable actions (migration 0014); an allow-listed tool set calling the catalogue, recommendations, knowledge, sales (price preview), support (own tickets) and CRM services with permission re-checks; a provider-agnostic tool loop ending in a `respond` tool; grounding check (invented prices, discounts, warranty periods, dates and quantities are withheld), safety replies for hazards and repair-it-yourself requests, redaction, call logging, rate and size limits, monthly budget, search mode without AI or when the provider fails; enquiries become leads (source `assistant`) only when the customer confirms.
- LLM layer: `converse()` for multi-turn tool use on the Anthropic adapter and `FakeLLM` (scripted turns, recorded messages and offered tools).
- Catalogue: verified product facts and term search for published products; support: tickets by number under the record-level policy; CRM: quote requests with a source.
- Web: Assistant page for every role (conversation list, chat with mode badges, notices, product cards from the catalogue, sources, links, follow-up chips, enquiry confirmation card, delete), "AI unavailable" banner in search mode; `assistant` lead source label.
- Tests: unit (guards, loop with a scripted model, provider adapter, chunking and shipped documents, tool registry), integration (knowledge ingestion/search/audiences/administration; assistant search mode, grounded answers, price preview, blocked answers, hazards, unsafe answers, provider failure, budget, switch-off, limits, tools per role, ticket privacy, enquiries, conversation privacy), authorisation cases, SQL constraint checks; web tests for the chat helpers and navigation.
- Docs: ADR-038, ADR-039, AI_DESIGN §B (implementation, model, cost, privacy, limitations), SECURITY R41–R45, API_SPECIFICATION, DATABASE_DESIGN, `.env.example`.

**Verification status:** on the developer machine: migration 0013→0014, ruff, mypy (197 files) clean; 852 of 853 backend tests passed, the one failure was a test expecting the wrong refusal message (the loop refuses a tool not offered to the user before the executor's own permission check) and is fixed in fix1. `knowledge_ingest` failed on the developer machine (it did not load every model, so the audit log's foreign key to users could not be resolved); fixed in fix2 with a regression test that imports each script in a fresh interpreter. After the fixes: 29 assistant tests pass, the documents load, and the browser check passed (search mode with product cards and sources, safety reply, stock units for staff). Here: migration 0014 up/down/up and the SQL constraint checks pass on PostgreSQL 16; the search ranking was checked in PostgreSQL against the shipped documents; guard, loop and chunking unit tests pass here (57); web helper tests pass here (11); stub type-check passes. The full `pytest`, `mypy`, `pnpm lint/typecheck/test` and the browser check run on the developer machine.

**Next:** verify 7.1; then 7.2 (service intelligence: priority explanation, troubleshooting steps per audience, technician summary) and 7.3 (retrieval and grounding evaluation, knowledge admin page, docs).

### 2026-11-01 — Prompt 6, step 6.2: outcomes, scoring settings, guided form and comparison
**Built**
- Outcome tracking (ADR-037, migration 0013): quotations record the recommendation they were prepared from (validated through the recommendations service; protected; copied to revisions); Reports show quotations from recommendations, first-choice and top-three rates, "not recommended" and orders.
- Scoring settings: `GET/PUT /recommendations/settings` (admins), validated weights per category and the out-of-stock rule, stored as differences from the defaults via a new tenancy settings service, audit-logged.
- Questionnaire steps: each question has a `section`; every question is in exactly one step (tested).
- Web: guided step-by-step questionnaire with a review step (server errors jump back to the right step; no duplicate "Not sure" options); result cards with installed price, installation charge, stock and key attributes; side-by-side comparison of up to three products with differences highlighted; the weights used and the score note on every result; Scoring weights page (percent inputs, live total, defaults, out-of-stock switch) linked from Recommendations for admins; quotation form sends the run id; quotation page links back to the recommendation; Reports show the outcome figures.
- Demo story: its quotations are linked to their recommendations (the story test checks the outcome figures).
- Tests: integration (quotation link, mismatch, unknown and hidden runs, outcome report; settings read/update/reset, invalid weights, permissions), authorization cases, unit (stored settings, per-category problems, steps), SQL checks for the link; web tests for steps, comparison rows, availability text, weights form and payload.
- Docs: ADR-037, AI_DESIGN §A (outcomes), API_SPECIFICATION, DATABASE_DESIGN, SECURITY R40.

**Verification status:** migration 0013 up/down/up and SQL checks on PG16; engine and settings unit checks (107) and 107 web unit tests pass here; stub type-check passes. Browser check passed on the developer machine (2026-11-01): guided form, comparison, quote from a recommendation, Scoring weights page, Reports outcome figures. On the developer machine: migrations at head (0013), ruff and mypy clean (175 files), **731 backend tests passed** (9 min 55 s), **111 web tests passed**. **Prompt 6 complete.**

**Next:** the remaining roadmap phases (assistant, polish) and deployment.

### 2026-11-01 — Prompt 6, step 6.1: recommendation engine v2 and evaluation
**Built**
- Audit against Prompt 6 (ADR-036). Engine `rec-engine-2`, rules `rec-rules-2026.11`: out of stock is a hard exclusion (organisation can relax it); budgets compare the installed price; solar roof type and shade (usable-roof derating, `roof_types` on products, site-survey warning for heavy shade); kits down to 70% of a roof or sanctioned-load cap accepted; CCTV exact camera count and outdoor rating; purifier yearly running cost factor and a low-power penalty for electric purifiers; comparison attributes per category ("Not listed" when missing).
- `app/ai/recommender/config.py`: validated per-organisation weights and out-of-stock rule from organisation settings, defaults otherwise; weights and source stored with each run.
- Evaluation: `evals/recommender_synthetic_v1.json` (32 graded scenarios, 25 products), `app/ai/recommender/evaluation.py` (Hit@1, P@3, R@3, NDCG@3, violations, empty results), `python -m app.scripts.recommender_eval`, comparison with a cheapest-first baseline. Engine 1.00 / 0.54 / 0.98 / 0.97 vs baseline 0.86 / 0.55 / 0.99 / 0.91, 0 violations (synthetic and optimistic; see AI_DESIGN §A).
- DB (migration 0012): run weights and source (protected), item installation charge, availability, units, attributes; hostile-data checks; verified up/down/up on PG16.
- API: new questions; installed price, availability, attributes per product; weights, source and the score note per run.
- Seed: CCTV `outdoor_rated`, purifier `annual_maintenance_inr` (added to existing databases on the next seed, never overwriting edits).
- Tests: `test_recommender_constraints.py` (budget boundaries incl. installation, empty catalogue, availability, incompatible and missing attributes, ties, explanation consistency, roof/shade, camera count, configuration), `test_recommender_eval.py`, golden scenarios updated for the out-of-stock rule, new input-validation cases, integration tests for installed price/stock/attributes/weights, out-of-stock exclusion and organisation weights.
- Docs: ADR-036, AI_DESIGN §A (status, evaluation table, caveats, ML plan), API_SPECIFICATION, DATABASE_DESIGN.

**Verified on the developer machine (2026-11-01):** migration 0011 → 0012, ruff, mypy (after typing fixes in the evaluation module), full backend suite 718 passed, `recommender_eval` output identical to the numbers above, seed re-run adding the new attributes.

**Next:** step 6.2 — record which recommended product was quoted and ordered, the weights settings page, the comparison view and a guided form.

### 2026-11-01 — Prompt 5, step 6d: end-to-end demo story
**Built**
- One application clock (ADR-035): record times come from `app.core.timeutil.utcnow()` as ORM defaults (database `now()` only for raw SQL); document-number years too. `simulated_clock()` shifts it for one task (demo story and tests only). Unused duplicate timestamp mixin removed from `app/core/db.py`.
- `python -m app.scripts.demo_story` (after the seed): 12 customers over about five months played through the real API as the right users, in date order — supplier delivery; leads from phone, walk-in, referral, website and the recommendation wizard; recommendations; quotations (one rejected, one waiting); orders with advances, balances and one still owing; installations by both technicians (one tomorrow); tickets met and missed SLA, an applied triage suggestion, a customer-confirmed fix and a P1 safety ticket from two hours ago; a lost lead and an overdue follow-up. Runs once, refuses production, rule-based triage only.
- Seed refactored into `seed_database(settings, password)` so tests can call it.
- Tests: `tests/integration/test_demo_story.py` (seed + story on an empty database, runs once, reports and the open P1 ticket), `tests/unit/test_timeutil.py` (simulated clock moves, restores, needs a time zone, stays in its task).
- Docs: `docs/DEMO.md` (setup, the story, a ten-minute walkthrough, honest limits), ADR-035, DATABASE_DESIGN §0, SECURITY R39, CLAUDE.md commands.

**Verified on the developer machine (2026-11-01):** ruff, mypy, full backend suite (678 passed; the one failure was the story keeping a payment instead of its order — fixed, then the story test passed), the story played into the Neon development database (about 6 minutes over the network, no errors), browser walkthrough OK (reports, P1 ticket, balances, technician and customer views).

**Next:** push to GitHub (CI), then deployment.

### 2026-11-02 — Prompt 5, step 6c: business reports
**Built**
- API (ADR-034): `GET /reports/overview?from=&to=` for admins (`report:read`): sales (booked, collected, average order value, cancelled, outstanding today, per month, by category, by salesperson, top products), leads (funnel, conversion and win rate, days to win, by source, open pipeline today), service (SLA met/missed, resolution time by priority, per month, by category, past deadline today, triage agreement), technician workload (visits completed/revisit/upcoming, booked hours, open tickets), recommendation use, and a forecast section that honestly reports there is not enough history. Period validation (`INVALID_PERIOD`, `PERIOD_TOO_LONG`).
- DB (migration 0011): permission `report:read` (admin) and `(organization_id, created_at)` indexes on orders, leads and service tickets. Verified up/down/up on PG16.
- Web: Reports page (`/app/reports`, nav item enabled for admins): period presets and custom dates in the URL, KPI tiles, bar/column charts with screen-reader tables and "show the numbers" tables, triage and technician tables, forecast notice, monthly CSV download.
- Tests: `tests/unit/test_report_periods.py` (periods, IST bounds, limits, rates, permission), `tests/integration/test_reports.py` (empty period, figures follow orders/payments/cancellations/leads/tickets/visits, SLA met, period validation, admin-only), authorization cases; web tests for periods, display text, CSV and the nav item.
- Docs: ADR-034, API_SPECIFICATION §0 and endpoint map, DATABASE_DESIGN §0, SECURITY R37–R38.

**Verified on the developer machine (2026-11-01):** migration 0010 → 0011, ruff, mypy, full backend suite (673 passed; the one failure was a test that skipped claiming a lead, fixed, then 20/20 report tests passed), web lint, typecheck and 104 tests, browser check (admin sees Reports; sales does not).

**Sandbox checks:** migration passes up/down/up on PG16; the report SQL patterns (IST month grouping, filtered counts, latest-suggestion subquery) were checked on PG16; 11 pure Python checks and 100 web unit tests pass here; stub-based type-check passes. `pytest` (incl. the new integration tests), `ruff`, `mypy`, `pnpm lint/typecheck/test` and the browser check run on the developer machine.

**Next:** step 6d — end-to-end demo scenario (seeded story across lead → quotation → order → installation → ticket, and one spanning integration test).

### 2026-11-01 — Prompt 5, step 6b: ticket triage
**Built**
- Safety rule at ticket creation: hazard words raise an automatic priority to P1 (timeline entry by System; staff-chosen priority kept).
- Triage (ADR-033): keyword classifier and safety rule (pure Python); optional Claude classifier with a forced tool schema limited to the ticket categories, redaction before the call, validation of the answer, 10 s timeout and one retry; falls back to rules with the reason stored; monthly token budget; every AI call logged (redacted prompt, response, tokens, latency). Rules run in the request after the ticket is saved; AI runs after the response.
- DB (migration 0010): `ai_interactions` and `ticket_triages` (append-only, CHECKs incl. the safety rule and AI traceability); timeline events `category_change`, `triage_applied`. Verified up/down/up and 8 new hostile-data checks on PG16.
- API: `triage` on ticket detail (staff only), rerun and apply endpoints (admins), category in ticket edits. Settings `LLM_PROVIDER`, `ANTHROPIC_API_KEY`, `LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, `LLM_MONTHLY_TOKEN_BUDGET` (tests always run without a provider). `httpx` moved to runtime dependencies.
- Web: "Suggested triage" card on the ticket page (source, problem type, priority, confidence, summary, symptoms, safety alert, fallback reason; Apply / Suggest again for admins); problem type in the edit dialog; timeline wording for the new events.
- Evaluation: `evals/triage_synthetic_v1.jsonl` (72 synthetic complaints) and `python -m app.scripts.triage_eval [--llm]`; rules: accuracy 0.90, macro-F1 0.91, critical recall 1.00 (optimistic, see ADR-033).
- Tests: `tests/unit/test_triage_rules.py` (redaction, safety rule, keywords, answer validation, provider adapter via mock transport, client selection), `tests/unit/test_triage_eval.py`, ticket action cases, `tests/integration/test_triage.py` (safety escalation, rule suggestions, apply/override, category edit, AI path with redaction and logging, fallbacks, budget, rerun permissions, closed tickets), authorization cases; web tests for the triage wording.
- Docs: ADR-033, AI_DESIGN §C status, API_SPECIFICATION §0, DATABASE_DESIGN §0, SECURITY R33–R36.

**Verification status:** migration and SQL constraint script pass on PG16; keyword rules, safety rule and the evaluation run here; 90 web unit tests and a stub-based type-check pass. `pytest`, `ruff`, `mypy`, `pnpm lint/typecheck/test` and the browser check run on the developer machine.

**Next:** step 6c — analytics (sales, pipeline, service SLA and technician workload reports).

### 2026-10-31 — Prompt 5, step 6a: product recommendations
**Built**
- Engine (`app/ai/recommender`, pure Python, ADR-032): questionnaires for solar, CCTV and water purifiers; derived needs (kW, cameras and storage, TDS band and tank size) with stated assumptions; hard filters with reasons; weighted factor scores with a sentence per factor; deterministic ranking; "closest options" when nothing fits. Versioned ruleset.
- DB (migration 0009): recommendation runs (answers, derived needs, versions, first choice, quote request) and items (ranked with breakdown, or excluded with reasons), protected by triggers; permission `recommendation:run`; notification kind `quote_requested`. Verified up/down/up and 11 new hostile-data checks on PG16.
- API: questionnaires; create a run (customers for themselves, staff for a lead or customer); list and detail with record-level scope; customer quote request → lead for sales (or a note on their open lead), idempotent.
- Web: Recommendations page (category cards and history), questionnaire form rendered from the server's definition (customer picker for staff), result page (what you need, best matches with match score, warnings and "why this score" breakdown, not-suitable list with reasons, answers and assumptions), "Request a quote" dialog for customers, "Start quotation" / "Quote this product" for staff (quotation form prefilled with customer, lead and product), recommendations card on the lead page, nav item, customer dashboard and landing page links.
- Seed: 11 more products (2/4 kW on-grid, 3 kW hybrid, 5 kW three-phase, 2 kW off-grid, 2-camera, 4 MP audio and 16-camera CCTV kits, RO, gravity UF and commercial purifiers); CCTV gains audio and phone-viewing attributes (added only where missing).
- Tests: `tests/unit/test_recommender.py` (33 golden scenarios, explanations, determinism, budget monotonicity, hard limits, sizing helpers), `tests/unit/test_recommendation_inputs.py` (validation, form matches the models), `tests/unit/test_recommendation_policies.py`, `tests/integration/test_recommendations.py` (questionnaires, runs per category, nothing-fits, validation, privacy and lead scope, staff runs, quote requests and lead reuse), authorization cases; web tests for answers, payload, display helpers and links.
- Docs: ADR-032, AI_DESIGN §A implementation status, API_SPECIFICATION §0, DATABASE_DESIGN §0, SECURITY R29–R32.

**Verification status:** migration and SQL constraint script pass on PG16; the engine's 77 unit checks pass here (golden scenarios and properties); 88 web unit tests and a stub-based type-check pass. `pytest`, `ruff`, `mypy`, `pnpm lint/typecheck/test` and the browser check run on the developer machine.

**Next:** step 6b — AI ticket triage (LLM layer with a fake provider for tests, safety rule, suggestions on tickets, works without an AI key).

### 2026-10-24 — Prompt 5, step 5b: service tickets and maintenance
**Built**
- DB (migration 0008): service tickets with evidence CHECKs and a protect trigger (never deleted, closed tickets fixed, customer/product/description/warranty check fixed); append-only timeline and parts used (one stock movement each); visits can serve a ticket or a maintenance task (one target per type, one open visit per ticket/task); maintenance tasks record done/skipped dates and skip reasons; ticket permissions and notification kinds. Verified up/down/up and 20 new hostile-data checks on PG16.
- API: raise tickets (customers for themselves, staff for a customer) with server-side warranty check, chargeability, priority and SLA deadline; list with open/unassigned/past-SLA filters and SLA state; detail with timeline (internal notes hidden from customers), parts (prices hidden from technicians) and visits; assign, start, hold, resume, resolve, close (with or without a fix), confirm, reopen; comments and internal notes; parts from free stock; admin priority/charge changes; service visits from a ticket. Maintenance: due list, book a visit, skip a round; maintenance and service visits have their own checklists, and completing a maintenance visit plans the next one. Sales can see service and maintenance visits.
- Web: Service tickets list ("My service requests" for customers, "My tickets" for technicians) with views and priority filter; "Report a problem" / New ticket form (customer picker and product for staff, safety warning); ticket page with role-aware actions, timeline and reply box (internal note toggle for staff), parts dialog, assign, priority/charge, book visit; Maintenance page (to book, booked, done, skipped) with Book and Skip; product page: Report a problem, Book maintenance visit, service requests list; job page shows the problem or maintenance task; technician dashboard shows open tickets; customer dashboard links to service requests.
- Tests: `tests/integration/test_tickets.py` (raising, warranty/chargeable, phone tickets, customer limits, validation, scoping, full workflow and timeline, assignment and assignee-only work, reopen, close without fix, filters, internal notes, parts and stock, priority/charge changes, service visits and their checklist, maintenance book/cancel/complete/skip/revisit, permissions); `tests/unit/test_ticket_rules.py`; authorization cases; web tests for the ticket list URL state, SLA wording, timeline wording and the ticket form.
- Docs: ADR-031, API_SPECIFICATION §0, DATABASE_DESIGN §0, SECURITY roles and R25–R28.

**Verification status:** migration and SQL constraint script pass on PG16; ticket and warranty rules exercised here; 76 web unit tests and a stub-based type-check pass. `pytest`, `ruff`, `mypy`, `pnpm lint/typecheck/test` and the browser check run on the developer machine.

**Next:** step 6 — recommendations, AI triage, analytics and the end-to-end scenario.

### 2026-10-23 — Prompt 5, step 5a: installation
**Built**
- DB (migration 0007): visits with crew and an exclusion constraint against double booking (crew windows copied from the visit by triggers), one open installation per order, finished visits fixed; installed products, serial numbers (unique, normalised, no more than units), append-only warranties, maintenance schedules; product maintenance interval/task; `JB-` job numbers; permissions `appointment:read/write/work`, `asset:read` granted by the migration; notification kinds. Verified up/down/up and 23 new hostile-data checks on PG16. Models now declare all indexes from earlier migrations too (no `alembic check` drift).
- API: technicians with availability; book / move / cancel visits (sales for their orders, admin all); technician on the way / start / complete / needs another visit; completion issues stock, registers products with serials, warranties and maintenance dates and marks the order installed in one transaction; order installation summary; installed products list/detail with warranty state; close order when installed and fully paid; scheduled orders cannot be cancelled before their visit. Products accept a maintenance interval and task.
- Web: Jobs (staff: all visits with filters; technician: "My jobs") and a job page built for phones — on my way, start, complete (checklist + serial numbers + notes), needs another visit, move, cancel, map and call buttons; "Book installation" dialog on the order page with technician availability; installation card on orders (customers see their visit); Close order; Installed products / My products with warranty and next maintenance; technician dashboard shows the next jobs; customer dashboard links to products; product form has maintenance fields.
- Seed: second technician (`tech2@voltline.test`) and maintenance intervals for kits and purifiers (only filled in where empty).
- Tests: `tests/integration/test_installation.py` (booking and notifications, double booking incl. two simultaneous requests, back-to-back visits, readiness, validation, scoping, reschedule with crew change and version check, cancel, full installation with stock/assets/warranty/maintenance/close, crew-only work, checklist, serial rules, duplicate serial rollback, revisit and second visit, stale completion, customer products); `tests/unit/test_installation_rules.py`; order action and authorization cases; web tests for the jobs URL state, booking form (IST), completion payload and products filter.
- Docs: ADR-030, API_SPECIFICATION §0, DATABASE_DESIGN §0, SECURITY role summary and R21–R24.

**Verification status:** migration and SQL constraint script pass on PG16; pure rules exercised here; 68 web unit tests and a stub-based type-check pass. `pytest`, `ruff`, `mypy`, `pnpm lint/typecheck/test` and the browser check run on the developer machine.

**Next:** step 5b — service tickets (warranty check, SLA, assignment, timeline, parts used) and booking maintenance visits.

### 2026-10-22 — Prompt 5, step 4: orders and payments
**Built**
- DB (migration 0006): payments can never be deleted or edited, only voided (with who/when/why); deferred check that `orders.amount_paid` equals recorded payments; cancellation timestamps/actor, cancelled orders must be unpaid; notification kinds. Verified up/down/up and new hostile-data checks on PG16.
- API: paginated order list (status, derived payment status, search); order detail with payments, stock reservation per line and the caller's `actions`; record payment (no card data, not future-dated, idempotent, notifies the customer, receipt email queued); void payment (admin); cancel (admin, only when unpaid, notifies customer and owner); retry stock reservation for orders waiting for stock.
- Web: Orders list ("My orders" for customers) and order page with items, stock status, totals, paid and balance due, payment history (voided payments struck through with reason), Record payment dialog (idempotency key per attempt, quick "full balance"), Void and Cancel dialogs with reasons, "Try to reserve stock", printable statement. Accepting a quotation opens the new order; quotation and lead pages link to their order; navigation entry enabled.
- Tests: `test_orders.py` (detail, scoping, partial/full payments, dates, rejected fields, customers cannot pay, notifications/outbox, voiding, cancellation rules, stock retry, listing filters, database guarantees), `tests/unit/test_order_rules.py`; web tests for list URL state and the payment form.
- Docs: ADR-029, API_SPECIFICATION §0, DATABASE_DESIGN §0, SECURITY R13 (updated) and R20.

**Verification status:** migration and SQL constraint script pass on PG16; ruff clean; 55 web unit tests and a stub-based type-check pass here. `pytest`, `mypy`, `pnpm lint/typecheck/test` and the browser check run on the developer machine.

**Next:** step 5 — installation and service (technician appointments, job status, warranties, service tickets).

### 2026-10-21 — Prompt 5, step 3: quotations end to end
**Built**
- DB (migration 0005): revision integrity (one revision in preparation and one in front of the customer per number; revision ⇔ parent CHECK), status evidence CHECKs (sent_at, approved_at, rejection reason, decided_at), validity/number/lead frozen after sending, quotation notification kinds. Verified up/down/up and new hostile-data checks on PG16.
- API: `POST /quotations/preview` (server-calculated totals, nothing saved); `PATCH /quotations/{id}` (drafts only, optimistic locking, lines re-priced); `return-to-draft`; `revise` (same number, re-priced today, owner kept; sending it supersedes the old revision); paginated, filtered, searchable list with `is_expired`; detail with customer, lead, revisions, order link and the caller's allowed `actions`; notifications for approval requests, approvals, sending and customer decisions; email queued in the outbox on send.
- Web: Quotations list (filters in the URL, customer view "My quotations"), new/edit form with customer and product search and live **server** totals, detail page with role-aware actions (submit, approve, back to draft, send, revise, accept, reject with reason), revisions panel, expiry/approval/rejection notices, print view (browser "Save as PDF"). Lead page: "Create quotation" and linked quotation numbers. Navigation entry enabled; customer dashboard links to quotations.
- Tests: `test_quotations.py` (pricing, tampering, editing, approval round trip, revisions, expiry by moving the clock, listing/scoping, actions, notifications, outbox); `test_sales.py` updated for the paged list and frozen validity; web tests for list URL state, form validation, payload shape and money display.
- Docs: ADR-028, API_SPECIFICATION §0, DATABASE_DESIGN §0, SECURITY R17–R19.

**Verification status:** migration + SQL constraint script pass on PG16; ruff clean; 49 web unit tests and a stub-based type-check pass here. `pytest`, `mypy`, `pnpm lint/typecheck/test/build` and the browser check must run on the developer machine.

**Next:** step 4 — orders and payments screens (order list/detail, record payment with idempotency, cancellation), then installation & service.

### 2026-10-15 — Prompt 5, step 2: CRM leads on the database
**Built**
- DB (migration 0004): lead numbers, city, notes, requirement status, activity/contact timestamps, conversion link with CHECK "won ⇒ order", closed-at consistency, append-only activity history, `lead` document numbers, `lead_assigned` notifications. Verified up/down/up + hostile-data checks on PG16.
- API `/leads`: list (filters, search incl. phone digits, sort by server-side score, paging), detail (score reasons, history, quotations, converted order), create (customer matching), edit (optimistic locking), status rules, assignment/claiming with notifications, activities with follow-ups, dashboard summary (own vs team, won order value).
- Sales integration: sending a quotation for a lead → Quoted; accepting it → Won + converted order.
- Rule-based score moved to the server (`app/ai/leadscore/rules.py`, Python + SQL, parity tested).
- Web: leads list/detail/new use the API; status dialog offers only allowed moves; claim button; conversion card; dashboard from `/leads/summary`; demo data, demo banner and client-side scoring removed. Dev indicator moved; inventory actions header aligned.
- Seed: 10 demo leads (only into an organisation without leads).
- Tests: `test_leads.py` (creation, validation, visibility, claiming, transitions, history, optimistic locking, filters, score parity, conversion, summary scoping); web tests for API mapping, transitions and URL state.

### 2026-10-15 — Prompt 5, increment 1: sign-in, catalogue and inventory
**Built**
- DB (migration 0003): category specification schemas; product installation details, low-stock alert level, images table; in-app notifications; search indexes. Verified up/down/up and hostile-data checks on PostgreSQL 16.
- API: categories CRUD with attribute schemas; product create/update (optimistic locking)/archive/restore; specification validation; catalogue search, filters (price, availability, installation, specifications), sorting and pagination; product detail by id or slug; price history; stock overview per product and location; movement history; low-stock alerts (on threshold crossing, to admins, in the same transaction); notifications (own only).
- Web: real sign-in page and session (demo role switcher removed), sign-out, permission-aware navigation, notifications bell and page; Products list/detail/create/edit, Categories with attribute editor, Inventory (stock levels, receive/adjust dialogs, movement history), low-stock card on dashboards.
- Tests: `test_catalog.py`, `test_stock_views.py`, `tests/unit/test_specs.py`, extended route-security list; Vitest for product query/form/schema models, inventory URL state and validation, login redirect safety.
- Docs: ADR-023…026, API_SPECIFICATION §0, DATABASE_DESIGN §0, SECURITY §3 + R15/R16.

**Verification status:** ruff clean, SQL migration + constraint script pass on PG16, web unit tests (40) and a stub-based type-check pass here. `pytest`, `mypy`, `pnpm lint/typecheck/build` must be run on the developer machine.

**Next:** increment 2 — leads move from browser demo data to the database (assignment, status rules, interactions, follow-ups, notes, conversion tracking).

### 2026-10-14 — Database, authentication and RBAC (Prompt 4)
**Built**
- Migration `0002_core_schema` (26 tables, named PK/FK/unique/check constraints, partial unique indexes, append-only and frozen-quotation triggers, generated `balance_due`). Verified on PG16: upgrade → downgrade → upgrade, plus `tests/sql/constraints_check.sql` (hostile data + a two-session stock race).
- Auth: register (customers only), login/logout, `/auth/me`, forgot/reset password, argon2id, server-side sessions (ADR-020), CSRF guard, rate limiting, staff user admin (create, change role, deactivate) with session revocation and last-admin protection.
- RBAC: permission matrix in code synced to DB; route-level `require()` on every non-public route; record-level policies (404 for out-of-scope records).
- Catalogue (price history, optimistic version), inventory (receipts, adjustments, locked reservations), customers (duplicate detection), quotations (snapshots, discount approval, state machine), accept → order (idempotent, all-or-nothing stock), cancel (releases stock), payments (idempotency key, overpayment guard). Audit records on sensitive actions.
- Seed script for demo users and products.
- Tests: `test_auth.py`, `test_authorization.py`, `test_sales.py`, `test_inventory.py`, `test_db_constraints.py`, unit tests for passwords, tokens, CSRF, rate limiter, pricing, transitions. CI now also runs the SQL constraint script.
- Docs: SECURITY §2–3 rewritten + §9 residual risks; ADR-020/021/022; DATABASE_DESIGN §0; API_SPECIFICATION §0.

**Verification status:** verified on the developer machine (Windows + Neon) on 2026-10-15: 150/150 tests pass (one test hit a transient Neon connection drop and passed on re-run), ruff, mypy (after 4 type fixes) and import-linter all clean. Full suite takes ~13 min against remote Neon.

**Next:** run the suite locally and fix failures → connect the frontend login and sales screens to the real API → remaining UI pages.

### 2026-10-14 — Frontend vertical slice: app shell + sales CRM

**Built**
- Brand: Voltline mark (bolt in rounded square), wordmark, existing token palette.
- App shell (`/app`): role-aware sidebar with section groups, roadmap-phase badges on not-yet-built modules (disabled with explanation), mobile drawer (Escape/overlay close), sticky top bar with global lead search, skip link, breadcrumbs, demo role switcher (Admin / Sales / Technician / Customer) clearly marked until Phase 1 auth.
- Demo data banner with "Reset demo data" (confirmation dialog, admin/sales only).
- Dashboard: role-aware — sales executives see their own pipeline, admins the team; KPI cards (open pipeline value summed exactly in paise, hot leads, overdue follow-ups, 90-day win rate) with drill-down links; open-leads-by-stage bar list; new-leads-per-week column chart; overdue and highest-priority lists; team table. Technician/customer roles get an honest "arrives in Phase 3/4" state.
- Leads list: search (debounced; name/phone/city/lead no.), status/interest/owner filters, overdue toggle, sortable columns with `aria-sort`, pagination, filters persisted in the URL, empty/filtered-empty/loading/error states, live result count for screen readers.
- New lead form: validation on blur and submit (Indian mobile normalisation, email, money, follow-up not in past), error summary, focus moves to first invalid field, double-submit guard, toast + redirect on success.
- Lead detail: details, call/mailto links, activity timeline, log-activity form (blocked on closed leads), change-status dialog (lost requires reason; open requires follow-up date — mirrors DB constraints), owner card (admin reassign / sales "assign to me"), transparent score card ("Why this score?", rule-based, versioned rules).
- Reusable components: Dialog (native), Input/Select/Textarea/Checkbox/Label, FormField (label/hint/error wiring), DataTable + Pagination, KpiCard, SearchInput, BarList + ColumnChart (with screen-reader tables), Timeline, StatusBadge (lead statuses), EmptyState/ErrorState/AccessDenied, Skeleton, Toasts (aria-live), PageHeader + breadcrumbs.
- Data layer: `LeadsRepository` interface + `DemoLeadsRepository` (deterministic seeded data, localStorage persistence with in-memory fallback, simulated latency, change notifications), pure `queryLeads`, `scoreLead`, validation, URL state, exact `sumMoney` (BigInt paise).

**Verification in this session** (registries still blocked — no npm install possible)
| Check | Result |
|---|---|
| Strict `tsc` over all frontend source with typed stubs for React/Next/lucide/cva (`noUnusedLocals`, `noUncheckedIndexedAccess`) | ✅ pass (2 stub-only artefacts on Checkbox `Omit<>` props) |
| 17 new Vitest unit tests (demo data rules, scoring, querying, validation, URL state, repository, money) executed via an offline Vitest shim | ✅ 17/17 pass |
| ESLint, Prettier, real `tsc`, real Vitest, `next build`, browser check | ❌ not run here — run on your machine (commands below) |

**To verify on your machine**
```
cd apps/web
npx pnpm format
npx pnpm lint
npx pnpm typecheck
npx pnpm test
npx pnpm build
npx pnpm dev   → open http://localhost:3000/app
```

**Placeholder behaviour (explicit)**
- All CRM data is synthetic demo data in the browser (banner says so). Live data requires the Phase 2 CRM API.
- Sign-in does not exist yet; the role switcher simulates roles. Permission checks use the real permission map.
- Sidebar items for Quotations, Orders, Products, Inventory, Service tickets, Technician workspace, Reports, Notifications and Settings are disabled with their roadmap phase.
- Public catalogue, product pages and the AI recommendation wizard are not built yet (next slice).
- No dark-mode toggle yet (tokens exist).

**Next recommended task**
Second UI slice: public catalogue + product detail + recommendation wizard (needs the Phase 1 catalogue API or a catalogue demo repository following ADR-019), then the customer portal shell.

### 2026-10-14 — Phase 0 foundation

**Completed**
- Backend (`apps/api`): FastAPI app factory; module package skeleton for every planned module (including `ai/*`); Pydantic settings with environment validation (production guards: no local DB, https-only CORS, no SQL echo) and provider-URL normalisation; async SQLAlchemy engine/session + declarative base with naming conventions; Alembic async env + baseline migration (citext, pg_trgm, btree_gist); RFC 9457 error contract (`AppError` hierarchy, validation/HTTP handlers, last-resort 500 in middleware); request-id middleware with structured access logs (structlog, JSON in prod, secret-key redaction); `/api/v1/health/live` and `/api/v1/health/ready` (DB ping with timeout + migration-head check); Decimal money helpers + Pydantic `Money` type (rejects floats, serialises as string); cursor/offset page schemas.
- Backend tooling: ruff (incl. bandit, async, timezone rules), mypy strict + pydantic plugin, import-linter contracts (core independent of features; AI independent of HTTP), pytest + pytest-asyncio + coverage gate 80%, Dockerfile (non-root, locked deps), `.env.example`.
- Tests written: config/URL normalisation/production safety, money, error contract (problem shape, field paths, 404, hidden internals on 500, request-id reuse/replacement), health (liveness offline, readiness offline → 503, readiness migrated → 200, single migration head, OpenAPI path).
- Frontend (`apps/web`): Next.js App Router + TypeScript strict (`noUncheckedIndexedAccess`), Tailwind v4 + shadcn/ui (new-york, CSS variables) with design-system tokens (brand, semantic and status colours, light/dark), Inter/JetBrains Mono, shadcn Button/Card/Badge, `StatusBadge` domain component, typed API client (`apiRequest` → `ApiError` with Problem Details, timeouts, network errors), `/api/v1/*` rewrite to backend via server-only `API_INTERNAL_URL`, internal job routes shadowed (404), security headers, home page with live System Status card, route error boundary and 404 page; ESLint flat config, Prettier (+ Tailwind plugin), Vitest tests for the API client.
- Repo: root `.gitignore`, `.editorconfig`, `docker-compose.yml` (Postgres 16 + test DB init), `Makefile`, `.pre-commit-config.yaml` (gitleaks, ruff), `render.yaml`, GitHub Actions (`ci-api`, `ci-web`, `security`), Dependabot.
- Docs: CLAUDE.md commands/conventions updated; ADR-014…017 added; README quick start.

**Verification actually performed in this session** (registries were blocked — npm/PyPI unreachable, Docker daemon unavailable)
| Check | Result |
|---|---|
| Python syntax (`py_compile`) — all backend files | ✅ pass |
| Money helpers exercised with real Pydantic 2.13 | ✅ pass — **found and fixed a bug**: validators raised `TypeError`, which Pydantic does not convert to a 422 (would have been a 500) |
| DB URL normalisation logic | ✅ pass |
| Baseline migration SQL (extensions) applied and reverted on local PostgreSQL 16 | ✅ pass |
| Frontend API client: `tsc --strict` + runtime smoke test (success, problem error, allowed 503, network failure, non-JSON error) | ✅ pass |
| JSON / YAML / TOML config files parse | ✅ pass |
| `uv sync`, `uv lock`, `pnpm install` (lockfiles) | ❌ not run — registry blocked |
| ruff, mypy, import-linter, pytest | ❌ not run — dependencies not installable here |
| ESLint, Prettier, full `tsc`, Vitest, `next build` | ❌ not run — dependencies not installable here |
| `alembic upgrade/downgrade/check` via Alembic | ❌ not run (SQL verified directly with psql instead) |

**To finish Phase 0 verification (on your machine)**
```bash
docker compose up -d db
cd apps/api && uv sync && cp .env.example .env && uv run alembic upgrade head
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports && uv run pytest --cov
cd ../web && pnpm install && pnpm lint && pnpm format:check && pnpm typecheck && pnpm test && pnpm build
git add apps/api/uv.lock apps/web/pnpm-lock.yaml && git commit -m "chore: add dependency lockfiles"
```
Fix anything these report before starting Phase 1. Likely small items: `ruff format` reflowing a few lines, lint-rule nits, and dependency version ranges resolving to newer majors (e.g. if Next.js/ESLint config package APIs differ from what was written).

**Unresolved / known limitations**
- Lockfiles (`uv.lock`, `pnpm-lock.yaml`) not yet generated; `uv sync --locked` / `pnpm install --frozen-lockfile` in CI will fail until they are committed.
- Dependency versions were chosen without registry access; ranges are conservative but must be confirmed by the first install.
- Content-Security-Policy header not yet set (needs nonce strategy with Next.js; planned with auth in Phase 1). Other security headers are set.
- Sentry not wired yet (no DSN; added at first deployment).
- Not deployed yet (needs your Vercel, Render and Neon accounts — see DEPLOYMENT.md).
- Local default DB credentials (`postgres:postgres`) exist only for local development; production settings reject local database hosts.

**Next recommended task**
1. Run the verification commands above and commit the lockfiles.
2. First deployment: create the Neon database, Render service (from `render.yaml`) and Vercel project (root `apps/web`, env `API_INTERNAL_URL`), confirm the System Status card shows "Ready" on the public URL.
3. Then Phase 1, starting with **tenancy + identity** (organisations, users, roles/permissions, auth) — everything else depends on it.

### 2026-10-14 — Architecture
- Created PRD, ARCHITECTURE, DATABASE_DESIGN, API_SPECIFICATION, AI_DESIGN, SECURITY, DEPLOYMENT, TEST_PLAN, DESIGN_SYSTEM, ROADMAP, DECISIONS, CLAUDE.md.

## Changed files (Phase 0)
```
.editorconfig .gitignore .pre-commit-config.yaml Makefile README.md CLAUDE.md
docker-compose.yml render.yaml infra/postgres/init/01-create-test-db.sql
.github/dependabot.yml .github/workflows/{ci-api,ci-web,security}.yml
apps/api/{pyproject.toml,.python-version,.env.example,.dockerignore,Dockerfile,README.md,alembic.ini}
apps/api/alembic/{env.py,script.py.mako,versions/20261014_0001_baseline_extensions.py}
apps/api/app/{main.py,models_registry.py}
apps/api/app/core/{config,db,errors,logging,middleware,money,request_context,schemas}.py
apps/api/app/api/{deps.py,v1/router.py}
apps/api/app/health/{router,schemas,service}.py
apps/api/app/<module>/__init__.py  (tenancy, identity, catalog, inventory, crm, sales,
    fieldservice, support, engagement, reporting, audit, jobs, ai/{recommender,leadscore,
    triage,assistant,llm})
apps/api/tests/{conftest.py,unit/test_config.py,unit/test_money.py,unit/test_errors.py,
    integration/test_health.py}
apps/web/{package.json,tsconfig.json,next.config.ts,postcss.config.mjs,eslint.config.mjs,
    vitest.config.ts,components.json,.prettierrc.json,.prettierignore,.env.example}
apps/web/src/app/{layout.tsx,page.tsx,error.tsx,not-found.tsx,globals.css,
    api/v1/internal/[[...slug]]/route.ts}
apps/web/src/components/ui/{button,card,badge}.tsx
apps/web/src/components/domain/status-badge.tsx
apps/web/src/features/system-status/system-status-card.tsx
apps/web/src/lib/utils.ts
apps/web/src/lib/api/{client,errors,health,types}.ts (+ client.test.ts, errors.test.ts)
docs/{PROGRESS,DECISIONS}.md
```

## Blockers / risks being watched
| Risk | Impact | Mitigation |
|---|---|---|
| Slow, flaky test suite against remote Neon (45–90 s per DB test, DNS drops) | Slow feedback | **Resolved 2026-10-26:** tests run against a local PostgreSQL 16 (Windows installer, port 5433); `TEST_DATABASE_URL` points there, the app keeps using Neon. 115 field-service/support/authorization tests in 3 min |
| Security gaps listed in SECURITY §9 | See table there | Tracked per phase |
| Free-tier cold starts / DB expiry | Demo looks broken | Neon DB; cold-start UI; optional paid instance (P1) |
| Scope too large for timeline | Unfinished project | Phase-by-phase deployment; documented cut line in ROADMAP |
| Recommender rules not realistic | Weak credibility | Validate golden scenarios with an installer/business owner |
| LLM cost/availability | AI features fail | Budgets, rate limits, fallbacks, FakeLLM in tests |
| Async SQLAlchemy pitfalls | Bugs, N+1 | `lazy="raise"`, explicit loading, integration tests |

## Incident log
- **2026-10-25 — integration tests "hung" at 64% (steps 5a/5b).** Cause 1: five `dict(<Result>.tuples())` calls in the field-service and support services. `dict()` treats a SQLAlchemy result as a mapping (it has `.keys()`) and fails with `TypeError`, so every visit and asset detail returned 500; mypy does not catch it. Fixed with `.tuples().all()`. Cause 2: the console log renderer formatted each 500's traceback with rich (local variables included), taking about 80 s per error, so a run of failing tests looked frozen. It now uses plain tracebacks, which also keeps request locals out of the logs. Safeguards added: pytest `faulthandler_timeout`, a timeout on the test-database migration, and the test migration pinned to `TEST_DATABASE_URL` even when `.env` sets `DATABASE_URL_MIGRATIONS`. Lesson: a slice is not verified until its integration tests have run end to end and the log has been read.
