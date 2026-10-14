# CLAUDE.md — Repository instructions

AI-Powered Sales, Product Recommendation and Service Management System. Monorepo: `apps/web` (Next.js), `apps/api` (FastAPI), `packages/api-client` (generated TS types), `docs/`.

**Read before changing anything:** `docs/ARCHITECTURE.md`, `docs/DATABASE_DESIGN.md`, `docs/DECISIONS.md`. Update `docs/PROGRESS.md` at the end of each session and add an ADR to `docs/DECISIONS.md` for any architectural change.

## Commands
```bash
# infra
docker compose up -d db minio

# backend (apps/api) — uses uv
uv sync
uv run alembic upgrade head
uv run python -m app.scripts.seed
uv run uvicorn app.main:app --reload
uv run pytest                      # all tests (needs db)
uv run pytest -m "not slow"        # quick
uv run ruff check . && uv run ruff format --check . && uv run mypy app
uv run lint-imports                 # module boundary check
uv run alembic revision --autogenerate -m "<msg>"   # then REVIEW the file

# frontend (apps/web) — uses pnpm
pnpm install
pnpm dev
pnpm lint && pnpm typecheck && pnpm test
pnpm gen:api                        # regenerate types from backend OpenAPI
pnpm exec playwright test
```
(Commands are the target setup; adjust here if tooling changes.)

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
11. Timestamps are `timestamptz` UTC; display in the org timezone (Asia/Kolkata).
12. Status fields use `TEXT + CHECK` mirrored by Python `StrEnum`; state transitions only via explicit service methods.

## Conventions
- Python 3.12+, type hints everywhere, mypy strict on `app/`, ruff for lint/format.
- Pydantic v2 schemas: `XCreate`, `XUpdate`, `XRead`; `model_config = ConfigDict(extra="forbid")` on inputs.
- SQLAlchemy 2.x typed `Mapped[]` models; relationships `lazy="raise"`; explicit `selectinload`.
- Errors: raise domain exceptions (`app/core/errors.py`) with stable `code`; handler converts to RFC 9457 Problem Details.
- API paths `/api/v1/...`, plural nouns, explicit action endpoints for transitions.
- TypeScript strict; no `any`; server data via generated types; forms with react-hook-form + zod; data fetching with TanStack Query on the client.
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
- Never commit secrets or `.env`. Never put secrets in `NEXT_PUBLIC_*`. No PII in logs.
- Don't weaken auth, CORS, CSP or permission checks to make something work — fix the root cause.

## Working style for Claude
- Plan before large changes; keep changes scoped to the requested phase.
- Challenge requirements that conflict with these rules instead of silently complying.
- When something is uncertain (e.g. tax rates, free-tier limits), make it configurable and note it, don't hardcode guesses.
