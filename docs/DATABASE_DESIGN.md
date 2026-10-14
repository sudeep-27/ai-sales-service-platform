# Database Design

**Engine:** PostgreSQL 16+ (managed) · **ORM:** SQLAlchemy 2.x · **Migrations:** Alembic

## 1. Global conventions

| Convention | Rule |
|---|---|
| Primary keys | `id UUID` generated in the app as **UUIDv7** (time-ordered → good index locality, safe to expose, no enumeration) |
| Human-readable numbers | Separate unique columns: `QT-2026-00042`, `SO-2026-00017`, `TK-2026-00103`, generated from `document_sequences` with row lock |
| Tenancy | Every business table has `organization_id UUID NOT NULL REFERENCES organizations(id)`; composite indexes start with `organization_id`; uniqueness rules are **per organisation** |
| Timestamps | `created_at`, `updated_at` `timestamptz NOT NULL DEFAULT now()`; all UTC |
| Actor | `created_by`, `updated_by` UUID → users (nullable for system/customer actions) |
| Optimistic locking | `version INTEGER NOT NULL DEFAULT 1` on mutable aggregates (quotations, orders, tickets, products, leads) |
| Money | `NUMERIC(12,2)`; quantities `NUMERIC(12,3)` where fractional (cable metres) else `INTEGER`; percentages `NUMERIC(5,2)`; `currency CHAR(3) DEFAULT 'INR'` on monetary documents |
| Enums | PostgreSQL native enums avoided (painful migrations) → `TEXT` + `CHECK (status IN (...))`, mirrored by Python `StrEnum` |
| Soft delete | Catalogue/master data: `archived_at timestamptz NULL`. Transactional records: never deleted, use status (`cancelled`) |
| FK delete policy | Default `ON DELETE RESTRICT`. `CASCADE` only for pure children owned by a parent that itself is never deleted in normal flow (e.g. quotation_items when a **draft** quotation is deleted). `SET NULL` for optional informational links (e.g. lead.assigned_to when a user is removed — users are deactivated, not deleted, in practice) |
| Naming | snake_case, plural table names, FK `<entity>_id`, index `ix_<table>_<cols>`, unique `uq_…`, check `ck_…` (SQLAlchemy naming convention configured so Alembic names are deterministic) |
| JSONB | Only for genuinely variable data (product specifications, recommendation inputs/explanations, AI payloads, audit diffs). Never for data we filter/join on routinely without a GIN index |

## 2. Entity overview

```
organizations ─┬─ users ── user_roles ── roles ── role_permissions ── permissions
               ├─ categories ── attribute_definitions
               │      └─ products ── product_images, product_prices(history)
               │             └─ stock_levels ── stock_locations
               │             └─ stock_movements
               ├─ customers ── customer_addresses
               │      └─ leads ── lead_activities
               │      └─ recommendation_runs ── recommendation_items
               │      └─ quotations ── quotation_items
               │             └─ orders ── order_items, payments, stock_reservations
               │                    └─ appointments ── appointment_technicians
               │                    └─ installed_assets ── warranties
               │                                         └─ maintenance_schedules
               │      └─ service_tickets ── ticket_events, ticket_parts
               │      └─ feedback
               ├─ technicians (profile on users)
               ├─ kb_articles (troubleshooting)
               ├─ notifications, outbox_messages
               ├─ ai_interactions
               └─ audit_logs
```

## 3. Tables

> Columns `id, organization_id, created_at, updated_at` are implied on every table unless stated; listed only where special.

### 3.1 Tenancy & identity

**organizations** — `id, name, slug UNIQUE, timezone DEFAULT 'Asia/Kolkata', currency DEFAULT 'INR', settings JSONB` (discount approval limit %, SLA hours per priority, quote validity days), `gstin NULL`.

**users** — `email CITEXT, phone TEXT NULL (E.164), password_hash TEXT, full_name, is_active BOOL, email_verified_at, last_login_at`.
- `UNIQUE (organization_id, email)`.
- Users are deactivated, not deleted.

