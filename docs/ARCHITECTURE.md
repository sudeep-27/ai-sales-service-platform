# Architecture

**Status:** Draft v0.1 · see `DECISIONS.md` for the rationale behind each choice.

## 1. Shape of the system

```
                         ┌──────────────────────────────────────────┐
 Browser ──HTTPS──▶      │  Vercel: Next.js (App Router, TS)        │
                         │  - UI (RSC + client components)          │
                         │  - /api/* rewrite → backend (same-origin)│
                         └───────────────┬──────────────────────────┘
                                         │ HTTPS (server-to-server)
                         ┌───────────────▼──────────────────────────┐
                         │  Render: FastAPI modular monolith        │
                         │  ┌────────┐ ┌────────┐ ┌──────────────┐  │
                         │  │ core   │ │ domain │ │ ai (logical) │  │
                         │  │ auth   │ │modules │ │ recommender  │  │
                         │  │ tenancy│ │        │ │ assistant    │  │
                         │  └────────┘ └────────┘ │ triage, score│  │
                         │                        └──────┬───────┘  │
                         └──────┬───────────────┬────────┼──────────┘
                                │               │        │ HTTPS
                     ┌──────────▼───┐   ┌───────▼─────┐  ▼
                     │ PostgreSQL   │   │ Object store │ LLM API
                     │ (managed)    │   │ (S3/R2)      │ (provider-agnostic)
                     └──────────────┘   └──────────────┘
          Scheduled jobs: Render Cron Job (or GitHub Actions schedule) → calls
          internal job endpoints / runs `python -m app.jobs.<name>`
```

**Why a modular monolith:** one deployable, one database, one transaction boundary, simple local dev. Module boundaries are enforced in code (import rules), so a module (most likely `ai`) can be extracted into a service later if it needs different scaling or a GPU.

## 2. Repository layout (monorepo)

```
ai-sales-service-platform/
├── apps/
│   ├── web/                     # Next.js frontend
│   └── api/                     # FastAPI backend
├── packages/
│   └── api-client/              # Generated TS types/client from OpenAPI (committed)
├── docs/                        # This documentation
├── .github/workflows/           # CI/CD
├── docker-compose.yml           # Local Postgres (+ MinIO for object storage)
├── CLAUDE.md
└── README.md
```

## 3. Backend (apps/api)

### 3.1 Layering inside each module

```
router (HTTP, auth deps, request/response schemas)
   ↓ calls
service (business rules, transactions, permission checks on records)
   ↓ uses
repository (SQLAlchemy queries; no business logic)
   ↓
models (SQLAlchemy ORM)        schemas (Pydantic I/O models)
```

Rules:
- Routers never touch the session directly except to pass it down; services own the **unit of work** (one transaction per request-level use case).
- Modules talk to each other **through service interfaces**, never by importing another module's repository or models for writes.
- Cross-module side effects (e.g. "order created → notify customer") go through an in-process **domain event bus** (simple synchronous dispatcher + outbox table for anything external like email).

### 3.2 Module boundaries

```
app/
├── core/            config, db session, security, logging, errors, pagination, money, events
├── tenancy/         organizations, org settings, tenant context
├── identity/        users, roles, permissions, auth (login, refresh, logout, password reset)
├── catalog/         categories, attribute definitions, products, images, price & tax, warranty terms
├── inventory/       stock locations, stock levels, movements, reservations
├── crm/             customers, addresses, leads, activities, follow-ups, assignment
├── sales/           quotations (+revisions, approval), orders, payments, PDF
├── fieldservice/    appointments, installations, installed assets, technicians, maintenance schedules, warranty records
├── support/         service tickets, ticket events, troubleshooting knowledge base
├── engagement/      notifications, feedback
├── reporting/       read-only aggregated queries / materialised views
├── audit/           audit log writer + query
├── ai/
│   ├── recommender/ rules + scoring engine (pure Python, no I/O in core logic)
│   ├── assistant/   LLM orchestration with tools (catalog search, recommender)
│   ├── triage/      complaint classification, summarisation, KB suggestion
│   ├── leadscore/   transparent scoring
│   ├── forecasting/ (phase 3)
│   └── llm/         provider interface, prompt templates, guardrails, usage logging
├── jobs/            scheduled job entrypoints (maintenance reminders, quote expiry, outbox dispatch)
└── main.py
```

