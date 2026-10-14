# Product Requirements Document

**Product:** AI-Powered Sales, Product Recommendation and Service Management System (working name: **Voltline**, rename freely)
**Status:** Draft v0.1 (architecture phase)
**Owner:** Jivith
**Last updated:** 2026-10-14

---

## 1. Problem

A small-to-mid business in Karnataka sells and installs solar systems, CCTV systems and water purifiers. Today its lifecycle typically runs on WhatsApp, phone calls, paper quotations and spreadsheets. That causes:

- Leads lost because nobody followed up on time.
- Quotations with wrong or outdated prices; no record of what was quoted.
- Customers sold the wrong size of system (an undersized solar plant, a purifier that cannot handle the local TDS).
- Service complaints with no owner, no history and no warranty check.
- No view of which products, salespeople or technicians perform well.

## 2. Product vision

One system that carries a customer from **discovery → recommendation → enquiry → follow-up → quotation → order → installation → maintenance → service → feedback**, with AI used where it gives a defensible benefit: sizing and recommending products, answering catalogue questions, triaging complaints and prioritising leads.

The data model and code must allow new product categories (e.g. inverters, home automation) and later new businesses (tenants) without a rewrite.

## 3. Goals and success criteria

Success criteria are measurable **in the deployed app**, with seeded and real demo data. Business-impact numbers (conversion uplift etc.) cannot be claimed without a real pilot and are listed as pilot metrics only.

| # | Goal | Measurable criterion (MVP) |
|---|------|----------------------------|
| G1 | No lead goes unattended | Every lead has an owner and a `next_follow_up_at`; overdue follow-ups appear on the sales dashboard; 100% enforced by validation |
| G2 | Accurate, traceable quotations | Quotation totals computed server-side with `Decimal`; prices/tax snapshotted on items; 0 float money fields (enforced by test + lint check) |
| G3 | Right-sized recommendations | Recommendation engine passes a fixture suite of ≥ 30 hand-verified scenarios (10 per category) with 100% hard-filter correctness and expected top-1 in ≥ 90% |
| G4 | Every complaint owned and tracked | Ticket has status, priority, assignee and SLA due time; warranty status auto-resolved for registered products |
| G5 | Grounded AI assistant | 0 prices or specs in assistant answers that do not exist in the catalogue, measured on a 50-question evaluation set |
| G6 | Production-grade engineering | Public URL; CI green on main; backend coverage ≥ 80% on domain/service layers; p95 API latency < 400 ms for list endpoints at seed scale |

**Pilot metrics (only if a real business uses it):** lead-to-order conversion rate, median time to first response, median ticket resolution time, % tickets resolved within SLA, average feedback rating.

## 4. Users and roles

| Role | Who | Primary jobs |
|------|-----|--------------|
| **Admin** | Business owner / manager | Manage catalogue, prices, users, inventory; view all reports; approve discounts above limit |
| **Sales Executive** | Field/office salesperson | Work leads, run recommendations with customers, create quotations, convert to orders |
| **Technician** | Installer / service engineer | See assigned installations and tickets, update status, record work done and parts used |
| **Customer** | End customer (home or business) | Browse catalogue, get a recommendation, enquire, view quotations/orders, raise service requests, give feedback |

A user has exactly one role in the MVP. Roles are data (role → permissions), so new roles (e.g. "Inventory Manager") can be added without code changes to the permission checks.

## 5. Permission matrix (MVP)

Legend: **A** all records · **O** own/assigned records only · **R** read-only · – none

| Resource / action | Admin | Sales | Technician | Customer |
|---|---|---|---|---|
| Catalogue: view | A | A | A | A (published only) |
| Catalogue: create/edit/archive, set prices | A | – | – | – |
| Inventory: view | A | R | R | – |
| Inventory: adjust / receive stock | A | – | – | – |
| Customers: view | A | A* | O (via assignment) | O (self) |
| Customers: create/edit | A | A | – | O (own profile) |
| Leads: view | A | O + unassigned pool | – | – |
| Leads: create/edit/assign | A (assign any) | O (edit), create | – | Creates via enquiry |
| Recommendations: run | A | A | – | O |
| Quotations: create/edit draft | A | O | – | – |
| Quotations: discount > limit | Approve | Request | – | – |
| Quotations: send / view | A | O | – | O (sent to them) |
| Quotation: accept/reject | A (on behalf) | O (on behalf) | – | O |
| Orders: create from quotation | A | O | – | – |
| Orders: cancel | A | Request | – | Request |
| Payments: record | A | O (their orders) | – | – |
| Installations/appointments: schedule | A | O (their orders) | – | – |
| Installations: update progress | A | R | O | R (own) |
| Service tickets: create | A | A | A | O |
| Service tickets: assign | A | – | – | – |
| Service tickets: update/resolve | A | R | O | R + comment (own) |
| Feedback: submit | – | – | – | O |
| Reports/analytics | A | O (own performance) | O (own) | – |
| Users & roles | A | – | – | – |
| Audit log | A (R) | – | – | – |

