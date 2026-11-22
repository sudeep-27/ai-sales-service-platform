# Architecture Decision Records

Format: Context → Decision → Consequences. Status: Proposed / Accepted / Superseded.

## ADR-001 Modular monolith backend — Accepted
**Context:** Single developer, low traffic, strong transactional coupling (quote → order → stock).
**Decision:** One FastAPI service with enforced module boundaries (`import-linter`); AI as a logical module.
**Consequences:** Simple deploys and ACID transactions. Extraction of `ai` later is possible because it is accessed through interfaces.

## ADR-002 Same-origin API via Next.js rewrites — Accepted
**Context:** Frontend on Vercel and backend on Render are different domains; cross-site cookies are increasingly blocked, and storing tokens in `localStorage` exposes them to XSS.
**Decision:** Browser calls `/api/*` on the Vercel domain; Next.js rewrites to Render. Auth uses httpOnly cookies set by the backend.
**Consequences:** First-party cookies, no CORS in the normal path. Adds one network hop (acceptable). Alternative (custom domain `app.x.com` + `api.x.com`) also works and can replace this later if a domain is bought.

## ADR-003 Custom auth in FastAPI instead of a hosted provider — Accepted (revisit; token format superseded by ADR-020)
**Context:** Hosted auth (Clerk, Auth0, Supabase Auth) reduces risk but hides learning value and adds vendor coupling; the brief expects backend security engineering.
**Decision:** Implement email/password auth with argon2id, short JWT + rotating hashed refresh tokens.
**Consequences:** More code to test; security tests mandatory (see SECURITY). If phone OTP/social login becomes a priority, re-evaluate a provider.

## ADR-004 Multi-tenant-ready schema from day one — Accepted
**Context:** Goal to support other businesses later.
**Decision:** `organization_id` on every business table, tenant-scoped uniqueness; tenant derived from the authenticated user. Single org in MVP; no self-serve signup.
**Consequences:** Small upfront cost, avoids a painful retrofit. Postgres Row-Level Security considered and deferred (adds complexity with async pooling); application-level scoping + tests in MVP.

## ADR-005 Product specifications as validated JSONB — Accepted
**Context:** Solar, CCTV and purifier products have different attributes; new categories must not require schema changes.
**Decision:** `attribute_definitions` per category + `products.specifications JSONB` validated against them on write; GIN index for filtering.
**Rejected:** EAV (slow, weakly typed queries); table per category (migration per new category).
**Consequences:** Flexible; recommendation rules reference attribute keys, so key renames need a migration script.

## ADR-006 UUIDv7 primary keys + separate document numbers — Accepted
**Decision:** UUIDv7 ids (non-enumerable, time-ordered); human document numbers from a locked per-org/year sequence table (gapless-enough for business use).

## ADR-007 Money as NUMERIC/Decimal/string — Accepted
**Decision:** `NUMERIC(12,2)` in DB, `Decimal` in Python with explicit quantize/ROUND_HALF_UP, strings in JSON, `Intl.NumberFormat` only for display in the frontend. Frontend never computes authoritative totals.

## ADR-008 No Celery/Redis in MVP — Accepted
**Decision:** Transactional outbox + scheduled job endpoints triggered by GitHub Actions/Render Cron; FastAPI BackgroundTasks for best-effort immediacy.
**Revisit when:** multiple API instances, long jobs, or high message volume.

## ADR-009 Rule-based recommender; ML only with data — Accepted
**Decision:** Hard filters + weighted scoring with stored explanations and versioned rules. No ML claims until real outcome data exists and an evaluation shows benefit.

## ADR-010 LLM behind a provider-agnostic interface with tool-grounding — Accepted
**Decision:** `LLMClient` protocol; assistant answers only via tool results; numbers verified by an output guard; UI renders prices from data, not model text.

## ADR-011 Object storage on R2/S3, not Render disk — Accepted
**Context:** Render instance filesystems are ephemeral.
**Decision:** S3-compatible storage with presigned URLs.

## ADR-012 Database host: Neon (default) instead of Render free Postgres — Proposed
**Context:** Render's free Postgres has had a limited lifetime; the project needs a persistent live demo.
**Decision:** Neon free tier by default (also enables DB branching); Render paid Postgres acceptable if budget allows.

## ADR-013 Async SQLAlchemy — Accepted
**Decision:** async engine (asyncpg) to match FastAPI async endpoints and SSE streaming; Alembic uses a sync driver for migrations.
**Trade-off:** slightly more complex session handling and lazy-loading pitfalls (mitigated: `lazy="raise"` on relationships, explicit `selectinload`).
**Amended by ADR-014:** Alembic also uses asyncpg (not a separate sync driver).

## ADR-014 Alembic runs on the async driver — Accepted (Phase 0)
**Context:** ADR-013 assumed a sync driver (psycopg) for migrations, which means a second PostgreSQL driver to install, configure and keep URL-compatible.
**Decision:** Alembic's `env.py` uses `create_async_engine` + `run_sync` with asyncpg. Provider URLs (`postgres://…?sslmode=require`) are normalised to `postgresql+asyncpg://…?ssl=require` in settings.
**Consequences:** One driver, one URL format. Tests run Alembic in a subprocess because its env calls `asyncio.run`.

## ADR-015 Unexpected exceptions handled in request middleware — Accepted (Phase 0)
**Context:** Starlette sends handlers for `Exception` to its outermost middleware, outside our request-id middleware, so 500 responses would lose the request id header.
**Decision:** `RequestContextMiddleware` (pure ASGI) catches unexpected exceptions, logs the traceback and returns a Problem Details 500. Expected errors (`AppError`, validation, HTTP) use FastAPI exception handlers.

## ADR-016 Readiness returns a structured body, not Problem Details, on 503 — Accepted (Phase 0)
**Decision:** `/health/ready` returns `ReadinessResponse` with per-check results for both 200 and 503, so monitors and the status card can show which dependency failed. All other errors use Problem Details. Render's deploy health check uses `/health/live` so a database blip does not restart the service.