**roles** — `name, is_system BOOL` · `UNIQUE (organization_id, name)`. System roles seeded: admin, sales_executive, technician, customer.

**permissions** — global table (no org): `code TEXT PK` e.g. `quotation:approve`, `description`.

**role_permissions** — `role_id → roles CASCADE, permission_code → permissions RESTRICT`, PK both.

**user_roles** — `user_id → users CASCADE, role_id → roles RESTRICT`, PK both. (MVP enforces one role via service; table allows many later.)

**refresh_tokens** — `user_id, token_hash UNIQUE, family_id, expires_at, revoked_at, replaced_by, user_agent, ip`. Index `(user_id)`, `(family_id)`.

**password_reset_tokens** — `user_id, token_hash UNIQUE, expires_at, used_at`.

**technician_profiles** — `user_id PK → users, skills TEXT[]` (solar, cctv, purifier), `service_area TEXT, is_available BOOL, max_jobs_per_day INT`.

### 3.2 Catalogue

**categories** — `parent_id NULL → categories, name, slug, is_active, sort_order` · `UNIQUE (organization_id, slug)`.

**attribute_definitions** — category-specific spec schema:
`category_id → categories, key, label, data_type CHECK IN ('number','integer','text','boolean','enum'), unit NULL ('W','kWh','L/hr','MP','ppm'), enum_values TEXT[] NULL, is_required, is_filterable, is_recommendation_input, sort_order` · `UNIQUE (category_id, key)`.

> Design choice: specifications are stored as `products.specifications JSONB` validated **at write time** against `attribute_definitions` (Pydantic model built dynamically). Rejected alternatives: EAV tables (query pain, weak typing) and per-category tables (schema change per new category). See ADR-005.

**products** — `category_id, sku, name, slug, brand, model, short_description, description, specifications JSONB, unit_of_measure ('unit','set','metre'), is_stocked BOOL, is_published BOOL, current_price NUMERIC(12,2), tax_rate NUMERIC(5,2), hsn_code NULL, warranty_months INT, warranty_terms TEXT, maintenance_interval_months INT NULL, archived_at, version`.
- `UNIQUE (organization_id, sku)`, `UNIQUE (organization_id, slug)`.
- `CHECK (current_price >= 0)`, `CHECK (tax_rate BETWEEN 0 AND 100)`.
- Indexes: `(organization_id, category_id, is_published)`, GIN on `specifications` (jsonb_path_ops), GIN on `to_tsvector('english', name || ' ' || brand || ' ' || coalesce(description,''))` for search.

**product_prices** — price history: `product_id, price, tax_rate, effective_from, effective_to NULL, changed_by`. Written whenever price changes (audit + reporting). Index `(product_id, effective_from DESC)`.

**product_images** — `product_id CASCADE, storage_key, alt_text, sort_order, is_primary` · partial unique `(product_id) WHERE is_primary`.

**product_bundles** (phase 1.5, needed for solar kits) — `bundle_product_id, component_product_id, quantity` — lets a "3 kW on-grid kit" consist of panels + inverter + structure.

### 3.3 Inventory

**stock_locations** — `name, type ('warehouse','van')` · `UNIQUE (organization_id, name)`.

**stock_levels** — `product_id, location_id, on_hand INT, reserved INT` · `UNIQUE (product_id, location_id)` · `CHECK (on_hand >= 0 AND reserved >= 0 AND reserved <= on_hand)` — `available = on_hand - reserved` computed. Updated **only** by the inventory service, under `SELECT … FOR UPDATE`, in the same transaction as the movement row.

**stock_movements** — immutable ledger: `product_id, location_id, movement_type CHECK IN ('receipt','adjustment','reservation','release','issue','return','transfer_in','transfer_out'), quantity INT (signed for on_hand effect), reference_type ('order','ticket','manual'), reference_id UUID NULL, reason TEXT, unit_cost NUMERIC(12,2) NULL, created_by`. Index `(organization_id, product_id, created_at DESC)`, `(reference_type, reference_id)`.
- No updates/deletes (enforced by service + DB trigger raising on UPDATE/DELETE).
- Nightly reconciliation job: `SUM(movements) == stock_levels.on_hand`.