\* Default: sales can see all customers so they can check duplicates and history. Configurable later.

## 6. Core workflows

### W1 Discovery & recommendation
1. Visitor/customer opens catalogue or "Find the right system".
2. Chooses category; answers a short guided questionnaire (e.g. solar: monthly units or bill, sanctioned load, roof area, phase, budget, net-metering interest).
3. Engine returns top 3 ranked options with **per-factor explanation** and any items excluded with reason.
4. Customer can save, ask the assistant, or "Request a quote" → creates/updates Customer + Lead with the recommendation attached.

### W2 Lead management
1. Leads come from: website enquiry, recommendation flow, walk-in/phone (entered by sales), referral.
2. Duplicate check by normalised phone/email; merge suggestion if found.
3. Lead auto-scored (transparent points, see AI_DESIGN) and assigned (round-robin among active sales for that category, or manual by admin).
4. Sales logs activities (call, visit, WhatsApp, note) and must set next follow-up unless lead closed.
5. Statuses: `new → contacted → qualified → site_survey → quoted → won | lost` (`lost` requires reason).

### W3 Quotation
1. Sales creates quotation from lead (optionally prefilled from a recommendation).
2. Items pull current price & tax rate; **snapshotted** onto the item.
3. Discounts: per-line or overall; above the configured limit → `pending_approval` → admin approves/rejects.
4. Statuses: `draft → (pending_approval) → sent → accepted | rejected | expired`. Sent quotations are **immutable**; changes create a new **revision** (v2, v3) linked to the same quotation number.
5. PDF generated server-side; customer sees it in portal.

### W4 Order
1. Accepted quotation → order (one click; copies snapshot items; quotation becomes `converted`).
2. Stock **reserved** for stocked items; if insufficient, order still created with `awaiting_stock` flag.
3. Payments recorded (advance, balance; method; reference). Balance due computed.
4. Statuses: `confirmed → scheduled → installing → installed → closed`, with `cancelled` (with reason, releases reservation).

### W5 Installation
1. Appointment created for an order with date/time window and technician(s).
2. Technician conflict check (no overlapping appointments).
3. Technician updates: `scheduled → en_route → in_progress → completed | needs_revisit`, records serial numbers, photos and checklist.
4. On completion: stock moves from reserved to issued; **installed assets** created with serial numbers; **warranty** records created from product warranty terms; maintenance schedule generated (e.g. purifier filter change every 6 months, solar panel cleaning/inspection).

### W6 Service request
1. Customer (portal), sales or admin raises ticket against an installed asset (or free-text if unknown).
2. AI classifies category/urgency and summarises; suggests **approved** troubleshooting steps. Human can override every field.
3. Warranty/AMC status resolved automatically → ticket marked `in_warranty | out_of_warranty | amc`.
4. Admin assigns technician; SLA due time computed from priority.
5. Statuses: `open → assigned → in_progress → on_hold(waiting parts/customer) → resolved → closed`, plus `reopened`.
6. Technician records diagnosis, action, parts used (stock movement), chargeable amount if out of warranty.

### W7 Maintenance
Scheduled maintenance records surface on the admin dashboard X days before due; one-click converts to an appointment/ticket. Reminder notification sent to customer.

### W8 Feedback
After an installation or ticket is closed, customer gets a feedback request (rating 1–5 + comment). Low rating (≤ 2) creates a follow-up task for admin.

## 7. Business rules and edge cases

