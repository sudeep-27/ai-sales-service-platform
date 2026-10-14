# Progress Log

Update at the end of every working session: what changed, what's next, blockers.

## Current phase
**Phase 0 — Foundation:** code written; **full verification pending on a machine with registry access** (see 2026-10-14 entry).

## Status by phase
| Phase | Status |
|---|---|
| Architecture & docs | ✅ Draft v0.1 — pending decisions P1–P5 still open (defaults in effect) |
| 0 Foundation | 🟡 Implemented; lockfiles + full lint/type/test/build run outstanding |
| 1 Identity, catalogue, inventory | ⏳ |
| 2 CRM & recommender | ⏳ |
| 3 Quotations, orders, payments | ⏳ |
| 4 Field service | ⏳ |
| 5 Support & triage | ⏳ |
| 6 Assistant | ⏳ |
| 7 Reporting & polish | ⏳ |

## Log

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
| Phase 0 not yet verified end-to-end | Hidden lint/type/test failures | Run the commands above before Phase 1 |
| Free-tier cold starts / DB expiry | Demo looks broken | Neon DB; cold-start UI; optional paid instance (P1) |
| Scope too large for timeline | Unfinished project | Phase-by-phase deployment; documented cut line in ROADMAP |
| Recommender rules not realistic | Weak credibility | Validate golden scenarios with an installer/business owner |
| LLM cost/availability | AI features fail | Budgets, rate limits, fallbacks, FakeLLM in tests |
| Async SQLAlchemy pitfalls | Bugs, N+1 | `lazy="raise"`, explicit loading, integration tests |

## Incident log
_None yet._