## ADR-017 Frontend app in apps/web without a pnpm workspace (for now) — Accepted (Phase 0)
**Decision:** `apps/web` is a standalone pnpm project (own lockfile), which keeps Vercel's "root directory = apps/web" setup trivial. A workspace is introduced when `packages/api-client` is generated (Phase 1). Until then API types are hand-written in `src/lib/api/types.ts`.


## ADR-018 Native accessible primitives instead of new UI dependencies — Accepted (Phase 3 UI slice)
**Context:** The UI slice needs dialogs, selects, tables, charts and toasts. The usual shadcn/ui route adds Radix packages, TanStack Table and a chart library. Package registries were unreachable while building, and every dependency adds bundle size and upgrade work.
**Decision:** Build these as shadcn-style components (same file layout, `cn()`, cva variants, design tokens) on native elements: `<dialog>` (focus trap, Escape, inert background built in), native `<select>`, semantic `<table>` with `aria-sort`, SVG/CSS charts with screen-reader data tables, and a small toast provider with an `aria-live` region.
**Consequences:** Zero new runtime dependencies; strong accessibility by default. Native `<select>` cannot show rich options (icons, search); if a combobox is needed later, add the specific Radix/cmdk primitive and record it here. Charts are deliberately simple; adopt a chart library only when a view needs interactions they cannot provide.

## ADR-019 Repository interface with a clearly-labelled demo data source — Accepted (Phase 3 UI slice)
**Context:** The frontend is being built before the CRM API (Phase 2). Hard-coding mock data into components would have to be ripped out later, and could be mistaken for live data.
**Decision:** UI talks only to `LeadsRepository`. `DemoLeadsRepository` implements it with deterministic synthetic data in the browser (localStorage, simulated latency) and the app shell shows a permanent "Demo data" banner with a reset action. The API repository will implement the same interface against `/api/v1/leads`.
**Consequences:** Swapping to live data changes one provider, not the pages. Query shape (filters, sort, page) already matches the planned API. Demo data never leaves the browser and is never used in production builds once the API exists.
---

## ADR-020 Server-side opaque sessions instead of JWT access/refresh tokens — Accepted (Phase 1)
**Context:** ADR-003 planned a 15-minute JWT plus rotating refresh tokens. The browser talks to the API same-origin (ADR-002), every request already hits Postgres, and the requirements demand immediate effect when a user logs out, is deactivated or changes role.
**Decision:** Login creates a row in `user_sessions` and sets a 256-bit random token in an httpOnly, SameSite=Lax cookie; the database stores only its SHA-256. Each request resolves the session (one indexed lookup) and loads the role's permissions. Absolute expiry 14 days, idle expiry 72 hours.
**Consequences:** Revocation is instant and simple (delete/mark the row) — no refresh rotation, reuse detection or signing-key management. Costs one DB lookup per request (acceptable at this scale; cacheable later). Not suited to third-party API clients; if a public API is needed, add separate scoped API keys rather than reusing session cookies. CSRF protection is required because cookies are sent automatically (see SECURITY §2).

## ADR-021 Core schema migration written as reviewed SQL, models kept in sync — Accepted (Phase 1)
**Context:** The schema relies on features Alembic autogenerate does not express well: triggers (append-only tables, frozen quotations), partial unique indexes, `citext`, trigram GIN indexes, generated columns and named CHECK constraints.
**Decision:** `20261014_0002_core_schema.py` contains plain SQL, split statement by statement (asyncpg cannot run several commands in one prepared statement). SQLAlchemy models declare the same constraint names; `alembic check` in CI detects drift in what autogenerate can see; `tests/sql/constraints_check.sql` (run in CI with psql) and `tests/integration/test_db_constraints.py` prove the database itself rejects bad data.
**Consequences:** Reviewable, exact DDL. Drift in triggers or partial indexes is not detected by `alembic check`, so changes to them must come with a test.

## ADR-022 Concurrency: pessimistic row locks for stock and conversions, optimistic versions for edits — Accepted (Phase 1)
**Decision:** Stock changes lock `stock_levels` rows with `SELECT … FOR UPDATE` in `product_id` order (no deadlocks) and reserve **all-or-nothing**. Quotation acceptance locks the quotation row; `UNIQUE(orders.quotation_id)` is the backstop against duplicate orders, and a replayed accept returns the existing order (200). Payments accept an `Idempotency-Key`. Price edits use a `version` column and fail with `VERSION_CONFLICT` on stale data.
**Consequences:** Correct under concurrent requests (tested with parallel requests against Postgres). Locks are short (single transaction per request). If stock is short, the order is created as `awaiting_stock` without partial reservations.

## ADR-023 Category-defined product specifications, validated by the API — Accepted (Prompt 5, increment 1)
**Context:** ADR-005 chose validated JSONB for specifications. Products in different categories need different attributes, and customers must filter by some of them.
**Decision:** Each category stores a `spec_schema` (key, label, type number/text/yes-no/choice, unit, options, required, filterable). The API validates product specifications against it on every write and only allows catalogue filters on attributes marked filterable. A schema change that would invalidate existing products is refused (`SCHEMA_IN_USE`).
**Consequences:** No schema migrations to add an attribute; filtering uses JSONB containment and range casts guarded by `jsonb_typeof`. Values are not typed by the database, so the API is the single writer of specifications.

## ADR-024 Product images as https links until object storage exists — Accepted (temporary)
**Context:** ADR-011 plans uploads to R2/S3; no bucket is configured yet.
**Decision:** Catalogue managers attach images by `https://` URL with mandatory alt text (max 8). The browser loads them with `referrerPolicy="no-referrer"` and a plain `<img>` (next/image would need every host allow-listed).
**Consequences:** Image hosts can see viewers' IP addresses, and images can disappear if the host removes them. Replace with signed uploads when ADR-011 is implemented; the `product_images` table stays the same.

