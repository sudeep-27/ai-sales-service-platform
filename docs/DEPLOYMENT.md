# Deployment

## 1. Topology

| Component | Platform | Notes |
|---|---|---|
| Frontend | **Vercel** (Next.js) | Production on `main`; preview deployment per PR |
| Backend API | **Render** Web Service (Docker or native Python) | `uvicorn app.main:app` behind Render TLS; health check `/health/ready` |
| Database | **Managed PostgreSQL** | See §2 for provider choice |
| Object storage | Cloudflare R2 (S3 API) | Buckets: `public-assets`, `private-docs` |
| Email | Resend or Brevo (transactional) | Domain-verified sender (SPF/DKIM) |
| Errors | Sentry (frontend + backend projects) | |
| Uptime | UptimeRobot / Better Stack | Pings frontend + `/health/ready` every 5 min |
| Scheduled jobs | Render Cron Job **or** GitHub Actions `schedule` | Calls `POST /internal/jobs/{name}` with `X-Job-Secret` |

## 2. Hosting trade-offs you must decide (free vs. paid)

Free tiers change often — verify current terms before relying on them. As of this writing, the known constraints are:

- **Render free web services sleep when idle**, so the first request after inactivity can take tens of seconds. For a portfolio demo this is the most visible problem (a recruiter clicks your link and sees a spinner). Options: (a) paid Render instance (cheapest paid tier), (b) accept it and show a friendly "waking up the server" state in the UI, (c) a keep-alive ping (works but is against the spirit of free tiers — not recommended).
- **Render's free PostgreSQL has expired after a limited period** in recent policy versions, which is unsuitable for a "live" project. **Recommendation:** use **Neon** (serverless Postgres, free tier, also gives **database branching**, so each preview can get its own DB branch) or **Supabase Postgres**, or a paid Render Postgres. The app only needs a `DATABASE_URL`, so this is swappable.
- Render Cron Jobs are a paid feature → use **GitHub Actions scheduled workflows** for free scheduling (granularity ~5+ min, may be delayed; fine for daily/hourly jobs).

**Default plan (₹0 budget):** Vercel Hobby + Render free web service + Neon free Postgres + R2 free + GitHub Actions schedules, with a UI cold-start notice.
**Recommended plan for interviews/demo days:** upgrade only the Render web service to the lowest paid tier.

## 3. Repository & branches

- `main` = production. Protected: PR required, CI must pass, linear history (squash merge).
- Feature branches `feat/<module>-<short>`; Conventional Commits.
- Tags `v0.x.y` on releases; CHANGELOG generated from commits.

## 4. Environment variables

**Backend (Render)** — never in Git:
```
APP_ENV=production|staging
DATABASE_URL=postgresql+asyncpg://...      # pooled URL; sslmode=require
DATABASE_URL_MIGRATIONS=postgresql+psycopg://...  # direct (non-pooled) URL for Alembic
JWT_SECRET=<32+ random bytes>
JOB_SECRET=<random>
CORS_ALLOWED_ORIGINS=https://<prod>.vercel.app,https://<custom-domain>
FRONTEND_BASE_URL=https://...
S3_ENDPOINT=... S3_ACCESS_KEY_ID=... S3_SECRET_ACCESS_KEY=... S3_BUCKET_PUBLIC=... S3_BUCKET_PRIVATE=...
EMAIL_PROVIDER_API_KEY=... EMAIL_FROM=...
# Google Gemini AI configuration
LLM_PROVIDER=gemini
GEMINI_API_KEY=...
LLM_MODEL=gemini-3.5-flash-lite
GEMINI_BASE_URL=https://generativelanguage.googleapis.com
ASSISTANT_AI_ENABLED=true
LLM_TIMEOUT_SECONDS=30
LLM_MONTHLY_TOKEN_BUDGET=200000
SENTRY_DSN=...
```
**Frontend (Vercel):**
```
API_INTERNAL_URL=https://<render-service>.onrender.com   # server-only, used by rewrites/RSC fetch
NEXT_PUBLIC_SENTRY_DSN=...                                # public by nature
NEXT_PUBLIC_APP_NAME=...
```
No secret ever uses the `NEXT_PUBLIC_` prefix. `.env.example` files list names with dummy values.

