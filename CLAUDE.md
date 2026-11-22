# CLAUDE.md — Repository instructions

AI-Powered Sales, Product Recommendation and Service Management System. Monorepo: `apps/web` (Next.js), `apps/api` (FastAPI), `packages/api-client` (generated TS types), `docs/`.

**Read before changing anything:** `docs/ARCHITECTURE.md`, `docs/DATABASE_DESIGN.md`, `docs/DECISIONS.md`. Update `docs/PROGRESS.md` at the end of each session and add an ADR to `docs/DECISIONS.md` for any architectural change.

## Commands
```bash
# shortcuts: make db | make setup | make migrate | make api | make web | make check

# infra
docker compose up -d db            # Postgres 16 with voltline + voltline_test databases

# backend (apps/api) — Python 3.13, uv
uv sync                            # install (dev deps included) — uv.lock is committed
cp .env.example .env
uv run alembic upgrade head
SEED_DEMO_PASSWORD='<choose one>' uv run python -m app.scripts.seed   # demo org, users per role, products (never in production)
SEED_DEMO_PASSWORD='<same>' uv run python -m app.scripts.demo_story   # five months of demo history via the API (once; docs/DEMO.md)
uv run uvicorn app.main:create_app --factory --reload     # http://localhost:8000/api/v1/docs
uv run pytest --cov                # needs Postgres (TEST_DATABASE_URL); truncates that database
psql "$URL" -v ON_ERROR_STOP=1 -f tests/sql/constraints_check.sql   # hostile-data checks (rolls back)
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports
uv run alembic revision --autogenerate -m "<msg>"   # then REVIEW the generated file

# frontend (apps/web) — Node 22, pnpm
pnpm install                       # pnpm-lock.yaml is committed
cp .env.example .env.local
pnpm dev                           # http://localhost:3000
pnpm lint && pnpm format:check && pnpm typecheck && pnpm test && pnpm build
pnpm e2e                           # Playwright: own API (:8001, throwaway voltline_e2e DB) + web (:3001); stop `pnpm dev` first
```

## Architecture rules (non-negotiable)
1. Backend layering: `router → service → repository → models`. Business rules live in services/domain functions, never in routers or repositories.
2. Modules interact only through service interfaces. No cross-module repository/model writes. `import-linter` contracts must pass.
3. Every query on business tables is scoped by `organization_id` from the auth context. Never accept `organization_id` from request bodies.
4. Every endpoint declares a permission dependency or is on the explicit public allowlist. Record-level checks go in `<module>/policies.py`.
5. Money: `Decimal` + `NUMERIC(12,2)`, serialised as strings. **No `float` in any money/quantity/tax path.** Frontend never computes authoritative totals.
6. Quotation/order items snapshot price, tax rate, SKU and description. Sent quotations are immutable; changes create revisions.
7. Stock changes only via the inventory service, with a `stock_movements` row in the same transaction and row locks (lock in product_id order).
8. Transactional records are never hard-deleted (cancel/void/archive). Audit sensitive actions via the audit service.
9. External side effects (email) go through the outbox, never directly inside a request transaction.
10. AI: all LLM calls through `app/ai/llm` (redaction, timeouts, logging, budgets). AI failure must never block a core workflow. Never claim ML accuracy without an evaluation in `docs/AI_DESIGN.md` procedures. Rule-based scoring is described as rule-based.
11. Timestamps are `timestamptz` UTC; display in the org timezone (Asia/Kolkata). Business time comes from `app.core.timeutil.utcnow()/today_ist()` only — never `datetime.now()` or SQL `now()` in services (ADR-035).
12. Status fields use `TEXT + CHECK` mirrored by Python `StrEnum`; state transitions only via explicit service methods.

## Conventions
- Python 3.13, type hints everywhere, mypy strict on `app/`, ruff for lint/format.
- Pydantic v2 schemas: `XCreate`, `XUpdate`, `XRead`; `model_config = ConfigDict(extra="forbid")` on inputs.
- SQLAlchemy 2.x typed `Mapped[]` models; relationships `lazy="raise"`; explicit `selectinload`.
- Errors: raise domain exceptions (`app/core/errors.py`) with stable `code`; handler converts to RFC 9457 Problem Details.
- API paths `/api/v1/...`, plural nouns, explicit action endpoints for transitions.
- Backend app is created by `create_app()` (no import-time app object); routers live in each module and are included in `app/api/v1/router.py`; new models must be imported in `app/models_registry.py` for Alembic.
- Frontend data: UI depends on repository interfaces (`features/<module>/repository.ts`); demo implementations must be visibly labelled (ADR-019). Pure logic (query, scoring, validation) lives outside components and has Vitest tests. Read time via `useNow()`, never `new Date()` during render.
- Frontend UI: prefer native accessible elements wrapped in shadcn-style components before adding UI packages (ADR-018). Every visible action works or is disabled with an explanation.
- Frontend: pages in `src/app`, UI primitives in `src/components/ui`, domain display components in `src/components/domain`, feature UI in `src/features/<module>`, all HTTP calls through `src/lib/api` (`apiRequest` throws `ApiError`). Components never call `fetch` directly.
- TypeScript strict; no `any`; server data via generated types (hand-written in `src/lib/api/types.ts` until the generator lands); forms with react-hook-form + zod; data fetching with TanStack Query on the client.
- UI from `components/ui` (shadcn) and `components/domain`; follow `docs/DESIGN_SYSTEM.md` (status colours via `StatusBadge` only; money via `MoneyText`).
- Conventional Commits (`feat(sales): ...`). Small PRs per feature.

## Testing requirements
- New business rule ⇒ unit test. New endpoint ⇒ API test incl. permission (allowed + forbidden role) and validation error case.
- DB behaviour (constraints, locks, triggers) tested against real Postgres, never SQLite.
- Bug fix ⇒ regression test first.
- AI: use `FakeLLM`/`RecordedLLM` in tests; real-LLM evals only in the nightly workflow.
- Coverage gates: ≥ 80% backend overall; ≥ 90% for `ai/recommender`, `ai/leadscore`, `sales` domain.
- Run lint, type-check and tests before declaring a task done.

## Security
- Auth = server-side sessions (ADR-020). Mutations need `X-Requested-With` (CSRF guard). New routes need `require("perm")` or an entry in `PUBLIC_ROUTES` — a test enforces this.
- Out-of-scope records return 404 (not 403). Keep GET endpoints free of side effects (SameSite=Lax).
- Never commit secrets or `.env`. Never put secrets in `NEXT_PUBLIC_*`. No PII in logs.
- Don't weaken auth, CORS, CSP or permission checks to make something work — fix the root cause.

## Working style for Claude
- Plan before large changes; keep changes scoped to the requested phase.
- Challenge requirements that conflict with these rules instead of silently complying.
- When something is uncertain (e.g. tax rates, free-tier limits), make it configurable and note it, don't hardcode guesses.
