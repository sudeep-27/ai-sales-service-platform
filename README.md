# Voltline: sales, recommendation and service management

A full-stack business system for a company that sells and installs **solar systems, CCTV and water purifiers**: from a customer finding the right product, through quotations, orders and payments, to installation, warranty, maintenance and after-sales service, with reports for the owner.

Built as a portfolio project with production habits: server-side authorisation on every endpoint, money as exact decimals, database constraints and triggers that protect stock, payments and timelines, migrations, CI, and a realistic demo dataset produced through the real API.

**Status:** core business workflows complete and verified (see [`docs/PROGRESS.md`](docs/PROGRESS.md)). Deployment is next.

## What it does

| Area | Highlights |
|---|---|
| **Recommendations** | Questionnaires for solar, CCTV and purifiers. Rule-based ranking with a score breakdown for every product and a reason for every exclusion; staff turn a result into a quotation in one click |
| **Leads (CRM)** | Leads from phone, walk-in, referral, website and the wizard; claiming, follow-ups, a transparent priority score, team dashboard |
| **Quotations & orders** | Prices, discounts and GST computed on the server only; approval above a discount limit; sent quotations are frozen (revisions instead); acceptance creates the order and reserves stock |
| **Payments** | Recorded payments with references (never card details), voids with reasons, balances always derived by the server |
| **Installation & maintenance** | Visit booking with no double-booked technicians (enforced in the database), checklists, serial numbers, warranties, maintenance plans |
| **Service tickets** | Warranty check, SLA deadlines by priority, timelines with internal notes, parts from stock, customer confirmation |
| **AI triage** | Safety rule first (hazard words raise P1); optional Google Gemini or Anthropic Claude classifier with redaction, a strict schema, timeouts, budget and logging; keyword fallback; staff decide; every suggested priority explains itself |
| **AI assistant** | Chat for customers and staff with an allow-list of tools (catalogue, recommendation, approved documents, price preview, own tickets, draft enquiry). Prices and product cards come from the database; answers with unverifiable prices, discounts or dates are withheld; hazards get a fixed safety reply; enquiries need the customer's Confirm. Without an AI key it runs in a clearly labelled search mode |
| **Knowledge & service guidance** | Approved documents searched with PostgreSQL full-text search and audiences (customer, staff, technician-only checks); troubleshooting per ticket; a technician brief built from the records |
| **Reports** | Booked vs collected per month, funnel and conversion by source, SLA met/missed, technician workload, recommendation use; no forecast until there is enough history |
| **Roles** | Admin, sales executive, technician, customer portal, each limited on the server (out-of-scope records return 404) |

## Stack

**Backend:** Python 3.13 · FastAPI · Pydantic v2 · SQLAlchemy 2 (async) · Alembic · PostgreSQL 16 · pytest · ruff · mypy (strict)
**Frontend:** Next.js 16 · React 19 · TypeScript (strict) · Tailwind v4 · Vitest
**Ops:** GitHub Actions (lint, types, migrations round-trip, hostile-data SQL checks, tests, dependency audits, secret scan)

## Try it locally

Prerequisites: Python 3.13 + [uv](https://docs.astral.sh/uv/), Node 22 + pnpm 10, PostgreSQL 16 (or `docker compose up -d db`).

```bash
cd apps/api
cp .env.example .env                                   # set DATABASE_URL and TEST_DATABASE_URL
uv sync
uv run alembic upgrade head
SEED_DEMO_PASSWORD='<choose one>' uv run python -m app.scripts.seed
SEED_DEMO_PASSWORD='<same>' uv run python -m app.scripts.demo_story   # five months of demo history
uv run python -m app.scripts.knowledge_ingest           # approved documents (the seed also loads them)
uv run uvicorn app.main:create_app --factory --reload  # http://localhost:8000/api/v1/docs

cd ../web                                              # second terminal
cp .env.example .env.local
pnpm install
pnpm dev                                               # http://localhost:3000
```

Sign in as `admin@voltline.test`, `sales@voltline.test`, `tech@voltline.test` or `customer@voltline.test` with the seed password. [`docs/DEMO.md`](docs/DEMO.md) has a ten-minute walkthrough.

**Checks:** `uv run ruff check . && uv run mypy && uv run pytest` (API, needs `TEST_DATABASE_URL`) · `pnpm lint && pnpm typecheck && pnpm test` (web). **Evaluations:** `uv run python -m app.scripts.recommender_eval` · `assistant_eval` (offline) · `knowledge_eval` (needs the database).

### AI configuration (optional)

Voltline supports Google Gemini and Anthropic Claude through a provider-independent LLM interface.

To enable Google Gemini, configure the following in `apps/api/.env`:

```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_api_key
LLM_MODEL=gemini-3.5-flash-lite
GEMINI_BASE_URL=https://generativelanguage.googleapis.com
ASSISTANT_AI_ENABLED=true
LLM_TIMEOUT_SECONDS=30
LLM_MONTHLY_TOKEN_BUDGET=200000
```

The AI integration supports:

- Context-aware sales and product assistance.
- Database-grounded product information.
- Multi-turn conversations and structured function calling.
- Retrieval of approved knowledge documents.
- AI-assisted service ticket classification.
- Safety checks, token budgets, usage logging and fallback mechanisms.

Anthropic Claude remains supported as an alternative provider.

API keys must be stored exclusively in the backend environment or the hosting platform's secret store. Never expose them in the frontend or commit them to Git.

Without a configured AI provider, ticket triage uses rule-based classification and the assistant operates in search mode. Automated regression tests use mocked AI responses.

## Repository layout

```
apps/api      FastAPI modular monolith: one package per business module, routers → services → models
apps/web      Next.js app: staff app, customer portal, landing page
docs/         Product, architecture, database, API, AI, security, decisions (ADRs), progress
.github/      CI workflows and Dependabot
```

| Doc | Purpose |
|---|---|
| [PRD](docs/PRD.md) | Goals, roles, permissions, workflows, rules |
| [Architecture](docs/ARCHITECTURE.md) | Modules, API conventions, auth, jobs |
| [Database design](docs/DATABASE_DESIGN.md) | Schema, constraints, triggers, migrations |
| [API specification](docs/API_SPECIFICATION.md) | Endpoints as built |
| [AI design](docs/AI_DESIGN.md) | Recommender, assistant, triage, model, cost, privacy, evaluation |
| [Security](docs/SECURITY.md) | Controls and documented residual risks |
| [Decisions](docs/DECISIONS.md) | ADRs |
| [Demo guide](docs/DEMO.md) | Demo data and walkthrough |

## Honest limits

- Demo data is synthetic and the business is fictional.
- Recommendations are rule-based scoring, not machine learning.
- Triage quality has been measured only on a small synthetic set written by the developer; the AI path has not been evaluated with real tickets.
- The assistant's guards and document search are measured on synthetic datasets. Google Gemini has been verified through live API calls, structured function calling, multi-turn conversations and database-backed assistant smoke tests. Comprehensive real-world accuracy and production-scale performance evaluations remain pending. The knowledge documents are sample wording, not verified business policies.
- Passing tests is not a security certification; known residual risks are listed in [`docs/SECURITY.md`](docs/SECURITY.md).