Dependency direction (allowed imports): `core ← tenancy ← identity ← everything else`. `ai.*` may read from `catalog`, `crm`, `support` via their services; domain modules call `ai` via a narrow interface (`RecommenderService`, `TriageService`, `LeadScoreService`). Enforced with `import-linter` in CI.

### 3.3 API conventions

- Base path **`/api/v1`**. Breaking changes → `/api/v2` for the affected resources; additive changes in place.
- JSON, `snake_case` fields (TS client maps types as-is).
- Resource-oriented nouns: `/customers`, `/leads/{id}/activities`. State transitions are explicit action endpoints: `POST /quotations/{id}/send`, `/approve`, `/accept`, `/revise`.
- **Pagination:** cursor-based for large lists (`?limit=25&cursor=…`), response `{items, next_cursor}`; offset allowed for admin tables needing page numbers (`?page=&page_size=` with `total`).
- **Filtering/sorting:** `?status=open&assigned_to=me&sort=-created_at`. Whitelisted fields only.
- **Errors:** RFC 9457 Problem Details: `{type, title, status, detail, code, errors[]}` with stable `code` values (`QUOTE_EXPIRED`, `INSUFFICIENT_STOCK`).
- **Idempotency:** `Idempotency-Key` header supported on create-payment, create-order, accept-quote.
- **Concurrency:** optimistic locking via `version` column; client sends `If-Match`/`version`; stale write → 409.
- **Money:** serialised as strings (`"12500.00"`), never JSON numbers.
- OpenAPI generated by FastAPI is the contract; TS types generated from it (`openapi-typescript`) — CI fails if generated client is stale.

### 3.4 Authentication and authorisation

- **Credentials:** email + password (argon2id via `pwdlib`/`argon2-cffi`). Password reset via signed, single-use, 30-min token emailed.
- **Session tokens:** short-lived JWT access token (15 min) + opaque rotating refresh token (14 days; stored **hashed** in `refresh_tokens` table with family id → reuse detection revokes the family).
- **Transport:** both in `httpOnly; Secure; SameSite=Lax` cookies. Because the browser talks to the backend **through the Next.js `/api` rewrite on the Vercel domain**, cookies are first-party — this avoids third-party cookie blocking that breaks cross-domain Vercel↔Render setups.
- **CSRF:** SameSite=Lax + require custom header (`X-Requested-With`) / double-submit token on state-changing requests.
- **Authorisation:** permission strings (`quotation:approve`, `ticket:assign`) attached to roles; FastAPI dependency `require(permission)` for endpoint-level; **record-level** checks ("own/assigned") in services via policy functions. Every query is scoped by `organization_id` from the token — never from the request body.
- **Rate limiting:** login, password reset, and AI endpoints (`slowapi` with in-memory store in MVP; Redis if multiple instances).

### 3.5 Data access and transactions

- SQLAlchemy 2.x, **async** engine with `asyncpg`; one `AsyncSession` per request via dependency.
- Services wrap use cases in `async with session.begin()`.
- Transactions that must be atomic (examples): quotation → order conversion (order + items + reservations + quote status + audit); installation completion (stock issue + assets + warranties + maintenance schedule); payment recording (payment + order balance).
- Row locks (`with_for_update`) for stock levels and document-number sequences.
- Alembic migrations, autogenerate reviewed by hand; every migration reversible where possible; data migrations separate from schema migrations.

### 3.6 Background work

No Celery/Redis in MVP (extra cost and moving parts for low volume). Instead:

| Need | Mechanism |
|---|---|
| Send email after commit | **Outbox table** written in the same transaction; dispatcher runs every minute (cron) and immediately after request via FastAPI `BackgroundTasks` (best effort). Guarantees no lost emails. |
| Expire quotations, maintenance reminders, SLA breach flags | Daily/hourly scheduled job (Render Cron Job or GitHub Actions `schedule` calling a protected job endpoint) |
| PDF generation | Synchronous (fast, < 1 s with WeasyPrint); cached in object storage |
| LLM calls | Synchronous with timeout; assistant streams via SSE |

