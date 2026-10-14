# Convenience wrappers. Each target is a plain command you can also run directly.
.PHONY: setup db api web migrate test lint check

setup:            ## Install dependencies for both apps (creates lockfiles on first run)
	cd apps/api && uv sync
	cd apps/web && pnpm install

db:               ## Start local PostgreSQL
	docker compose up -d db

migrate:          ## Apply database migrations
	cd apps/api && uv run alembic upgrade head

api:              ## Run the backend on :8000
	cd apps/api && uv run uvicorn app.main:create_app --factory --reload

web:              ## Run the frontend on :3000
	cd apps/web && pnpm dev

lint:             ## Lint, format-check and type-check everything
	cd apps/api && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports
	cd apps/web && pnpm lint && pnpm format:check && pnpm typecheck

test:             ## Run all automated tests
	cd apps/api && uv run pytest --cov
	cd apps/web && pnpm test

check: lint test  ## Everything CI runs, plus the production build
	cd apps/web && pnpm build