## ADR-025 In-app notifications table, written in the business transaction — Accepted (Prompt 5, increment 1)
**Decision:** Alerts (low stock now; follow-ups and tickets later) are rows in `notifications`, one per recipient, inserted in the same transaction as the change that caused them. Low-stock alerts fire only when availability **crosses** a product's alert level, not on every change while it stays low. The UI polls the unread count once a minute.
**Consequences:** No lost or phantom alerts; no websocket infrastructure. Email/SMS delivery will reuse the outbox (ADR-008) later. Polling adds one light query per open tab per minute.

## ADR-026 Real sign-in replaces the demo role switcher — Accepted (Prompt 5, increment 1)
**Decision:** The web app reads the user from `/api/v1/auth/me`; unauthenticated visitors to `/app` are sent to `/login?next=…` (only `/app…` paths are accepted as `next`). Navigation and buttons follow the permission list returned by the server, which still enforces every rule itself. The leads screens keep their labelled demo data until increment 2.

## ADR-027 Leads are won only through an accepted quotation; scoring runs on the server — Accepted (Prompt 5, step 2)
**Context:** Conversion figures must be trustworthy, and a lead score that only the browser can compute cannot sort a paginated list.
**Decision:** Salespeople move leads manually between open stages and to "lost" (with a reason); "won" is set only by quotation acceptance, which links `converted_order_id` (database CHECK). Sending a quotation for a lead moves it to "quoted". The rule-based score lives in `app/ai/leadscore/rules.py` twice — a Python function that returns reasons for the detail page and an equivalent SQL expression used for sorting and dashboard counts — and an integration test asserts they agree. The browser no longer computes scores.
**Consequences:** Win rates and "won value" come from real orders. A sale agreed outside the system must still go through a quotation to count. Changing a scoring rule means editing both forms (the parity test catches drift).

## ADR-028 Quotation revisions, server-side preview, expiry on read, browser printing — Accepted (Prompt 5, step 3)
**Context:** A sent quotation must never change (rule 6), yet customers negotiate. The form needs live totals, but the browser must not calculate money (rule 5). Quotations expire, but GET requests must not change data. A PDF is expected.
**Decision:**
- *Revisions:* "Create revision" copies products, quantities and discounts of a sent, expired or rejected quotation into a new draft with the **same number** and `revision + 1`, re-priced from today's catalogue and owned by the original salesperson. The customer keeps the old revision until the new one is **sent**, which marks older sent revisions `superseded` (no longer acceptable). Two partial unique indexes allow at most one revision in preparation and one in front of the customer per number; a CHECK ties `revision > 1` to `parent_quotation_id`.
- *Totals:* `POST /quotations/preview` prices unsaved lines on the server; the form shows its result and nothing else. Saving recalculates again. Request bodies reject any price, tax or total field (422).
- *Editing:* only drafts are editable (`PATCH` with optimistic `version`, full replacement of lines). Approved or pending quotations go "back to draft" first, which drops the approval.
- *Expiry:* a sent quotation past `valid_until` keeps status `sent`; every reader computes `is_expired` (and the list filter `expired`) from today's date in IST. Accepting it is refused (`QUOTE_EXPIRED`). The validity date is frozen by the trigger once sent.
- *Actions:* the detail response lists the actions the caller may take now (`actions`), so the UI shows only valid buttons; every action endpoint still checks permission, ownership and state.
- *Printing:* a print-friendly page plus the browser's "Save as PDF"; no server-side PDF library yet.
- *Communication:* sending notifies the customer's account (in-app) and queues an email in the outbox; approval requests notify admins; approvals and customer decisions notify the owning salesperson.
**Consequences:** History is complete (every revision is kept) and the customer can never accept an outdated offer. Totals shown before saving can differ from the saved ones only if a price changes in between — the saved quotation always wins. Emails are queued but not delivered until an outbox dispatcher exists (SECURITY R17). A designed PDF (letterhead, terms) remains future work.

## ADR-029 Payments are fixed records; payment status is derived; no gateway yet — Accepted (Prompt 5, step 4)
**Context:** An order must never become "paid" because someone clicked a button, card data must never be stored, and mistakes in recorded payments must be correctable without losing history.
**Decision:** Staff (admin or the owning salesperson) record money **after** it is received and checked: amount, method, optional reference, received date (not in the future). No card or bank credentials are accepted (unknown fields → 422). An `Idempotency-Key` (generated per attempt by the web app) makes double-clicks and retries record one payment. Payment status — unpaid, part paid, paid — is computed from `amount_paid`, which the database guarantees equals the sum of recorded payments (deferred constraint trigger). Payments are never edited or deleted (trigger); an admin **voids** a wrong or bounced payment with a reason, which lowers the paid amount in the same transaction. An order can be cancelled only when nothing is paid (database CHECK too); refunds happen outside the system. Orders waiting for stock can retry the all-or-nothing reservation. Statements are printed from the browser and are not tax invoices.
**Consequences:** Paid figures are trustworthy and auditable. Customers cannot pay online yet; adding a gateway later means a new payment source fed by the gateway's verified webhook (test mode first), not a client-side "paid" call. GST invoices remain future work.

