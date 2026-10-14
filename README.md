# AI-Powered Sales, Product Recommendation and Service Management System

Business management SaaS for a company selling and installing solar systems, CCTV and water purifiers — from product discovery and explainable recommendations through quotations, orders, installation, warranty, maintenance and service.

**Status:** Phase 0 (engineering foundation) — see [`docs/PROGRESS.md`](docs/PROGRESS.md).

## Quick start

Prerequisites: Git, Docker, Python 3.13 + [uv](https://docs.astral.sh/uv/), Node 22 + pnpm 10.

```bash
docker compose up -d db                        # PostgreSQL 16 (voltline + voltline_test)

cd apps/api
cp .env.example .env
uv sync                                        # first run creates uv.lock — commit it
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload   # http://localhost:8000/api/v1/docs

cd ../web                                      # in a second terminal
cp .env.example .env.local
pnpm install                                   # first run creates pnpm-lock.yaml — commit it
pnpm dev                                       # http://localhost:3000
```

The home page shows a live **System status** card that calls the API through the Next.js `/api/v1` rewrite and reports database and migration state.

Run everything CI runs: `make check` (lint, format, types, tests, build).

## Repository layout

```
apps/api      FastAPI modular monolith (Python 3.13, SQLAlchemy async, Alembic)
apps/web      Next.js App Router (TypeScript, Tailwind v4, shadcn/ui)
docs/         Product, architecture and engineering documentation
infra/        Local infrastructure helpers
.github/      CI workflows and Dependabot
```

| Doc | Purpose |
|---|---|
| [PRD](docs/PRD.md) | Goals, roles, permissions, workflows, rules, MVP scope |
| [Architecture](docs/ARCHITECTURE.md) | System shape, modules, API conventions, auth, jobs, storage |
| [Database design](docs/DATABASE_DESIGN.md) | Schema, constraints, transactions |
| [API specification](docs/API_SPECIFICATION.md) | Conventions and endpoint map |
| [AI design](docs/AI_DESIGN.md) | Recommender, assistant, triage, lead score, forecasting — with evaluation plans |
| [Design system](docs/DESIGN_SYSTEM.md) | Visual language, patterns, states, accessibility |
| [Security](docs/SECURITY.md) | Threat model and controls |
| [Deployment](docs/DEPLOYMENT.md) | Vercel + Render + managed Postgres, CI/CD, rollback |
| [Test plan](docs/TEST_PLAN.md) | Strategy, must-have cases, quality gates |
| [Roadmap](docs/ROADMAP.md) | Phases with acceptance criteria |
| [Decisions](docs/DECISIONS.md) | ADRs and pending decisions |

**Stack:** Next.js · React · TypeScript · Tailwind · shadcn/ui · FastAPI · Pydantic · SQLAlchemy · Alembic · PostgreSQL · scikit-learn (when data justifies it) · LLM API · pytest · Playwright · Vercel · Render · GitHub Actions.
