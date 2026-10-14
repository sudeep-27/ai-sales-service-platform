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

## ADR-003 Custom auth in FastAPI instead of a hosted provider — Accepted (revisit)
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

---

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