## ADR-030 Installation visits: the database prevents double booking; completion is one transaction — Accepted (Prompt 5, step 5a)
**Context:** A technician must never be booked on two overlapping visits, even when two people book at the same moment. Completing an installation touches stock, the customer's installed products, warranties, maintenance plans and the order, and these must never disagree.
**Decision:**
- *Visits* (`appointments`) are booked for an order whose stock is reserved, with a crew of 1–5 technicians. The crew table holds a copy of the visit's time window, maintained only by database triggers, and a PostgreSQL **exclusion constraint** refuses overlapping active bookings per technician. The API checks first for a friendly message naming who is busy; the constraint is the guarantee (a simultaneous booking gets the same 409).
- *Order path:* booking moves an order `confirmed → scheduled`; cancelling the visit moves it back; starting moves it to `installing`; completing to `installed`; closing (only when fully paid) to `closed`. A scheduled order cannot be cancelled directly (cancel the visit first), so the visit, not the order, owns the technicians' time. Status changes go through the sales service; stock changes through the inventory service. Locks are taken order first, then visit.
- *Work:* only technicians on the crew (or an admin) change progress: on the way → in progress → completed or **needs another visit** (reason; order stays installing with stock reserved; the office is notified and books again). Finished visits are fixed records (trigger).
- *Completion:* every standard checklist step must be confirmed; serial numbers are normalised (upper case, no spaces) and unique per product. One transaction issues the reserved stock, registers one installed product per physical order line with its serials, a manufacturer warranty from the product's warranty months (last day = day before the anniversary) and the first maintenance date from the product's maintenance interval, completes the visit and marks the order installed.
- *Visibility:* technicians see only their visits (customer contact details and what to install, no prices); customers see their visits (crew names only) and installed products; sales see visits of orders they can see.
**Consequences:** Double booking and half-finished completions are impossible by construction. Booking maintenance and service visits reuses the same tables (step 5b). Photos and customer sign-off are not built yet (SECURITY R22); there is no undo for a completion (R24); visits longer than 12 hours are booked as several visits.

## ADR-031 Service tickets: server-decided warranty, priority and SLA; append-only timeline; one visit model — Accepted (Prompt 5, step 5b)
**Context:** Complaints need an owner, a deadline and a history that cannot be rewritten; whether the work is free depends on the warranty; technicians must not see prices; customers must not see internal notes; service and maintenance visits need the same no-double-booking guarantees as installations.
**Decision:**
- *Raising:* customers raise tickets for themselves (optionally about one of their installed products); staff raise them for a customer by phone, email or in person. The server checks the product's warranties on that day (manufacturer/installer beats AMC; nothing current = out of warranty), marks out-of-warranty work chargeable, picks the priority from the category (safety = P1) unless staff set one, and sets the deadline from configurable hours per priority. Customers cannot send priority or channel (rejected, not ignored).
- *Workflow:* open → assigned (admin) → in progress ⇄ on hold → resolved → closed (admin, or the customer confirming); resolved can be reopened by the customer or an admin (back to the technician, original deadline kept); open or assigned tickets can be closed without a fix with a reason. Only the assigned technician (or an admin) changes progress or records parts. The first staff action is the first response.
- *History:* every change and message is a `ticket_events` row (append-only); internal notes are flagged and filtered out for customers on the server. The description and the warranty check at creation are fixed by trigger.
- *Parts:* recorded while in progress, issued from free stock immediately through the inventory service (one movement per part, unique), priced at that day's catalogue price, chargeable if the ticket is. Charges are recorded by admins; collection is outside the system (SECURITY R26).
- *Visits:* service and maintenance visits are `appointments` like installations, so the crew exclusion constraint, the protect trigger and the technician workflow are shared. A CHECK ties each visit type to exactly one target. Each type has its own checklist; maintenance completion closes the task and plans the next one; cancel or "needs another visit" hands the task back. Completing a service visit does not resolve the ticket — the technician resolves it with notes.
- *Visibility:* admins and sales see all tickets; technicians those assigned to them or with a visit they are on (prices, charges and customer email hidden); customers their own.
**Consequences:** SLA reporting and warranty decisions are trustworthy because the client cannot influence them. AI triage (category/summary suggestions) and feedback after closure come in step 6 on top of this model. Business-hours SLA calendars and attachments are future work (R25, R27).

## ADR-032 Product recommendations: deterministic rules engine, stored runs, customer quote requests — Accepted (Prompt 5, step 6a)
**Context:** Customers and sales need to size a solar, CCTV or purifier system and see which products fit and why. There is no data to train a model on, and the recommendation must be explainable, reproducible and never invent facts.
**Decision:**
- *Engine:* `app/ai/recommender` is pure Python (no database or network): derive the need from the answers (e.g. kW from monthly units with 4.5 peak sun hours and 75% performance ratio; cameras from entrances and floor area; RO from TDS), apply hard filters with stored reasons, score the rest on weighted 0-1 factors (weights per category sum to 1), rank by score, then size fit, then price, then SKU, and explain every factor with a sentence built from the numbers. It is described everywhere as rule-based scoring, not a model. Assumptions and limits live in `rules.py` with `RULESET_VERSION`; each run stores the engine and ruleset versions with the answers and derived needs, so it can be explained and reproduced later.
- *Deviations from AI_DESIGN §A, because of the catalogue data:* solar kits are eligible between 85% and 150% of the size needed (a ±15% band would leave most requests with no match when kits come in whole kW); the purifier "running cost" factor is left out (no filter-cost data) and its weight shared out over technology fit and availability; CCTV audio and phone viewing are confirmed from product attributes when present and otherwise shown as "check with sales" warnings rather than exclusions.
- *Access:* runs need a signed-in account (`recommendation:run`: admin, sales, customer; not technicians). Anonymous visitors register as customers first; an anonymous flow would need rate limiting and abuse controls that are not built (SECURITY R29). Customers run for themselves only; staff may attach a run to a lead they can see (its customer comes with it) or to a customer. Sales see runs they made and runs on leads they can see; customers their own; admins all; others 404.
- *Storage:* `recommendation_runs` and `recommendation_items` (ranked products with their breakdown, or excluded products with reasons, price at the time). Triggers keep runs unchanged except linking a lead once and recording the quote request once; items are append-only.
- *Quote requests:* a customer's "Request a quote" creates an unassigned lead (source `recommendation`, follow-up tomorrow, top product price as the estimate, requirements complete) and notifies every admin and sales executive, or adds a note to their open lead in the same category and tells its owner. It is idempotent per run (row lock). Staff "Start quotation" opens the quotation form with the customer, lead and chosen product filled in; prices still come from the catalogue on the server.
- *Evaluation:* 33 hand-written golden scenarios (13 solar, 10 CCTV, 10 purifier) on fixture catalogues check the exact eligible set, the first choice and key exclusion reasons; property tests check determinism (any candidate order), budget monotonicity, hard limits and explanation completeness. These are rule-correctness tests written by the developer, not a measure of accuracy against an expert; a domain expert should review the scenarios (AI_DESIGN §A, PRD G3).
**Consequences:** Recommendations are instant, free and identical for the same answers, and every number on screen comes from the rules or the catalogue. Changing a sizing assumption is a code change with a version bump. Learned re-ranking is only worth considering after real quote-from-recommendation data exists.

