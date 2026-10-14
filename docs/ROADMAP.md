# Roadmap

Phases are ordered so that **every phase ends deployed at the public URL** — no big-bang deployment at the end. Durations assume part-time student pace and are estimates.

## Phase 0 — Foundation (≈1 week)
Monorepo, tooling, CI, deployed "hello" stack.
- apps/api: FastAPI skeleton, settings, structlog, error handler (Problem Details), health endpoints, async SQLAlchemy, Alembic baseline, pytest with Postgres.
- apps/web: Next.js + TS + Tailwind + shadcn/ui, design tokens, app shell layout, API rewrite.
- docker-compose (Postgres, MinIO), Makefile/justfile, pre-commit (ruff, gitleaks, prettier).
- GitHub Actions ci-api, ci-web; Vercel + Render + Neon wired; Sentry.

**Acceptance:** public URL shows the shell; `/api/v1/health/ready` green through the Vercel domain; CI green; no secrets in repo (gitleaks clean).

## Phase 1 — Identity, tenancy, catalogue, inventory (≈2 weeks)
- Organisations, users, roles/permissions, login/refresh/logout, password reset, `/me`, user admin.
- Categories, attribute definitions, products (JSONB specs validated), images (R2 presigned), price history.
- Stock locations, levels, movements, receipts/adjustments.
- Public catalogue pages (ISR) + staff catalogue/inventory screens.
- Audit log infrastructure; seed script.

**Acceptance:** each role logs in and sees only its navigation; permission-matrix tests pass; admin creates a product with category-specific specs and the public page shows it; stock adjustments produce ledger rows and on-hand never negative.

## Phase 2 — CRM and recommendation engine (≈2 weeks)
- Customers (dedupe), addresses, leads, activities, follow-ups, assignment, public enquiry.
- Recommendation engine for solar, CCTV, purifier (rules + scoring + explanations), questionnaire UI, runs persisted.
- Transparent lead score with breakdown.
- Sales dashboard: my overdue follow-ups, hot leads.

**Acceptance:** golden recommender suite (≥ 30 scenarios) passes with 100% hard-filter correctness and ≥ 90% top-1; anonymous visitor can run a recommendation and request a quote that becomes a scored, assigned lead; a lead cannot be saved open without a follow-up date.

## Phase 3 — Quotations, orders, payments (≈2 weeks)
- Quotations with revisions, approval workflow, PDF, send via email (outbox), customer portal accept/reject.
- Orders from quotations, stock reservation, payments, cancellation.

**Acceptance:** E2E journeys 2, 3 and 6 pass; concurrency tests (double accept, last-unit reservation) pass; money tests prove no float usage; sent quotations are immutable at DB level.

## Phase 4 — Field service, warranty, maintenance (≈1.5 weeks)
- Technician profiles, appointments with exclusion constraint, availability view, technician mobile "Today" screen.
- Installation completion → assets, warranties, maintenance schedules; reminder job.

**Acceptance:** E2E journey 4 passes; double booking impossible; maintenance due list correct for boundary dates.

## Phase 5 — Support and AI triage (≈1.5 weeks)
- Service tickets, timeline, SLA, parts used, KB articles with approval.
- LLM layer (client, redaction, logging, budgets), triage (classification + summary + KB suggestions), safety rule.

**Acceptance:** E2E journey 5 passes; ticket creation works with LLM disabled; triage eval report produced (macro-F1, critical recall — reported as measured, on a dataset marked synthetic if so).

## Phase 6 — Sales assistant (≈1.5 weeks)
- Tool-calling assistant with streaming, product cards, enquiry handoff, grounding guard, rate limits.

**Acceptance:** grounding eval: 100% of numbers traceable to tool output on the 50-question set (or failures documented and fixed); adversarial prompts refused; fallback path verified.

## Phase 7 — Reporting, notifications, feedback, polish (≈1.5 weeks)
- Reports & dashboards, in-app notifications, feedback with low-rating follow-up.
- Accessibility pass, performance budgets, demo data reset job, README with screenshots & architecture diagram.

**Acceptance:** all 6 E2E journeys green on production; Lighthouse/axe gates pass; README documents setup, architecture, AI honesty notes, and evaluation results.

## Phase 8+ — Advanced (post-MVP, pick based on goals)
Razorpay payments · WhatsApp/SMS · GST invoicing · AMC billing · technician PWA offline · ML lead score & classifier when data allows · forecasting when ≥ 24 months · multi-tenant onboarding · Kannada UI.

**Total MVP estimate:** ~13–15 weeks part-time. If time is short, the cut line is: Phase 6 (assistant) can shrink to catalogue Q&A only, and Phase 7 reports can be reduced to three charts. Do **not** cut tests or deployment.
