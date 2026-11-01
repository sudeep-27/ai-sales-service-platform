# Progress Log

Update at the end of every working session: what changed, what's next, blockers.

## Current phase
**Core business workflows (Prompt 5), built in six increments:** (1) sign-in + catalogue & inventory ✅, (2) CRM leads ✅, (3) quotations ✅, (4) orders & payments ✅, (5) installation (5a ✅) & service (5b ✅), (6) recommendations (6a ✅), AI triage (6b ✅), analytics (6c ✅) and the end-to-end scenario (6d ✅). **Prompt 5 complete.** Now: first push to GitHub (CI), then deployment. README rewritten for the finished scope; `.gitignore` also ignores saved command output (`*.log`, `apps/*/*.txt`).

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
| 6 Assistant | ⏳ |
| 7 Reporting & polish | 🟡 Business reports page verified on the developer machine (step 6c); polish later |

## Log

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