## ADR-033 Ticket triage: safety rule first, AI optional with rule fallback, suggestions stored apart from the ticket — Accepted (Prompt 5, step 6b)
**Context:** Admins need a quick read of each complaint (what kind of problem, how urgent) and hazards must never wait in a queue. There may be no AI provider or budget, and AI must never block or silently change a ticket (CLAUDE.md rule 10).
**Decision:**
- *Safety rule (deterministic, not AI):* hazard phrases (sparks, smoke, burning smell, shock or "getting current", melting, short circuit, exposed wires, water near electrics, fire) raise a new ticket's automatic priority to P1 with a timeline entry by "System". A priority chosen explicitly by staff is kept. The same rule overrides any classifier: hazards ⇒ suggestion `safety` / `critical` (also a database CHECK on `ticket_triages`).
- *Classifier:* with `LLM_PROVIDER=anthropic` and a key, one Claude call with a forced tool whose input schema allows only the ticket categories and four urgencies (temperature 0, 10 s timeout, one retry). The complaint is redacted first (emails, phone-like runs of 10+ digits, long numbers, the customer's name) and wrapped in `<complaint>` tags as data. The answer is validated; anything outside the labels is rejected. Without a provider, or on any failure, a keyword classifier (phrases per category, heuristic confidence) is used and labelled rule-based, with the reason stored. Labels are the existing ticket categories (not AI_DESIGN's longer list) so a suggestion can be applied directly.
- *When:* the ticket is committed first. Rule-based triage then runs in the same request; AI triage runs after the response (background task, its own session) so customers never wait for the model. Admins can run it again.
- *Storage:* `ticket_triages` (append-only; newest is current) holds category, urgency, suggested priority, summary (an extract for rules, ≤ 40 words from the model), confidence, symptoms, safety terms, needs-review flag, source, model and prompt/rules version, fallback reason. `ai_interactions` (append-only) logs each provider call with the redacted prompt, response, tokens, latency and status. A monthly per-organisation token budget (`LLM_MONTHLY_TOKEN_BUDGET`) switches to rules when used up.
- *Decisions stay human:* suggestions are shown to staff only (never customers). Admins can apply one (category and priority, with timeline entries and an internal "suggestion applied" note) or change the category themselves; applied/overridden suggestions can later be counted from the timeline.
- *Evaluation:* `evals/triage_synthetic_v1.jsonl` (72 complaints, 8 per category, written by the developer — synthetic) and `python -m app.scripts.triage_eval [--llm]`. Keyword rules on it: accuracy 0.90, macro-F1 0.91, critical recall 1.00 (optimistic: same author for rules and examples). The AI model has not been measured here (no key in development); run the script with `--llm` before quoting any AI figure.
**Consequences:** Hazards are prioritised even with AI switched off; AI cost is bounded and every call is auditable. Knowledge-base troubleshooting suggestions (AI_DESIGN §C step 5) are not built because there is no approved KB yet; the scikit-learn classifier waits for ≥ 300 human-confirmed tickets.

## ADR-034 Business reports: one admin-only overview endpoint of read-only SQL aggregates; no forecast without history — Accepted (Prompt 5, step 6c)
**Context:** The owner needs to see sales, conversion, service levels and technician workload over time. The figures must be the same ones the rest of the system uses (no second set of rules in the browser), safe to show only to the right people, and honest about what the data can support.
**Decision:**
- *One endpoint* `GET /reports/overview?from=&to=` returns every section for a period of IST calendar days (default six calendar months to today, at most 24). The planned per-topic endpoints (sales-summary, pipeline, tickets-sla, technician-utilization) are folded into it: one page, one request, one consistent "as of" time.
- *Where the numbers come from:* `app/reporting` runs read-only aggregate queries over the other modules' tables (allowed for this module by ARCHITECTURE: "read-only aggregated queries"; it writes nothing). Money stays `Decimal` from SQL to JSON strings; monthly buckets are IST calendar months computed in SQL. Definitions mirror existing rules: SLA met = resolved or closed by `sla_due_at` (same as `support.states.sla_state`); "won" = accepted quotation (as lead conversion); salesperson credit = who prepared the accepted quotation. Figures that describe today (outstanding balance, open pipeline, tickets past deadline, open tickets per technician) are labelled as snapshots.
- *Who:* new permission `report:read`, admins only, checked on the endpoint. The PRD also lists "own performance" views for sales executives and technicians; those are not built here. Sales executives keep their own pipeline dashboard (step 2); technicians their jobs list.
- *Honesty rules:* rates are `null` (shown as "—") when there is nothing to divide by, never 0 %. Triage "agreement" is reported as agreement with staff, not accuracy. **No sales forecast:** the section reports how many months of order history exist against the 24 needed and shows none until a method has been back-tested (AI_DESIGN, forecasting is gated).
- *Page:* `/app/reports` with period presets and custom dates in the URL, KPI tiles, the existing accessible bar/column charts (each with a screen-reader table and "show the numbers" tables), and a monthly CSV of the server's figures.
**Consequences:** No new tables or jobs; numbers are always current and consistent with the records. About 25 queries per request is fine at this scale (indexes added on the period columns); materialised views or caching are the next step if volumes grow (SECURITY R38). Per-user performance pages and scheduled report emails are future work.

