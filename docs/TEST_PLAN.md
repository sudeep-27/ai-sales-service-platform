# Test Plan

## 1. Principles
- Business rules are tested at the **service/domain** level, not only through the UI.
- Integration tests run against **real PostgreSQL** (constraints, locks and exclusion constraints are part of the design; SQLite would hide bugs).
- AI features are evaluated with fixed datasets and the results are reported honestly, including failures.
- Every bug fixed gets a regression test.

## 2. Pyramid & tooling

| Level | Tooling | Target |
|---|---|---|
| Unit (domain) | pytest, Hypothesis | money/tax maths, state machines, recommender, lead score, policies — ≥ 90% coverage of `domain`/`ai` pure modules |
| Integration | pytest + Postgres (docker compose service in CI; testcontainers locally optional) | repositories, transactions, locking, triggers, migrations |
| API | pytest + `httpx.AsyncClient` + factory_boy | auth flows, permission matrix, error contracts, idempotency |
| Frontend unit | Vitest + Testing Library | formatters, form validation, components with logic |
| E2E | Playwright (Chromium in CI; WebKit/Firefox weekly) | critical journeys |
| AI eval | pytest-based harness | see AI_DESIGN evaluation sections |
| Non-functional | k6 or Locust (light), axe-core via Playwright, Lighthouse CI | latency, accessibility, performance budgets |

Each test gets a transaction that is rolled back (fast isolation); tests needing commits (locking/concurrency) use a separate truncating fixture.

## 3. Must-have test cases

**Money & quotations**
- Line/discount/tax rounding (ROUND_HALF_UP) with known fixtures; totals invariant `grand = subtotal − discount + tax`.
- No `float` anywhere in money paths (static check: grep/ruff custom rule + Pydantic types).
- Price change after sending doesn't alter sent quotation; sent quote immutable (DB trigger test).
- Expired quote cannot be accepted (`QUOTE_EXPIRED`).
- Discount above limit requires approval; sales cannot self-approve.
- Revision creates v2, v1 becomes `superseded`.

**Orders & inventory**
- Accept → order created exactly once with same `Idempotency-Key` (concurrent double click test).
- Concurrent reservations for last unit: one succeeds, other gets `INSUFFICIENT_STOCK` (two parallel sessions).
- Stock never negative (constraint); ledger sum equals on-hand (reconciliation).
- Cancel releases reservations.
- Payment over balance rejected; void restores balance.

**Field service**
- Overlapping appointment for same technician rejected by exclusion constraint.
- Completing installation creates assets, warranties (correct end dates) and maintenance schedules.

**Support**
- Ticket created even when LLM fails; triage marked pending.
- Safety keywords force `critical`.
- Warranty status resolved correctly (in / out / AMC, boundary dates).
- Customers never see internal notes or non-customer-safe KB steps.

**Security**
- Route inventory test: every route has a permission dependency or is on the public allowlist.
- Permission matrix: parametrised test over (role × endpoint × expected status).
- IDOR: customer A cannot fetch customer B's quotation/ticket (expect 404).
- Org isolation: user of org 1 cannot access org 2 data.
- Refresh token reuse revokes the family.
- Login rate limit.

**Recommender**
- 30+ golden scenarios; property tests for determinism and monotonicity; exclusion reasons present.

**Assistant**
- With `FakeLLM`: tool routing, grounding check blocks invented numbers, fallback on timeout.
- Nightly real-LLM eval on 50-question set; report artifact.

## 4. E2E journeys (Playwright)
1. Visitor → solar recommendation → request quote → lead appears for sales.
2. Sales → open lead → log call → create quotation from recommendation → send.
3. Customer → login → accept quotation → sees order.
4. Admin → schedule installation → technician completes with serials → asset & warranty visible to customer.
5. Customer → raise ticket on asset → AI triage shown to admin → assign → technician resolves → customer gives feedback.
6. Admin → approve discount → dashboard numbers update.

## 5. Quality gates (CI)
- All tests green; backend coverage ≥ 80% overall, ≥ 90% for `ai/recommender`, `ai/leadscore`, `sales/domain`.
- ruff, mypy (strict on `app/`), eslint, tsc no errors.
- Lighthouse (marketing pages): performance ≥ 85, accessibility ≥ 95.
- axe: no serious/critical violations on the 10 main pages.

## 6. Pre-release manual checklist
- Fresh-DB migrate + seed works; demo logins work.
- No secrets in bundle (`grep` built `.next` for key patterns); security headers present.
- Mobile (360 px) check of portal & technician screens.
- Restore drill from backup completed in the last 90 days (once in production use).
