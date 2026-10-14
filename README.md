# AI-Powered Sales, Product Recommendation and Service Management System

Business management SaaS for a company selling and installing solar systems, CCTV and water purifiers — from product discovery and explainable recommendations through quotations, orders, installation, warranty, maintenance and service.

**Status:** architecture phase — see [`docs/PROGRESS.md`](docs/PROGRESS.md).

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