Revisit (ADR) if: > 1 API instance needs shared rate limits, job runtime > 30 s, or email volume > a few thousand/day.

### 3.7 File and image storage

Render instance disks are ephemeral → **S3-compatible object storage** (Cloudflare R2 recommended: free egress; MinIO locally).
- Uploads via **presigned PUT URLs** issued by the API after permission check; DB stores key, content type, size, checksum.
- Product images public-read via CDN path; installation photos and quotation PDFs private, served by short-lived presigned GET.
- Validation: content-type whitelist, max size (5 MB images), images re-encoded/resized server-side for thumbnails.

### 3.8 AI service boundary

All AI lives in `app/ai`, exposing deterministic Python interfaces. LLM access only via `ai/llm/LLMClient` (provider adapter, timeouts, retries, token/cost logging to `ai_interactions` table, PII redaction). See `AI_DESIGN.md`.

### 3.9 Logging & monitoring

- `structlog` JSON logs: `request_id`, `org_id`, `user_id`, route, latency, status. No PII/tokens in logs.
- Sentry for backend and frontend errors (free tier).
- `/health/live` (process up) and `/health/ready` (DB reachable, migrations at head).
- Uptime monitor (e.g. UptimeRobot/Better Stack free) on frontend and `/health/ready`.

## 4. Frontend (apps/web)

### 4.1 Structure

```
src/
├── app/
│   ├── (marketing)/            public catalogue, product pages, "find the right system", enquiry
│   ├── (auth)/                 login, register, forgot/reset password
│   ├── (portal)/portal/...     customer portal: quotations, orders, assets, tickets, feedback
│   └── (app)/app/...           staff app: dashboard, leads, customers, quotations, orders,
│                               schedule, tickets, catalogue, inventory, reports, settings
├── components/
│   ├── ui/                     shadcn/ui primitives (owned code)
│   ├── data-table/             TanStack Table wrapper: server pagination, filters, column prefs
│   ├── forms/                  react-hook-form + zod field components
│   └── domain/                 StatusBadge, MoneyText, LeadScoreBadge, RecommendationCard…
├── features/<module>/          per-module hooks, queries, components
├── lib/
│   ├── api/                    typed fetch client (generated types), error mapping
│   ├── auth/                   session helpers, role guards
│   └── format/                 money (INR, en-IN grouping), dates (Asia/Kolkata)
└── middleware.ts               route protection by session cookie presence + role claim
```

### 4.2 Rendering & data

- Server Components for read-heavy pages (fetch with forwarded cookies); Client Components for interactive tables/forms.
- **TanStack Query** for client-side mutations, caching and optimistic updates.
- Forms: **react-hook-form + zod**; zod schemas mirror Pydantic (backend remains source of truth; server errors mapped to fields).
- Marketing/catalogue pages: static/ISR for SEO and speed.
- Authorisation in UI is cosmetic (hide what you can't do); the API enforces.

## 5. Testing strategy (summary — full plan in TEST_PLAN.md)

| Layer | Tool | Focus |
|---|---|---|
| Domain/unit | pytest | money, state machines, recommender scoring, lead score, policies |
| Integration | pytest + real Postgres (Docker/testcontainers) | repositories, transactions, constraints, migrations |
| API | pytest + httpx AsyncClient | auth, permissions matrix, error contracts |
| AI evaluation | pytest + fixtures | recommender scenarios, assistant grounding set, triage labelled set |
| Frontend unit | Vitest + Testing Library | formatters, components with logic |
| E2E | Playwright | 6 critical journeys against a seeded preview stack |

## 6. Environments

| Env | Frontend | Backend | DB |
|---|---|---|---|
| local | `next dev` | `uvicorn --reload` | Docker Postgres |
| CI | build only / Playwright against compose stack | pytest | ephemeral Postgres service |
| preview | Vercel preview per PR | shared staging Render service | staging DB |
| production | Vercel production | Render production | production DB |

Config via environment variables loaded by `pydantic-settings`; `.env.example` committed, real `.env` never committed. Details in `DEPLOYMENT.md`.
