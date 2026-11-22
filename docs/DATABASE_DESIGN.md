# Database Design

**Engine:** PostgreSQL 16+ (managed) · **ORM:** SQLAlchemy 2.x · **Migrations:** Alembic

## 0. Implementation status (Phase 1)

Migration `20261014_0002_core_schema` creates **26 tables**: organizations, document_sequences, users, permissions, roles, role_permissions, user_roles, user_sessions, password_reset_tokens, audit_logs, outbox_messages, categories, products, product_prices, stock_locations, stock_levels, stock_movements, customers, leads, lead_activities, quotations, quotation_items, orders, order_items, stock_reservations, payments. Field service, support, recommendations and AI tables (§3.5, 3.7–3.10) come in later phases.

Enforced **by the database** (not just the API), each covered by `tests/sql/constraints_check.sql` and/or `tests/integration/test_db_constraints.py`:

| Rule | Mechanism |
|---|---|
| Stock never negative; reserved ≤ on hand | `ck_stock_levels_on_hand_non_negative`, `ck_stock_levels_reserved_within_on_hand` |
| One order per quotation | `uq_orders_quotation_id` |
| Paid amount within 0…grand total; balance always consistent | `ck_orders_amount_paid_range`; `balance_due` is a **generated** column |
| Quotation totals add up | `ck_quotations_totals_consistent` |
| Sent quotations frozen (header money fields, lines) and not deletable | triggers `protect_quotation_pricing`, `protect_quotation_items`, `protect_quotation_delete` |
| Ledgers are append-only (`audit_logs`, `stock_movements`, `product_prices`) | trigger `forbid_mutation` on UPDATE/DELETE |
| No duplicate payments on retry | unique `(organization_id, idempotency_key)` |
| Case-insensitive unique emails | `citext` + unique per organisation |
| No duplicate customers by phone/email | partial unique indexes (ignoring NULLs/anonymised rows) |
| One role per user (MVP) | `uq_user_roles_user_id` |
| Phone format | E.164 CHECK |

Historical prices: `quotation_items` and `order_items` copy `unit_price`, `tax_rate`, `sku_snapshot`, `description_snapshot`; `product_prices` keeps every price change. Changing a product price never alters an existing quotation or order (tested).