**stock_reservations** — `order_item_id, product_id, location_id, quantity, status ('active','released','issued')`.

### 3.4 CRM

**customers** — `user_id NULL UNIQUE → users` (portal account), `type ('individual','business'), full_name, company_name NULL, email CITEXT NULL, phone TEXT NULL (E.164), alternate_phone, gstin NULL, source, marketing_consent BOOL, marketing_consent_at, notes, anonymized_at NULL`.
- Partial uniques: `(organization_id, phone) WHERE phone IS NOT NULL AND anonymized_at IS NULL`; same for email.
- `CHECK (phone IS NOT NULL OR email IS NOT NULL)`.
- Trigram index on `full_name` for fuzzy search (pg_trgm).

**customer_addresses** — `customer_id CASCADE, label, line1, line2, city, district, state, pincode CHAR(6), latitude NULL, longitude NULL, is_default`.

**leads** — `customer_id → customers, category_id NULL, source CHECK IN ('website','recommendation','phone','walk_in','referral','other'), status CHECK IN ('new','contacted','qualified','site_survey','quoted','won','lost'), lost_reason NULL, assigned_to NULL → users SET NULL, score INT, score_breakdown JSONB, score_computed_at, estimated_value NUMERIC(12,2) NULL, next_follow_up_at timestamptz NULL, last_activity_at, recommendation_run_id NULL, requirements JSONB, closed_at, version`.
- `CHECK (status <> 'lost' OR lost_reason IS NOT NULL)`.
- `CHECK (status IN ('won','lost') OR next_follow_up_at IS NOT NULL)` — enforces G1.
- Indexes: `(organization_id, assigned_to, status)`, `(organization_id, next_follow_up_at) WHERE status NOT IN ('won','lost')`, `(organization_id, score DESC)`.

**lead_activities** — `lead_id CASCADE, type CHECK IN ('call','visit','whatsapp','email','note','status_change','assignment'), summary, outcome NULL, occurred_at, created_by, metadata JSONB`. Index `(lead_id, occurred_at DESC)`.

### 3.5 Recommendations

**recommendation_runs** — `customer_id NULL, lead_id NULL, category_id, inputs JSONB (validated questionnaire), derived JSONB (e.g. required_kw, camera_count), engine_version TEXT, ruleset_version TEXT, created_by NULL, session_id NULL (anonymous visitor)`.

**recommendation_items** — `run_id CASCADE, product_id (or bundle), rank INT, total_score NUMERIC(6,3), score_breakdown JSONB [{factor, weight, raw, normalised, contribution, explanation}], is_excluded BOOL, exclusion_reasons TEXT[], price_at_run NUMERIC(12,2)` · `UNIQUE (run_id, product_id)`.

Storing engine/ruleset version + inputs makes every recommendation **reproducible and auditable**.

### 3.6 Sales

**document_sequences** — `organization_id, doc_type ('quotation','order','ticket','payment'), year INT, next_value INT` · PK `(organization_id, doc_type, year)`; locked with `FOR UPDATE` when issuing a number.

**quotations** — `quotation_number, revision INT DEFAULT 1, parent_quotation_id NULL → quotations (previous revision), customer_id, lead_id NULL, recommendation_run_id NULL, status CHECK IN ('draft','pending_approval','approved','sent','accepted','rejected','expired','superseded','converted'), valid_until DATE, currency, subtotal, discount_total, tax_total, grand_total NUMERIC(12,2), discount_requires_approval BOOL, approved_by NULL, approved_at NULL, sent_at, accepted_at, rejected_reason, terms TEXT, notes, pdf_storage_key NULL, version`.
- `UNIQUE (organization_id, quotation_number, revision)`.
- `CHECK (grand_total = subtotal - discount_total + tax_total)`.
- Index `(organization_id, customer_id)`, `(organization_id, status, created_at DESC)`.
- Immutability: once `sent`, a trigger blocks updates to monetary columns and items.