## ADR-035 One application clock; demo history played through the API with a simulated clock — Accepted (Prompt 5, step 6d)
**Context:** A demo needs months of believable history (orders in several months, tickets that met or missed their SLA, a lead that is overdue) so that dashboards and reports have something to show. Writing those rows straight into the database would bypass the services and triggers the project relies on (stock movements, document numbers, append-only timelines) and could create data the system itself could never produce. Back-dating afterwards is blocked by those same triggers, rightly.
**Decision:**
- *One clock:* record times (`created_at`, `updated_at`, timeline and notification times, stock level updates, document-number years) now come from the application clock `app.core.timeutil.utcnow()` as column defaults; the database `now()` default stays only for raw SQL. Sign-in sessions keep their own real clock (`app.identity.sessions`).
- *Simulated clock:* `simulated_clock(at)` shifts that clock for the current asyncio task (a `ContextVar`), so other requests are unaffected. It is used only by the demo story and tests; no endpoint or setting can reach it.
- *Demo story* (`python -m app.scripts.demo_story`, after the seed): 12 customers over about five months, each step an ordinary API call made in-process as the right signed-in user, executed in date order. Refuses production, runs once (marker customer), forces rule-based triage (no AI calls). `docs/DEMO.md` lists the story and a ten-minute walkthrough.
- *Test:* `tests/integration/test_demo_story.py` seeds an empty test database, plays the story and checks the reports and the open P1 ticket — one test that crosses every module.
**Consequences:** Demo data is produced by the same code paths as real use, so it can never violate a rule the system enforces, and the story doubles as the end-to-end regression test. Record times now use the API server's clock instead of the database server's (both UTC; keep the hosts' clocks in sync, as with any server). The seed's opening stock is dated when the seed ran, so it appears after earlier story movements in the stock history.

## ADR-036 Recommender v2: hard limits first, installed price, configurable weights, labelled evaluation; no ML yet — Accepted (Prompt 6)
**Context:** Prompt 6 asks for a transparent, testable recommendation system: validated category-specific requirements, hard eligibility rules that a high score can never override, documented and configurable weights, explanations from real attributes, enough stored metadata to evaluate, ranking metrics where their assumptions hold, and scikit-learn only where justified. The step-6a engine (ADR-032) already had the pipeline; an audit found gaps.
**Decision:**
- *Availability is a hard limit:* out-of-stock products are excluded with the reason (an organisation may switch this to "show with a warning"). Budgets are compared with the installed price.
- *Category-specific additions:* solar roof type and shade; CCTV exact camera count and outdoor rating; purifier yearly running cost as a scored factor. Missing attributes are shown as "not listed", given a neutral score where they are scored, and never guessed.
- *Configuration:* a validated `Config` (weights per category, out-of-stock rule) from the organisation's settings, falling back to the versioned defaults; stored with each run (migration 0012 adds `scoring_weights` and `config_source`, protected like the rest of the run, plus per-item installation charge, availability, units and compared attributes).
- *Evaluation:* a labelled synthetic set and `recommender_eval` with Hit@1, Precision@3, Recall@3, NDCG@3, hard-limit violations and empty-result correctness, against a "same filters, cheapest first" baseline; unit tests guard zero violations and "beats the baseline". Two rules changed after evaluation (documented in AI_DESIGN §A with the before/after numbers).
- *No machine learning yet:* no real interaction data; the plan and the switch-over criteria are documented. The engine needs no LLM.
- *The score is described as a normalised ranking score, never a probability.*
**Consequences:** Recommendations can no longer suggest something that cannot be delivered, and the numbers customers see include installation. Results on the synthetic set are optimistic by construction and are reported with that caveat. Outcome tracking (which recommended product was quoted and ordered), the weights settings page and the comparison view follow in step 6.2.

## ADR-037 Recommendation outcomes and scoring settings — Accepted (Prompt 6, step 6.2)
**Context:** ADR-036 records everything a run did, but evaluating recommendations on real customers needs the outcome: which product was actually quoted and whether it was ordered. Admins also need a way to change the weights without a code change, with the same validation the engine applies.
**Decision:**
- *Outcome link:* `quotations.recommendation_run_id` (migration 0013, nullable, set only at creation, protected by a trigger, copied to revisions). The quotation form sends it when started from a recommendation; the server checks the run is visible to the caller (404 `RECOMMENDATION_NOT_FOUND`) and belongs to the same customer (422 `RECOMMENDATION_CUSTOMER_MISMATCH`). The sales module asks the recommendations service (`run_ref`) rather than reading its tables.
- *Outcome metrics:* the Reports page counts quotations prepared from a recommendation (first revisions created in the period), how often the quoted product was the first choice or in the top three, how often it was not recommended at all, and how many became orders. This is the first real-world signal and the data a future learning-to-rank model would be trained and judged on (AI_DESIGN §A).
- *Settings:* `GET/PUT /recommendations/settings` for catalogue managers (`catalog:manage`, admins). Weights are validated per category (same factors, 0-1, sum 1 ± 0.001), only differences from the defaults are stored in the organisation's settings (through the tenancy service), each change is audit-logged, and earlier runs keep the weights they used.
- *Frontend:* a guided step-by-step questionnaire (steps defined by the server's `section` per question), a review step, a side-by-side comparison of up to three recommendations (installed price, availability, attributes, factor points; differences highlighted), installed price and stock on each card, the weights used and the score note on every result, a "Prepared from a recommendation" link on quotations, and a Scoring weights page.
**Consequences:** "First-choice rate" becomes measurable as soon as staff quote from recommendations; it is affected by what salespeople choose to quote, so it is a signal, not ground truth. Changing weights changes rankings for everyone in the organisation immediately, which is why it is admin-only and audited.

## ADR-038 Knowledge base: approved Markdown documents, PostgreSQL full-text search with audiences; no pgvector yet — Accepted (Prompt 7, step 7.1)
**Context:** Prompt 7 asks for retrieval over approved manuals, warranty documents and service guides "if the knowledge base warrants it", with source attribution and access control, and suggests pgvector "if it fits the approved architecture". The business has about ten short documents (around 40 passages). The developer's local PostgreSQL 16 on Windows does not ship pgvector, Anthropic has no embeddings API (a second paid provider would be needed), and the test suite must run without paid calls.
**Decision:**
- *Documents:* one Markdown file per approved document in `apps/api/knowledge/`, with front matter (slug, type, category, audience, version, status, approver, approval date). `python -m app.scripts.knowledge_ingest` (also run by the seed) validates every file and stores it with its chunks; unchanged files are skipped; changed files replace their chunks; a document an admin withdrew stays withdrawn until its version changes. Only `approved` documents are searched. The shipped files are **sample wording** for the demo and say so.
- *Chunking:* at headings, long sections split at paragraph boundaries (at most 180 words), each chunk keeping its heading path for context and citation.
- *Access control:* every chunk has an audience — customer < staff < technician — and a heading can narrow it (`{audience=technician}`). Customers read customer passages, sales staff also staff notes, technicians and admins everything. Technical procedures (isolation, voltage checks) are technician-only, and a test checks the shipped documents for that. Customer-specific records are never in the knowledge base: tickets, quotations and recommendations are reached only through tools that apply each module's record-level policy.
- *Retrieval:* PostgreSQL full-text search (`english` configuration, heading weighted above body, GIN index on a generated `tsvector`), OR-query of the user's words with a small synonym list, ranked by `ts_rank_cd` × the number of different query words a passage contains, optionally preferring a product category. Hits carry document title, section, version and an excerpt for attribution.
- *Administration:* admins list documents and chunks and can withdraw or re-approve a document (`knowledge:manage`, audited).
**Why not pgvector now:** at this size lexical search finds the right passage for the questions we tested (checked against the database for warranty, cleaning, inverter errors, leaks, offline cameras, installation, safety); embeddings would add an extension the local and some hosted databases lack, a second AI provider with its own key, cost and privacy terms, and non-deterministic tests. Retrieval sits behind `knowledge.service.search`, so a hybrid (full-text + pgvector) search can replace it without touching callers. **Switch when** the corpus grows past a few hundred passages, documents arrive in several languages, or the retrieval evaluation (step 7.3) shows paraphrased questions being missed.
**Consequences:** Search is exact-word based: a question phrased with words that appear in no document finds nothing, and the assistant then says no approved document covers it rather than guessing. Withdrawing a document takes effect immediately.

## ADR-039 Sales assistant: tool calling with an allow-list, server-side checks, grounding and safety guards, confirmation for changes, search mode without AI — Accepted (Prompt 7, step 7.1)
**Context:** Prompt 7 asks for a conversational assistant that understands requirements, asks follow-up questions, searches verified product information, explains recommendations, compares products, explains policies from approved documents and helps start a quotation request, without letting the model bypass business rules, invent facts or run arbitrary database operations. ADR-033 already gave us a provider adapter, redaction, a call log and a monthly token budget.
**Decision:**
- *Tool calling with an allow-list* (`app/assistant/tools.py`): search_products, get_product, compare_products, get_questionnaire, recommend, explain_recommendation, search_documents, quotation_preview, my_tickets and draft_enquiry. Each has a strict schema (unknown fields rejected), a permission, and a handler that calls the owning module's service, so validation, record-level policies, current prices and stock apply exactly as in the rest of the application. Only the tools the user may use are offered, and permission is checked again when a call arrives. There is no SQL tool, no generic API tool and nothing that changes an order.
- *The loop* (`app/ai/assistant/loop.py`, provider-agnostic, testable without a network): the model must end with a `respond` tool (message, product ids, source ids, follow-up questions). At most 5 model turns and 45 s per message, each call 20 s; tool failures are returned to the model as errors.
- *Grounding:* product cards, prices and stock shown to the user are built from tool results, never from the model's text; only products and sources returned in that turn can be cited. Every money amount, percentage, duration, date and unit quantity in the answer must appear in the tool results (amounts and quantities may also come from the user's own words; discounts, warranty periods and dates may not). Otherwise the answer is withheld, the verified cards are shown, and the call is logged as `blocked`.
- *Safety:* requests to open, repair, rewire or bypass electrical equipment and hazard reports get a fixed safe reply (switch off only if safe, keep away, raise a ticket, 112 for fire or shock) without calling the model; an answer that reads like repair steps on electrical equipment is replaced the same way. Technician-only procedures never reach customers (ADR-038).
- *Consequential actions need confirmation:* `draft_enquiry` (customers only) stores a pending action; nothing is sent until the customer presses Confirm, which re-checks ownership, expiry (30 min) and the products and creates or updates a lead (`source = assistant`) through the CRM service. Confirming twice is safe; cancelled or expired actions cannot be confirmed.
- *Search mode:* with no provider configured, AI switched off, the month's budget used up, or the provider failing, the same catalogue, document and ticket tools run directly on the message and the reply says plainly that AI answers are unavailable. The core workflows never depend on the AI.
- *Privacy and logging:* the user's text is redacted (phone numbers, emails, long numbers, their name) before it leaves the system; tool results contain no customer contact details. Conversations are visible only to their owner (not even admins can read them), can be deleted by the owner, and their messages cannot be edited (database trigger). Each AI call is stored redacted in `ai_interactions` with its prompt version, status, tokens and latency; logs contain ids, counts and statuses, never message text.
- *Limits:* 1,000 characters per message, 20 messages per user per 10 minutes, 50 messages per conversation, the organisation's monthly token budget.
- *Model:* Claude Haiku (configurable `LLM_MODEL`), temperature 0, tool choice "any", 800 output tokens per turn; see AI_DESIGN §B for cost and limitations.
**Consequences:** Answers are slower than a single call (one to three model turns) and cost tokens per message; the guards are heuristics that can withhold a correct answer (better than showing a wrong price) and cannot catch every wrong sentence that has no number in it. Streaming (SSE) is not built: a reply arrives complete. The rate limit is per API process (R1).

## ADR-040 Service intelligence: explained priorities, audience-filtered troubleshooting, a technician brief built from records — Accepted (Prompt 7, step 7.2)
**Context:** Prompt 7 asks for complaint categorisation, concise summaries, a suggested priority with an explanation, retrieval of approved troubleshooting instructions and technician-facing summaries, without unsafe repair instructions for customers. Categorisation, summaries and suggested priorities already exist (ADR-033).
**Decision:**
- *Priority explanation:* every triage suggestion now carries `priority_reason`, built deterministically from what the suggestion contains: the hazard words that triggered the safety rule, or the category, the symptom words found (keyword rules or the AI's key symptoms) and the category's standard urgency, and says so when an AI judged the urgency differently. It is computed when read, so older suggestions get it too, and never invents a reason.
- *Troubleshooting guidance* (`GET /tickets/{id}/guidance`): approved passages from the knowledge base (ADR-038) chosen from the ticket's subject, category and the product's category. Customers get customer passages only; a possible hazard (safety category or hazard words) gives them only the safety notice and the electrical-safety document, never troubleshooting steps; technicians and admins also get the technician checks, labelled as such. Record-level ticket policy applies (another customer's ticket answers 404).
- *Technician brief* (`GET /tickets/{id}/brief`, staff only): problem summary, priority and why, safety note, product, serial numbers and installation date, warranty, earlier tickets on the same product, visits, parts used and the matching checks from the approved guides, plus a plain-text version to copy. It is assembled from the records — no AI call — so it is free, instant and cannot invent facts; the AI's contribution is the triage summary it may already contain.
**Consequences:** The brief is only as good as the records and documents; earlier tickets on the same product are shown to whoever can open the current ticket (category, status and resolution notes, no prices or contact details). The guidance search is lexical (ADR-038).

## ADR-041 Analytics: written metric definitions, new report sections, customer feedback, in-house accessible charts — Accepted (Prompt 8, step 8.1)
**Context:** Prompt 8 asks for database-backed reporting of revenue, order volume, quotation conversion, product performance, lead conversion, inventory alerts, open and overdue tickets, technician workload and customer feedback, each defined precisely with consistent handling of date boundaries, cancellations, refunds and missing data, drawn with Chart.js or an approved compatible library, and never showing unlabelled demonstration data.
**Decision:**
- *Definitions* live in `docs/METRICS.md` and are the contract for `GET /reports/overview` (ADR-034). New sections: quotations (sent, accepted, rejected, expired, awaiting; conversion = accepted ÷ sent, counting each offer once by its latest sent version), product performance (top ten by value with units, orders, revenue share and how often quoted), inventory alerts (snapshot), open and overdue tickets (snapshot, by priority), customer feedback; sales gain voided payments.
- *Refunds:* there is no refund record. An order with payments can only be cancelled after the payments are voided, so voided payments (by void date) are the refund figure; collected money never includes voided payments. Cancelled orders are never booked revenue and are shown separately.
- *Customer feedback* (PRD W8, migration 0015, `app/feedback`): the customer rates a completed installation visit or a resolved/closed ticket once (1–5, optional comment ≤ 1,000 characters); the job and its owner are checked through the field-service and support services; ratings of 1–2 notify the admins (`feedback_low`); rows cannot be edited (trigger). Customers see a "Tell us how we did" card on their dashboard and rate on the ticket or order page; staff with `feedback:read` (admins, sales) see the rating there.
- *Charts:* we keep the in-house chart components (`components/charts`), approved in ADR-034, instead of adding Chart.js: they render on the server and in the browser without a canvas, every chart has a screen-reader table with the exact figures, they follow the design tokens in light and dark mode, and they add no dependency. Chart.js would need its own accessibility work (canvas) and client-only rendering. The choice is revisited if a chart type we need (e.g. scatter, stacked area) is not worth building. DESIGN_SYSTEM's earlier mention of Recharts is corrected.
- *Data:* every figure is computed from the records; demo figures exist only because the demo story played real requests (ADR-035), and the page never shows invented numbers.
**Consequences:** About 35 aggregate queries per report request (SECURITY R38 still applies). The feedback response rate counts jobs finished in the period that have been rated so far, so it can rise after the period ends. Technician attribution for installations uses the visit's first technician.

## Challenges to the original plan (raised during architecture review)

1. **"Render for backend + managed PostgreSQL" on free tier is not production-like.** Cold starts and expiring free databases undermine "live, real application". Mitigation in ADR-012 and DEPLOYMENT §2; budget decision needed.
2. **scikit-learn "where justified" — currently it isn't** for any feature on day one, because there's no labelled data. It is planned for the complaint classifier and lead scoring only after data thresholds are met. Shipping a model trained on synthetic data and calling it AI would weaken the project in an interview.
3. **"AI-powered" scope is large.** Five AI capabilities plus a full ERP-like workflow is a lot for one developer. The roadmap orders work so the core business system ships first and AI layers on top; forecasting is gated.
4. **Full GST compliance is deceptively complex** (CGST/SGST/IGST, HSN, e-invoicing thresholds). MVP stores a configurable per-product rate and shows a single GST line; compliant invoicing is post-MVP.
5. **Customer portal + staff app + marketing site + technician view** are four UIs. Technician view is kept as responsive pages (not a separate app/PWA) in MVP.

## Pending decisions (need your answer; defaults in brackets)

| # | Question | Default if no answer |
|---|---|---|
| P1 | Hosting budget: ₹0 only, or willing to pay for the lowest Render paid instance (no cold starts)? | ₹0, Neon + cold-start UI notice |
| P2 | Customer portal with customer logins in MVP, or staff-only first? | Customer portal included |
| P3 | Will this be used by a **real** business (pilot data) or is it a portfolio demo with seed data? Affects AI evaluation claims and privacy obligations | Portfolio demo with seed data, designed pilot-ready |
| P4 | LLM provider preference (and whether you have API credits)? | Provider-agnostic; one configured provider; `FakeLLM` for dev/tests |
| P5 | Online payments (Razorpay) needed in MVP? | No — payments recorded manually |