## 5. Request routing, CORS, HTTPS

- `next.config` rewrites `/api/:path*` → `${API_INTERNAL_URL}/api/:path*`. Browser sees one origin → first-party cookies, no CORS preflight in normal use.
- `/api/v1/internal/*` is **not** rewritten (blocked at the Next.js layer) and additionally protected by `JOB_SECRET`.
- Backend CORS allowlist still configured (exact origins, no `*` with credentials). Preview origins matched by a strict regex for this project's Vercel preview pattern, only in staging.
- `TrustedHostMiddleware` + HTTPS redirect; secure cookies always.

## 6. Database migrations

- Alembic runs as a **pre-deploy step** (Render "Pre-Deploy Command" on paid; on free tier, run from the GitHub Actions deploy job against `DATABASE_URL_MIGRATIONS` before triggering the Render deploy hook).
- Rules: expand → migrate → contract for breaking changes (add column nullable → backfill → enforce NOT NULL in a later release); never edit a migration that reached production; CI checks `alembic upgrade head` then `alembic downgrade -1` on a fresh DB and that models match migrations (`alembic check`).

## 7. CI/CD pipelines (GitHub Actions)

| Workflow | Trigger | Steps |
|---|---|---|
| `ci-api.yml` | PR / push touching `apps/api` | ruff, mypy, import-linter, pytest (Postgres service), coverage gate, pip-audit, bandit, alembic check |
| `ci-web.yml` | PR / push touching `apps/web` | pnpm install, eslint, tsc, vitest, build, API client freshness check |
| `e2e.yml` | PR (label `e2e`) + push to `main` | docker compose stack (api + db + web), seed, Playwright |
| `security.yml` | PR + weekly | gitleaks, dependency review |
| `deploy-api.yml` | push to `main` after CI | run migrations → call Render deploy hook → poll `/health/ready` → smoke tests |
| `jobs.yml` | `schedule` (cron) | call internal job endpoints (outbox dispatch, quote expiry, maintenance reminders, SLA flags, lead score decay) |
| `ai-eval.yml` | nightly / manual | assistant grounding & triage evals against real LLM; report artifact |

Vercel deploys the frontend via its GitHub integration (preview per PR, production on `main`).

## 8. Preview environments

- Frontend: Vercel preview per PR, pointing at the **staging** API.
- Backend: single shared staging service (`main` of staging DB). With Neon, optional: per-PR DB branch + ephemeral Render preview (paid feature) — out of scope for MVP.

## 9. Deployment verification

After each production deploy (automated in `deploy-api.yml` and a Playwright smoke suite):
1. `/health/ready` returns 200 and reports migration head == expected.
2. Login as seeded demo admin works.
3. Catalogue page renders with products.
4. Create & delete a draft quotation in a dedicated "smoke test" customer.
5. Sentry receives no new error spike in 10 minutes.

## 10. Rollback

- **Frontend:** Vercel "Instant Rollback" to previous deployment.
- **Backend:** Render rollback to previous deploy.
- **Database:** migrations are backward-compatible for one release (expand/contract), so rolling back code without rolling back schema is safe. Destructive migrations require a manual backup snapshot first. Point-in-time restore available on managed Postgres plans (verify per provider).
- Runbook in this file is updated after any incident (`docs/PROGRESS.md` incident log).

## 11. Demo deployment

Public URL exposes: marketing catalogue + recommendation flow + assistant (anonymous, rate-limited) and **demo logins** for each role (read-mostly, data reset nightly by a job). Demo credentials shown on the login page for reviewers.