- **Money:** `NUMERIC(12,2)` in DB, `Decimal` in Python, string in JSON. Rounding `ROUND_HALF_UP` at line level, then sum. Currency INR in MVP; currency code stored for future.
- **Tax:** GST rate stored per product (configurable, not hardcoded — rates change; solar components can have different rates). Snapshotted on quote/order items. CGST/SGST vs IGST split by place of supply is phase 2; MVP shows a single GST line.
- **Prices change after a quote is sent:** the quote keeps snapshot prices until `valid_until`; expired quotes cannot be accepted, must be revised.
- **Product archived while on an open quote:** quote remains valid; product cannot be added to new quotes.
- **Duplicate customers:** unique per organisation on normalised phone (E.164) where present; email unique when present.
- **Stock:** on-hand never negative (DB check constraint); concurrent reservations serialised with row lock (`SELECT … FOR UPDATE`).
- **Technician double booking:** blocked by overlap check (PostgreSQL exclusion constraint on `tstzrange`).
- **Ticket on asset with expired warranty:** allowed; marked chargeable; admin can override to goodwill.
- **Lead reassignment:** history preserved via activity log.
- **Customer self-registration with an existing staff-created customer record:** link by verified email/phone match, never silently.
- **Deleting:** financial and service records are never hard-deleted; they are cancelled/archived. Personal data erasure request → anonymise PII, keep financial aggregates.
- **Time:** all timestamps `timestamptz` stored UTC; displayed in `Asia/Kolkata` (organisation setting).

## 8. MVP vs advanced

### MVP (must ship with public URL)
- Auth (email + password), role-based access, user management.
- Catalogue with categories, category-specific specifications, images, prices, tax rate, warranty terms.
- Inventory: stock levels, receipts, adjustments, reservations, movement ledger.
- Customers, leads, activities, follow-ups, assignment.
- Recommendation engine for all three categories with explanations.
- Quotations with revisions, discount approval, PDF.
- Orders, payment records, installations/appointments, installed assets, warranties, maintenance schedules.
- Service tickets with AI triage (classification + summary + approved troubleshooting).
- Grounded sales assistant (catalogue Q&A + recommendation tool).
- Transparent lead score.
- Dashboards: sales pipeline, revenue by period/category, ticket SLA, technician workload.
- In-app notifications + email for key events.
- Feedback.
- Audit log for sensitive actions.
- Customer portal (view quotes/orders, raise tickets, feedback).

### Advanced (post-MVP)
- Online payments (Razorpay) with webhook reconciliation.
- WhatsApp/SMS notifications; phone OTP login.
- Full GST invoicing (CGST/SGST/IGST, HSN codes, e-invoice).
- AMC contracts and renewals billing.
- Technician mobile PWA with offline mode and route planning.
- ML-based lead scoring and complaint classifier (when labelled data is sufficient).
- Sales forecasting (when ≥ 24 months of data).
- Multi-tenant self-serve onboarding for other businesses, custom domains.
- Kannada/Hindi UI localisation.

## 9. Non-functional requirements

| Area | Requirement |
|---|---|
| Security | OWASP ASVS L1 baseline; argon2id passwords; httpOnly secure cookies; server-side authorisation on every endpoint; rate limiting on auth & AI endpoints; secrets only in platform env vars |
| Privacy | Collect minimum PII; India DPDP Act 2023 principles: purpose limitation, consent for marketing, access/erasure on request; PII never sent to the LLM unless needed (names/phones stripped from complaint text before classification) |
| Performance | p95 < 400 ms for standard API calls at seed scale (≈ 5k customers, 20k leads, 50k movements); recommendation < 300 ms; assistant first token < 3 s |
| Availability | Target 99% on paid tier. On free tier, cold starts are accepted and documented (see DEPLOYMENT) |
| Scalability | Modular monolith, stateless API, horizontal scaling possible; tenant column on all business tables |
| Maintainability | Typed end-to-end (Pydantic → OpenAPI → generated TS client); lint/format/type-check in CI; ADRs for decisions |
| Accessibility | WCAG 2.2 AA for core flows; keyboard navigable; visible focus; contrast ≥ 4.5:1 |
| Observability | Structured JSON logs with request IDs; error tracking (Sentry); health and readiness endpoints |
| Compatibility | Last 2 versions of Chrome, Edge, Firefox, Safari; responsive from 360 px |

## 10. Assumptions (defaults — change any of these)

1. **Single business in MVP**, but every business table carries `organization_id` (multi-tenant-ready).
2. **Customer portal is in MVP** (customer login). Customers can also exist without logins (created by staff).
3. **Payments are recorded, not processed** in MVP (cash/UPI/bank transfer reference entered manually).
4. **Email** is the only outbound channel in MVP (via a transactional provider such as Resend/Brevo).
5. **One LLM provider** behind an interface; app works with AI features degraded (not broken) if the LLM is unavailable.
6. **English UI** in MVP.
7. Hosting budget is free/low-tier; see DEPLOYMENT for the trade-offs this forces.

## 11. Open questions (answers change the architecture)

See the summary in `DECISIONS.md` → "Pending decisions".