**quotation_items** — `quotation_id CASCADE, product_id RESTRICT, line_no, description_snapshot, sku_snapshot, quantity NUMERIC(12,3), unit_price NUMERIC(12,2) (snapshot), discount_percent NUMERIC(5,2), discount_amount, tax_rate (snapshot), tax_amount, line_total` · `UNIQUE (quotation_id, line_no)` · `CHECK (quantity > 0)`.

**orders** — `order_number UNIQUE per org, quotation_id UNIQUE NULL (one order per quotation), customer_id, installation_address_id, status CHECK IN ('confirmed','awaiting_stock','scheduled','installing','installed','closed','cancelled'), cancel_reason, totals (same 4 columns), amount_paid NUMERIC(12,2), balance_due (generated: grand_total - amount_paid), currency, version`.
- `CHECK (amount_paid >= 0 AND amount_paid <= grand_total)` (overpayment → refund record, out of MVP).

**order_items** — mirror of quotation_items + `quotation_item_id NULL`.

**payments** — `payment_number, order_id RESTRICT, amount NUMERIC(12,2) CHECK (> 0), method CHECK IN ('cash','upi','bank_transfer','cheque','card','other'), reference TEXT, received_at, recorded_by, status ('recorded','voided'), void_reason, idempotency_key UNIQUE NULL`. `orders.amount_paid` updated in the same transaction (with order row lock). Voids create no deletion.

### 3.7 Field service

**appointments** — `type CHECK IN ('site_survey','installation','maintenance','service'), order_id NULL, ticket_id NULL, maintenance_schedule_id NULL, customer_id, address_id, scheduled_window TSTZRANGE, status CHECK IN ('scheduled','en_route','in_progress','completed','needs_revisit','cancelled'), checklist JSONB, completion_notes, completed_at`.
- `CHECK (num_nonnulls(order_id, ticket_id, maintenance_schedule_id) >= 1 OR type = 'site_survey')`.

**appointment_technicians** — `appointment_id, technician_id → users, scheduled_window TSTZRANGE (denormalised copy), status` with
`EXCLUDE USING gist (technician_id WITH =, scheduled_window WITH &&) WHERE (status <> 'cancelled')` → **DB-guaranteed no double booking** (requires `btree_gist`).

**installed_assets** — `customer_id, order_item_id NULL, product_id, serial_number NULL, installed_at, address_id, status ('active','replaced','removed')` · `UNIQUE (organization_id, product_id, serial_number) WHERE serial_number IS NOT NULL`.

**warranties** — `asset_id, type ('manufacturer','installer','amc'), starts_on DATE, ends_on DATE, terms, provider` · `CHECK (ends_on >= starts_on)` · index `(asset_id, ends_on)`.

**maintenance_schedules** — `asset_id, task ('filter_replacement','panel_cleaning','inspection'), due_on DATE, status ('upcoming','scheduled','done','skipped'), appointment_id NULL, reminder_sent_at`. Index `(organization_id, status, due_on)`.

### 3.8 Support

**service_tickets** — `ticket_number, customer_id, asset_id NULL, order_id NULL, channel ('portal','phone','staff','email'), subject, description, category (AI or human), urgency ('low','medium','high','critical'), priority ('p1'..'p4'), status CHECK IN ('open','assigned','in_progress','on_hold','resolved','closed','reopened'), assigned_to NULL, warranty_status ('in_warranty','out_of_warranty','amc','unknown'), is_chargeable, charge_amount NUMERIC(12,2) NULL, sla_due_at, first_response_at, resolved_at, closed_at, ai_summary, ai_category, ai_confidence NUMERIC(4,3), ai_suggested_kb_ids UUID[], classification_source ('ai','human','ai_overridden'), resolution_notes, version`.
- Indexes: `(organization_id, status, priority)`, `(organization_id, assigned_to, status)`, `(organization_id, sla_due_at) WHERE status NOT IN ('resolved','closed')`.

