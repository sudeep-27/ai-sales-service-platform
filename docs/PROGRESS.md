# Progress Log

Update at the end of every working session: what changed, what's next, blockers.

## Current phase
**Architecture & planning** (before Phase 0)

## Status by phase
| Phase | Status |
|---|---|
| Architecture & docs | ✅ Draft v0.1 complete — awaiting answers to pending decisions P1–P5 |
| 0 Foundation | ⏳ Not started |
| 1 Identity, catalogue, inventory | ⏳ |
| 2 CRM & recommender | ⏳ |
| 3 Quotations, orders, payments | ⏳ |
| 4 Field service | ⏳ |
| 5 Support & triage | ⏳ |
| 6 Assistant | ⏳ |
| 7 Reporting & polish | ⏳ |

## Log
### 2026-10-14
- Created PRD, ARCHITECTURE, DATABASE_DESIGN, API_SPECIFICATION, AI_DESIGN, SECURITY, DEPLOYMENT, TEST_PLAN, DESIGN_SYSTEM, ROADMAP, DECISIONS, CLAUDE.md.
- Next: confirm P1–P5 in DECISIONS.md, then start Phase 0.

## Blockers / risks being watched
| Risk | Impact | Mitigation |
|---|---|---|
| Free-tier cold starts / DB expiry | Demo looks broken | Neon DB; cold-start UI; optional paid instance (P1) |
| Scope too large for timeline | Unfinished project | Phase-by-phase deployment; documented cut line in ROADMAP |
| Recommender rules not realistic | Weak credibility | Validate golden scenarios with an installer/business owner |
| LLM cost/availability | AI features fail | Budgets, rate limits, fallbacks, FakeLLM in tests |
| Async SQLAlchemy pitfalls | Bugs, N+1 | `lazy="raise"`, explicit loading, integration tests |

## Incident log
_None yet._
