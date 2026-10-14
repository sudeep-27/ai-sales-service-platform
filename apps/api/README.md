# Voltline API (FastAPI)

Modular-monolith backend. See `../../docs/ARCHITECTURE.md` and `../../CLAUDE.md` for the rules.

## Layout

```
app/
  main.py            app factory (wiring only)
  core/              config, db, errors, logging, middleware, money, shared schemas
  api/               dependencies + versioned router aggregate (/api/v1)
  health/            liveness & readiness
  <module>/          router.py, schemas.py, models.py, service.py, repository.py, policies.py
  ai/                recommender, leadscore, triage, assistant, llm (no HTTP dependencies)
  models_registry.py imports all models for Alembic
alembic/             migrations (async env; URL from settings)
tests/unit           pure tests, no database
tests/integration    real PostgreSQL
```

## Commands

```bash
cp .env.example .env
uv sync                                   # creates .venv and uv.lock
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload
# → http://localhost:8000/api/v1/health/ready  ·  docs at /api/v1/docs

uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run lint-imports
uv run pytest --cov
```

Tests need PostgreSQL with a `voltline_test` database (`docker compose up -d db` from the repo root creates both databases).