**ticket_events** — append-only timeline: `ticket_id, event_type ('created','status_change','assignment','comment','internal_note','ai_triage','part_used'), from_value, to_value, body, is_internal BOOL, actor_id`.

**ticket_parts** — `ticket_id, product_id, quantity, stock_movement_id, chargeable BOOL, unit_price NUMERIC(12,2)`.

**kb_articles** — approved troubleshooting: `category_id, complaint_category, title, symptoms TEXT[], steps JSONB (ordered, each flagged customer_safe BOOL), safety_notes, status ('draft','approved','retired'), approved_by, approved_at, version`. Only `approved` articles can be suggested.

### 3.9 Engagement

**notifications** — `user_id, type, title, body, link, read_at NULL`. Index `(user_id, read_at, created_at DESC)`.

**outbox_messages** — `channel ('email'), recipient, template, payload JSONB, status ('pending','sent','failed'), attempts, next_attempt_at, last_error, dedupe_key UNIQUE NULL`.

**feedback** — `customer_id, subject_type ('installation','ticket'), subject_id, rating SMALLINT CHECK 1..5, comment, follow_up_required BOOL` · `UNIQUE (subject_type, subject_id)` (one feedback per job).

### 3.10 AI & audit

**ai_interactions** — `feature ('assistant','triage','recommendation_explain'), user_id NULL, session_id, provider, model, prompt_version, input_tokens, output_tokens, latency_ms, cost_estimate NUMERIC(10,6), status ('ok','error','blocked','fallback'), request_redacted JSONB, response JSONB, grounding_check JSONB`. Retention 90 days (job purges).

**assistant_conversations / assistant_messages** — `conversation_id, role, content, tool_calls JSONB, cited_product_ids UUID[]`.

**audit_logs** — `actor_id NULL, actor_type ('user','system','customer'), action ('quotation.approve','product.price_change','user.role_change','payment.void', …), entity_type, entity_id, before JSONB, after JSONB, ip, user_agent, request_id`. Append-only (trigger blocks UPDATE/DELETE). Index `(organization_id, entity_type, entity_id)`, `(organization_id, created_at DESC)`.

## 4. Transactional requirements

| Use case | Must happen atomically |
|---|---|
| Issue document number | lock `document_sequences` row → increment → insert document |
| Send quotation | compute totals → validate approval → set `sent` → store PDF key → outbox email → audit |
| Accept quotation → create order | check `valid_until`, status=`sent`; insert order + items; reserve stock (lock levels in **product_id order** to avoid deadlocks); quotation → `converted`; lead → `won`; audit |
| Record payment | lock order → insert payment → update `amount_paid` (check constraint guards) → audit |
| Complete installation | appointment → completed; reservations → issued + movements; create assets, warranties, maintenance schedules; order → `installed` if all items installed |
| Use part on ticket | lock stock level → movement `issue` → ticket_parts row |
| Cancel order | release active reservations → order `cancelled` → audit |

Isolation level: READ COMMITTED + explicit row locks (sufficient and cheaper than SERIALIZABLE for these patterns).

## 5. Data retention & privacy

- Customer erasure → `anonymized_at` set, PII columns replaced, addresses removed; orders/payments retained for accounting (legal retention).
- `ai_interactions` 90 days; `audit_logs` ≥ 3 years; `refresh_tokens` purged after expiry + 30 days.

## 6. Seed data

Deterministic seed script (Faker with fixed seed, `en_IN` locale): 1 org, ~25 products across 3 categories with realistic specs, 4 users per role, 300 customers, 800 leads with activities spanning 18 months, quotations/orders/payments/tickets consistent with each other. Seed is used by E2E tests and the demo deployment.