Migration `20261015_0003_catalogue_inventory` adds: `categories.description` and `categories.spec_schema` (JSON array of attribute definitions, CHECK it is an array); on `products`: `installation_required`, `installation_notes`, `installation_charge ≥ 0`, `low_stock_threshold ≥ 0`, CHECK `specifications` is a JSON object, trigram indexes on name/SKU and a `jsonb_path_ops` index on specifications; table `product_images` (https-only URL CHECK, alt text required, cascade-deleted with the product's image list); table `notifications` (per user, relative links only — CHECK `link ~ '^/[^/]'` blocks open redirects). Specification **values** are validated against the category schema by the API, not the database.

Migration `20261015_0004_crm_leads` adds to `leads`: `lead_number` (unique per org, `LD-YYYY-NNNNN` from `document_sequences`), `city`, `notes`, `requirements_complete`, `last_activity_at`, `last_contact_at`, `converted_order_id` (FK orders, unique). New CHECKs: **a lead can be `won` only with a `converted_order_id`**; `closed_at` is set exactly when the status is won/lost; length limits. `lead_activities` gains types `quotation` and `conversion` and becomes append-only for updates (trigger). Notifications gain kind `lead_assigned`.

Migration `20261021_0005_quotation_workflow` adds to `quotations`: CHECK revision 1 ⇔ no parent; statuses carry their evidence (`sent…` ⇒ `sent_at`, `approved` ⇒ `approved_at`, `rejected` ⇒ `rejected_reason`, decided ⇒ `decided_at`); length limits on notes and reasons; partial unique indexes **one revision in preparation** (`draft/pending_approval/approved`) and **one revision in front of the customer** (`sent/accepted/converted`) per quotation number; index on `lead_id`. The freeze trigger now also protects `valid_until`, number, revision, parent and lead once a quotation leaves draft. Notifications gain kinds `quotation_approval`, `quotation_approved`, `quotation_sent`, `quotation_decided`. Expiry is computed on read (`sent` and `valid_until` < today in IST); no job rewrites statuses.

Migration `20261022_0006_orders_payments`: payments gain `voided_at`, `voided_by`; CHECK voided ⇔ reason ⇔ voided_at; a trigger forbids deleting payments and changing anything about a recorded payment except moving it to `voided` (and a voided payment cannot be restored). A **deferred constraint trigger** checks at commit that every order's `amount_paid` equals the sum of its recorded payments, so the paid amount can never drift from the payment records. Orders gain `cancelled_at`, `cancelled_by`; CHECKs: cancelled ⇔ `cancelled_at`, cancelled orders have nothing paid, reason length. Payment status (unpaid / part paid / paid) is derived from `amount_paid`, never stored. Notifications gain `payment_recorded`, `order_cancelled`, `order_stock_reserved`.

Migration `20261023_0007_installation`: `appointments` (number `JB-YYYY-NNNNN`, type, order, customer, status, window, site address, checklist, completion/revisit/cancel evidence) with CHECKs: an installation has an order; the window ends after it starts and lasts at most 12 hours; `started_at` ⇔ started statuses, `completed_at` ⇔ completed, revisit ⇔ reason, cancelled ⇔ `cancelled_at` and reason; partial unique index **one open installation visit per order**; a trigger keeps finished visits (completed, needs revisit, cancelled) fixed and forbids deleting visits or changing their number, type, order or customer. `appointment_technicians` (crew) carries a copy of the visit window and an `is_active` flag, both **set by triggers from the visit** (whatever a client writes is ignored), and `EXCLUDE USING gist (technician_id WITH =, scheduled_window WITH &&) WHERE (is_active)` makes double booking impossible even for simultaneous requests (half-open ranges, so back-to-back visits are fine). `installed_assets` (one per physical order line, unique `order_item_id`), `asset_serials` (unique per product and organisation, normalised format CHECK, a trigger allows no more serials than units), `warranties` (append-only, one manufacturer warranty per asset, `ends_on ≥ starts_on`), `maintenance_schedules` (one open task per asset; `scheduled` needs a visit). Products gain `maintenance_interval_months` (1–120) and `maintenance_task`, both or neither. New permissions `appointment:read/write/work` and `asset:read`, granted to the system roles of existing organisations by the migration. Notification kinds: `visit_scheduled`, `visit_changed`, `visit_cancelled`, `job_assigned`, `installation_completed`, `installation_revisit`. The ORM models now declare every index the migrations create (quotation partial indexes, payments date index) so `alembic check` stays clean.

Migration `20261024_0008_service_tickets`: `service_tickets` (number, customer, optional installed product, channel, category, subject/description, priority p1–p4, status, assignee, warranty status at creation, chargeable flag and charge, SLA deadline, first response / resolved / closed times, resolution notes) with CHECKs: someone is assigned whenever the ticket is assigned, in progress, on hold or resolved; resolved ⇒ resolved time and notes; closed ⇔ closed time, with notes; a charge only on chargeable tickets and never negative; the deadline is after creation; text lengths. A trigger forbids deleting tickets, changing a closed ticket, and changing the number, customer, product, channel, description, warranty check or creator. `ticket_events` is the append-only timeline (trigger; internal notes are always `is_internal`; comments need text). `ticket_parts` is append-only and each row points at exactly one `stock_movements` row (unique). `appointments` gain `ticket_id` and `maintenance_schedule_id`; CHECK `ck_appointments_target` makes each kind of visit point at exactly its record (installation → order, service → ticket, maintenance → maintenance task); one open service visit per ticket and one open maintenance visit per task (partial unique indexes); the protect trigger also keeps these targets fixed. `maintenance_schedules` gain `closed_on` (⇔ done or skipped) and `skip_reason` (⇔ skipped). Permissions `ticket:read/create/assign/work` granted to the system roles; notification kinds `ticket_created`, `ticket_assigned`, `ticket_updated`, `ticket_comment`, `ticket_resolved`.

Migration `20261031_0009_recommendations`: `recommendation_runs` (category and its slug, optional customer and lead, the validated answers as a JSON object, derived needs and assumptions as JSON arrays, engine and ruleset versions, how many products were eligible, first choice, when a quote was requested, who ran it) with CHECKs: only `solar`/`cctv`/`purifier`; a run on a lead has a customer; a quote request has a lead. A trigger forbids deleting runs and changing anything except setting the lead once and the quote-request time once. `recommendation_items` (append-only): one row per product in a run with SKU, name and price at the time, either ranked (rank ≥ 1 unique per run, score 0-1, headline, non-empty score breakdown) or excluded (non-empty reasons), enforced by a CHECK. Permission `recommendation:run` granted to admin, sales executive and customer; notification kind `quote_requested`.

Migration `20261101_0010_ticket_triage`: `ai_interactions` (append-only log of AI provider calls: feature, provider, model, prompt version, status `ok`/`error`/`invalid`, tokens, latency, the **redacted** request, the response or the error; CHECKs that a successful call has a response and a failed one an error). `ticket_triages` (append-only; the newest row per ticket is current): source `rules`/`llm`, category (ticket categories), urgency with the matching suggested priority (CHECK pairs critical↔p1 … low↔p4), summary, confidence 0-1, symptoms and safety terms (JSON arrays), needs-review flag, model, prompt/rules version, fallback reason, link to the logged call; CHECKs that safety terms imply a critical safety suggestion and that an AI suggestion names its model and logged call. `ticket_events` gain `category_change` and `triage_applied`.

Migration `20261102_0011_reports`: permission `report:read` (granted to admin) and indexes `(organization_id, created_at)` on `orders`, `leads` and `service_tickets` for the period queries of the reports. No new tables: reports are read-only aggregate queries (`app/reporting`), grouped by IST calendar month in SQL; materialised views can come later if the data grows.

Step 6d (no migration): record times (`created_at`, `updated_at`, `ticket_events.created_at`, `lead_activities.occurred_at`, `leads.last_activity_at`, `notifications.created_at`, `stock_levels.updated_at`) get their value from the application clock as an ORM default; the `DEFAULT now()` in the schema remains for raw SQL (ADR-035).

Migration `20261103_0012_recommender_v2` (Prompt 6): `recommendation_runs` gains `scoring_weights` (JSON object of the weights used) and `config_source` (`default`/`organisation`), both covered by the run's protect trigger; `recommendation_items` gains `installation_charge` (≥ 0), `availability` (`in_stock`/`made_to_order`/`out_of_stock`, null for older runs), `available_units` (≥ 0) and `attributes` (JSON array of the compared product attributes). CHECKs for each; hostile-data checks added.

Migration `20261104_0013_quotation_recommendation` (Prompt 6.2): `quotations.recommendation_run_id` (nullable FK to `recommendation_runs`, partial index), set at creation and copied to revisions; a trigger forbids changing it. Hostile-data checks added.

Sessions replace the planned `refresh_tokens` table (ADR-020): `user_sessions` stores only `token_hash` (SHA-256), with `expires_at`, `last_seen_at`, `revoked_at`.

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

**feedback** (built in migration 0015) — `customer_id, submitted_by, subject_type ('installation','ticket'), subject_id, reference, technician_id, rating SMALLINT CHECK 1..5, comment (1–1000 chars or NULL), follow_up_required BOOL CHECK = (rating <= 2)` · `UNIQUE (subject_type, subject_id)` (one feedback per job) · rows cannot be edited (trigger); index `(organization_id, created_at)`.

### 3.10 AI & audit

**ai_interactions** — `feature ('assistant','triage','recommendation_explain'), user_id NULL, session_id, provider, model, prompt_version, input_tokens, output_tokens, latency_ms, cost_estimate NUMERIC(10,6), status ('ok','error','blocked','fallback'), request_redacted JSONB, response JSONB, grounding_check JSONB`. Retention 90 days (job purges).

**assistant_conversations / assistant_messages / assistant_actions** (built in migration 0014) — conversations belong to one user (`user_id`, `title`, `message_count`); messages: `role ('user','assistant')`, `content` (1–4000 chars), `mode ('ai','search','safety','fallback','blocked')` set exactly for assistant messages, `notice`, snapshots `products`, `sources`, `follow_ups`, `links`, `tools` (names and ok flags only), `action_id`, `interaction_id → ai_interactions`; a trigger forbids editing messages (only `action_id` may be nulled when an action is deleted). Actions: `kind ('quote_request')`, `payload`, `summary`, `status ('pending','confirmed','cancelled')` with `decided_at` set exactly when decided, `result` required when confirmed, `expires_at` (expiry computed on read). Deleting a conversation cascades to its messages and actions; a lead created by a confirmed action stays.

**knowledge_documents / knowledge_chunks** (migration 0014) — documents: `slug` (unique per organisation, lowercase words), `title`, `doc_type`, `category ('general','solar','cctv','purifier')`, `audience ('customer','staff','technician')`, `version`, `status ('approved','draft','withdrawn')` with approver and date required when approved, `content_hash`, `chunk_count`. Chunks: `position` (unique per document), `heading`, `audience`, `content`, `word_count`, generated `search tsvector` (heading weight A, body B) with a GIN index. `ai_interactions` also accepts feature `assistant` and statuses `blocked`, `unsafe`, `no_answer`, `timeout`; `leads.source` accepts `assistant`.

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
- `ai_interactions` 90 days; `audit_logs` ≥ 3 years; `user_sessions` and `password_reset_tokens` purged after expiry + 30 days (job pending).

## 6. Seed data

*Implemented now:* `uv run python -m app.scripts.seed` (needs `SEED_DEMO_PASSWORD`; refuses to run in production; idempotent) creates the organisation, roles, one demo user per role (`admin@`, `sales@`, `tech@`, `customer@voltline.test`) and a few products with stock. *Planned:* a deterministic seed script (Faker with fixed seed, `en_IN` locale): 1 org, ~25 products across 3 categories with realistic specs, 4 users per role, 300 customers, 800 leads with activities spanning 18 months, quotations/orders/payments/tickets consistent with each other. Seed is used by E2E tests and the demo deployment.
