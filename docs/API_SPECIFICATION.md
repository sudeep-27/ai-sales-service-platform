# API Specification (outline)

Base URL: `/api/v1` · JSON · `snake_case` · money as strings · auth via httpOnly cookies.
The **generated OpenAPI document** (`/api/v1/openapi.json`) is the source of truth once code exists; this file defines conventions and the endpoint map so frontend and backend can be built against the same plan.

## 0. Implemented so far (Phase 1) — authoritative summary

Everything below this section is the **target** map. These endpoints exist today (OpenAPI at `/api/v1/docs` is the exact contract):

**Every state-changing request** (POST/PUT/PATCH/DELETE) must send `X-Requested-With: fetch` (any value) and, if the browser sends `Origin`, it must be an allowed frontend origin — otherwise `403 CSRF_FAILED`. Authentication is the `vl_session` httpOnly cookie set by login (ADR-020); there is no refresh endpoint.

| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/auth/register` | public, rate-limited | creates a **customer** account; extra fields (e.g. `role`) → 422; `EMAIL_TAKEN`, `ACCOUNT_LINK_REQUIRED`, `WEAK_PASSWORD` |
| POST | `/auth/login` | public, rate-limited | sets cookie; `INVALID_CREDENTIALS` for every failure; 429 + `Retry-After` |
| POST | `/auth/logout` | signed in | revokes the session server-side, clears cookie (204) |
| GET | `/auth/me` | signed in | user, role, permissions |
| POST | `/auth/password/forgot` | public, rate-limited | always 202 |
| POST | `/auth/password/reset` | public | single-use token; revokes all sessions (204); `INVALID_RESET_TOKEN` |
| GET/POST | `/users` | `user:manage` | create staff users only |
| PATCH | `/users/{id}/role` | `user:manage` | revokes that user's sessions; `LAST_ADMIN`, `ROLE_NOT_ALLOWED` |
| POST | `/users/{id}/deactivate` | `user:manage` | revokes sessions; `SELF_DEACTIVATION` |
| GET | `/catalog/categories` | public (`?include_inactive=true` for `catalog:manage`) | each category carries its `spec_schema` and active product count |
| POST / PATCH | `/catalog/categories`, `/catalog/categories/{id}` | `catalog:manage` | `spec_schema` = attribute definitions; a change that existing products would no longer satisfy → `409 SCHEMA_IN_USE` |
| GET | `/catalog/products` | public (published) / `catalog:manage` (`status=draft\|archived\|active\|all`) | `q`, `category_id`, `min_price`, `max_price`, `in_stock`, `installation_required`, `sort=name\|-name\|price\|-price\|newest\|oldest`, `page`, `page_size≤100`; `spec.<key>=value` and `spec.<key>.min/.max` for filterable attributes once a category is chosen. Returns `{items,total,page,page_size}`. Stock numbers only for `inventory:read` |
| GET | `/catalog/products/{id or slug}` | public (published) / `catalog:manage` (all) | images, category schema, `in_stock`; `stock` figures only for `inventory:read` |
| POST | `/catalog/products` | `catalog:manage` | specifications validated against the category (`INVALID_SPECIFICATIONS` with `specifications.<key>` field errors); images must be `https://` with alt text (max 8); `SKU_TAKEN`, `SLUG_TAKEN` |
| PATCH | `/catalog/products/{id}` `{version, …}` | `catalog:manage` | partial update; `VERSION_CONFLICT`; price is **not** editable here |
| PATCH | `/catalog/products/{id}/price` `{current_price, tax_rate, version}` | `catalog:manage` | appends to price history; audited |
| POST | `/catalog/products/{id}/archive` · `/restore` | `catalog:manage` | archive unpublishes; `INVALID_STATE` if already in that state |
| GET | `/catalog/products/{id}/price-history` | `catalog:manage` | newest first, with who changed it |
| GET | `/inventory/stock` | `inventory:read` | per product summed over locations + per-location split; `status=all\|low\|out`, `q`, `sort`, paging. No prices |
| GET | `/inventory/movements` | `inventory:read` | ledger, newest first; `product_id`, `movement_type`, paging; includes who made each change |
| GET | `/inventory/locations` | `inventory:read` | |
| POST | `/inventory/locations`, `/inventory/receipts` | `inventory:manage` | |
| POST | `/inventory/adjustments` `{quantity (signed), reason}` | `inventory:manage` | `INSUFFICIENT_STOCK` if it would cut into reserved units |
| GET | `/notifications?unread_only=&limit=&offset=` | signed in (own only) | `{items, unread_count, total}` newest first; `limit` 1–100 (default 30), `total` counts the filtered list for paging; low-stock alerts go to admins when availability crosses a product's alert level |
| POST | `/notifications/{id}/read`, `/notifications/read-all` | signed in (own only) | someone else's id → 404 |
| GET | `/leads` | `lead:read` + record-level | admins: all; sales: own + unassigned. `status=open\|all\|<status>`, `category=<slug>`, `owner=all\|me\|unassigned\|<user id>`, `overdue`, `q` (name, lead no., city, email, phone digits), `sort=score\|customer_name\|status\|estimated_value\|next_follow_up_at\|created_at`, `dir`, paging. Each item has the server-computed rule-based `score`/`band` |
| GET | `/leads/summary` | `lead:read` | dashboard figures; sales = own leads, admins = team (incl. per-person won **order** value) |
| GET | `/leads/assignees` | `lead:read` | active admins and sales executives |
| POST | `/leads` | `lead:write` | creates or reuses the customer by phone/email; `assigned_to` other than yourself needs `lead:assign` (`ASSIGNMENT_NOT_ALLOWED`); `FOLLOW_UP_IN_PAST`, `CATEGORY_NOT_FOUND`, `INVALID_ASSIGNEE` |
| GET | `/leads/{id}` | `lead:read` + record-level | includes score reasons, activity history (newest first, with who), linked quotations, converted order |
| PATCH | `/leads/{id}` `{version, …}` | `lead:write` + owner | `VERSION_CONFLICT`, `LEAD_CLOSED` |
| POST | `/leads/{id}/status` `{status, lost_reason, next_follow_up_at, note}` | `lead:write` + owner | allowed moves in `app/crm/lead_states.py`; `won` → `WON_REQUIRES_ORDER` (only an accepted quotation wins a lead); `INVALID_STATE` |
| POST | `/leads/{id}/assign` `{user_id \| null}` | `lead:write`; reassigning needs `lead:assign` | a salesperson may only claim an unassigned lead; assignee gets a notification |
| POST | `/leads/{id}/activities` `{type, summary, outcome, next_follow_up_at}` | `lead:write` + owner | call/visit/WhatsApp/email/note; contact types update `last_contact_at`; `LEAD_CLOSED` on closed leads |
| GET/POST | `/customers` | `customer:read` / `customer:write` | duplicate phone/email → `DUPLICATE_CUSTOMER` |
| GET | `/customers/{id}` | staff with `customer:read`, or the customer themself | otherwise 404 |
| GET | `/quotations?q&status&customer_id&lead_id&sort&dir&page&page_size` | `quotation:read` + record-level | paginated `{items,total,page,page_size}`; `status`: `active` (default, hides superseded), `all`, `open`, `draft`, `pending_approval`, `approved`, `sent` (not expired), `expired`, `rejected`, `converted`, `superseded`; `q` matches number, customer name or phone digits; each item has `is_expired` |
| POST | `/quotations/preview` `{items:[{product_id, quantity, discount_percent}]}` | `quotation:write` | server-calculated lines and totals for unsaved lines; writes nothing; `PRODUCT_UNAVAILABLE` |
| POST | `/quotations` `{customer_id, lead_id?, valid_until?, notes?, items}` | `quotation:write` | server computes all totals; price/tax/SKU snapshotted; any price/total field in the body → 422 |
| GET | `/quotations/{id}` | record-level | sales: own; customer: own and not draft. Includes `customer`, `lead_number`, `created_by_name`, `approved_by_name`, `order_id/number`, `revisions` (visible to the caller), `is_expired`, `discount_limit_percent` and `actions` (what the caller may do now; the server re-checks every action) |
| PATCH | `/quotations/{id}` `{version, valid_until?, notes?, items}` | `quotation:write` + owner | drafts only (`QUOTE_NOT_DRAFT`); replaces all lines and re-prices them; `VERSION_CONFLICT` |
| POST | `/quotations/{id}/submit-approval` · `/send` | `quotation:write` + own | sending notifies the customer and queues an email; sending a revision supersedes the previous sent revision; sending a quotation linked to a lead moves the lead to **Quoted** · `APPROVAL_REQUIRED`, `APPROVAL_NOT_REQUIRED`, `INVALID_STATE`, `QUOTE_EXPIRED`, `QUOTE_ALREADY_CONVERTED` |
| POST | `/quotations/{id}/return-to-draft` | `quotation:write` + own | from pending approval or approved; drops the approval |
| POST | `/quotations/{id}/revise` | `quotation:write` + own | **201** new draft revision (same number, re-priced today) of a sent/expired/rejected quotation · `REVISION_IN_PROGRESS`, `NOT_LATEST_REVISION`, `QUOTE_ALREADY_CONVERTED`, `INVALID_STATE` |
| POST | `/quotations/{id}/approve` | `quotation:approve` (admin) | notifies the owner |
| POST | `/quotations/{id}/reject` `{reason}` | `quotation:decide` + record-level | notifies the owner (unless they recorded it) |
| POST | `/quotations/{id}/accept` | `quotation:decide` + record-level | **201** new order, **200** replay returning the same order; reserves stock all-or-nothing or creates `awaiting_stock` |
| GET | `/orders?q&status&payment&customer_id&sort&dir&page&page_size` | `order:read` + record-level | paginated; `status`: `open` (default: not closed or cancelled), `all` or one status; `payment`: `any`, `outstanding`, `unpaid`, `partially_paid`, `paid` (derived from recorded payments; cancelled orders excluded); `q` matches order/quotation number, customer name or phone digits |
| GET | `/orders/{id}` | `order:read` + record-level | includes `payment_status`, customer, quotation number/revision, lead, items with `stocked` / `reserved_units`, all payments (recorded and voided, with who), `actions` for the caller |
| POST | `/orders/{id}/cancel` `{reason}` | `order:cancel` (admin) | releases reservations, notifies customer and owner, queues an email · `ORDER_HAS_PAYMENTS` (void them first), `INVALID_STATE` |
| POST | `/orders/{id}/reserve-stock` | `order:write` + record-level | retries the all-or-nothing reservation for an `awaiting_stock` order → `confirmed` · `STOCK_UNAVAILABLE`, `INVALID_STATE` |
| POST | `/orders/{id}/payments` `{amount, method, reference?, received_at?}` | `payment:write` + record-level | staff record money already received; no card data accepted; `received_at` must include a time zone and not be in the future (`PAYMENT_DATE_IN_FUTURE`). Optional `Idempotency-Key` header: replay → 200 same payment, different body → `IDEMPOTENCY_KEY_REUSED`; `OVERPAYMENT`, `ORDER_CANCELLED`. Notifies the customer and queues a receipt email |
| POST | `/payments/{id}/void` `{reason}` | `payment:void` (admin) | keeps the payment as `voided` (who, when, why) and lowers the order's paid amount · `PAYMENT_ALREADY_VOIDED`, `ORDER_CANCELLED` |
| POST | `/orders/{id}/close` | `order:write` + record-level | `installed` → `closed`, only when fully paid · `ORDER_NOT_PAID`, `INVALID_STATE`. A `scheduled` order cannot be cancelled until its visit is cancelled (`ORDER_HAS_VISIT`) |
| GET | `/technicians?start&end&exclude_visit` | `appointment:write` | active technicians; with a window each is `busy` if booked on an overlapping active visit |
| GET | `/appointments?q&status&from&to&technician_id&order_id&customer_id&sort&dir&page&page_size` | `appointment:read` + record-level | admin all; sales: visits of orders they can see; technician: visits they are on; customer: own. `status`: `open` (scheduled, on the way, in progress), `finished`, `all` or one status; `from`/`to` are IST days |
| POST | `/appointments` `{order_id, scheduled_start, scheduled_end, technician_ids[1–5], site_address, contact_phone?, instructions?}` | `appointment:write` + order visible | books the **installation** visit; times need a time zone, 30 min–12 h, in the future, ≤ 180 days ahead; order `confirmed` → `scheduled` (or stays `installing` for a revisit). Notifies customer (and queues an email) and crew · `TECHNICIAN_UNAVAILABLE` (also when a simultaneous booking wins), `INVALID_TECHNICIAN`, `ORDER_NOT_READY` (e.g. awaiting stock), `VISIT_ALREADY_BOOKED`, `VISIT_IN_PAST`, `VISIT_TOO_SHORT/LONG/FAR_AHEAD` |
| GET | `/appointments/{id}` | `appointment:read` + record-level | crew, items to install (no prices), checklist, registered products, `actions`; customers do not see crew phone numbers or internal instructions |
| POST | `/appointments/{id}/reschedule` `{version, scheduled_start, scheduled_end, technician_ids}` | `appointment:write` + record-level | only while `scheduled`; crew can change; added/removed technicians and the customer are notified · `VERSION_CONFLICT`, `TECHNICIAN_UNAVAILABLE` |
| POST | `/appointments/{id}/cancel` `{reason}` | `appointment:write` + record-level | from scheduled / on the way; frees the crew; order `scheduled` → `confirmed` |
| POST | `/appointments/{id}/en-route` · `/start` | `appointment:work` + on the crew (or admin) | on the way notifies the customer; start moves the order to `installing` · `NOT_ON_CREW`, `INVALID_STATE` |
| POST | `/appointments/{id}/complete` `{version, checklist[], notes?, serials[{line_no, serial_numbers[]}]}` | `appointment:work` + on the crew (or admin) | every standard checklist step done (`CHECKLIST_INCOMPLETE`); serials normalised and checked (`SERIALS_INVALID`, `SERIAL_ALREADY_REGISTERED`); **one transaction:** reserved stock issued, one installed product per physical order line with serials, manufacturer warranty from the product's months, first maintenance date, order → `installed`; customer, owner and admins notified · `STOCK_NOT_RESERVED`, `VERSION_CONFLICT` |
| POST | `/appointments/{id}/revisit` `{reason}` | `appointment:work` + on the crew (or admin) | in progress → needs another visit; order stays `installing` with stock reserved; owner and admins notified |
| GET | `/orders/{id}/installation` | `appointment:read` + order visible | the order's visits, `can_schedule`, `schedule_blocked_reason`, default address/phone for booking |
| GET | `/assets?q&warranty&customer_id&page&page_size` · `/assets/{id}` | `asset:read` + record-level | installed products (staff all, customer own) with warranty state (`active`/`expired`/`none`, last day included), next maintenance date; detail adds serial numbers, warranties, maintenance schedule, order and visit; `q` also matches serial numbers |
| GET | `/maintenance?status&within_days&q&page&page_size` | `appointment:write` | maintenance tasks with product, customer and booked visit; `status=due` (default: not booked, due within `within_days` (1–365, default 30), overdue included), `open`, `scheduled`, `done`, `skipped`, `all` |
| POST | `/maintenance/{id}/visits` `{scheduled_start, scheduled_end, technician_ids, site_address?, contact_phone?, instructions?}` | `appointment:write` | **201** maintenance visit at the product's site; task → `scheduled`. Completing the visit (maintenance checklist) marks the task `done` and plans the next one from the product's interval; cancelling or "needs another visit" hands the task back · `VISIT_ALREADY_BOOKED`, `MAINTENANCE_CLOSED`, plus the booking errors above |
| POST | `/maintenance/{id}/skip` `{reason}` | `appointment:write` | task → `skipped` (reason kept), next round planned · `VISIT_ALREADY_BOOKED` (cancel the visit first), `MAINTENANCE_CLOSED` |
| GET | `/tickets?q&status&priority&assigned_to_me&breaching&customer_id&asset_id&sort&dir&page&page_size` | `ticket:read` + record-level | admin and sales: all; technician: assigned to them or with a visit they are on; customer: own. `status`: `open` (default: open, assigned, in progress, on hold), `unassigned`, `all` or one status; `breaching=true`: open and past the SLA deadline; `sort`: `sla_due_at` (default), `created_at`, `priority`. Rows carry `sla_state` (`on_track`, `due_soon` (≤ 4 h), `breached`, `met`, `missed`) |
| POST | `/tickets` `{customer_id?, asset_id?, category, subject, description, priority?, channel?}` | `ticket:create` | customers raise their own (`channel=portal`; `priority`/`channel` → `FIELD_NOT_ALLOWED`); staff need `customer_id` (`CUSTOMER_REQUIRED`). Server sets: number `TK-YYYY-NNNNN`, warranty status from the product's warranties today (`in_warranty`, `amc`, `out_of_warranty`; `unknown` without a product), chargeable when out of warranty, priority from the category unless staff chose one, SLA deadline = raised + hours for the priority (P1 4 h, P2 24 h, P3 72 h, P4 7 days; organisation setting `sla_hours` overrides). Notifies admins (and the customer when staff raised it); email queued · `ASSET_NOT_FOUND` |
| GET | `/tickets/{id}` | `ticket:read` + record-level | customer, product (serials, warranty end, address), timeline, parts, visits, `actions`. Customers never see internal notes; technicians never see prices, charges or the customer's email |
| PATCH | `/tickets/{id}` `{version, priority?, is_chargeable?, charge_amount?}` | `ticket:assign` (admin) | priority change recalculates the deadline from when the ticket was raised; not chargeable ⇒ no charge (goodwill) · `VERSION_CONFLICT`, `TICKET_CLOSED`, `CHARGE_INVALID` |
| POST | `/tickets/{id}/assign` `{technician_id}` | `ticket:assign` (admin) | open → assigned (reassigning keeps the status); notifies the technician and the customer · `INVALID_TECHNICIAN` |
| POST | `/tickets/{id}/start` · `/hold {reason}` · `/resume` · `/resolve {notes}` | `ticket:work` + assigned (or admin) | assigned → in progress ⇄ on hold → resolved; the customer is told at each step and asked to confirm after resolution (email queued) · `NOT_ASSIGNEE`, `INVALID_STATE` |
| POST | `/tickets/{id}/close {notes?}` | `ticket:assign` (admin) | resolved → closed, or open/assigned → closed without a fix with a reason (`CLOSE_REASON_REQUIRED`) |
| POST | `/tickets/{id}/confirm` · `/reopen {reason}` | `ticket:read` + own (customer); reopen also admin | confirm closes a resolved ticket; reopen returns it to the technician (`assigned`), keeping the original deadline |
| POST | `/tickets/{id}/comments {body, internal}` | `ticket:read` + record-level | `internal: true` is staff-only (customers → 403) and hidden from customers; the other side is notified · `TICKET_CLOSED` |
| POST | `/tickets/{id}/parts {product_id, quantity}` | `ticket:work` + assigned (or admin) | while in progress; free stock issued now (movement `issue`, reference `ticket`), priced at today's catalogue price, chargeable when the ticket is · `STOCK_UNAVAILABLE`, `PRODUCT_UNAVAILABLE`, `INVALID_STATE` |
| POST | `/tickets/{id}/visits` `{scheduled_start, scheduled_end, technician_ids, site_address?, …}` | `ticket:read` + `appointment:write` | **201** service visit (address defaults to the product's site; `SITE_ADDRESS_REQUIRED` without a product); one open visit per ticket (`VISIT_ALREADY_BOOKED`); completing it uses the service checklist and does not resolve the ticket by itself |
| POST | `/tickets` (step 6b additions) | `ticket:create` | hazard words in the subject or description raise an automatic priority to P1 (timeline entry by System; staff-chosen priority kept). After saving, the ticket is triaged: rule-based at once, or by the configured AI model after the response |
| GET | `/tickets/{id}` → `triage` | staff only (null for customers) | current suggestion: `source` (`rules`/`llm`), category, urgency, suggested priority, summary, confidence, symptoms, safety terms, needs review, model, prompt/rules version, fallback reason, `matches_ticket`; actions `apply_triage`, `rerun_triage` for admins |
| PATCH | `/tickets/{id}` `{…, category?}` | `ticket:assign` (admin) | category change recorded on the timeline (`category_change`) |
| POST | `/tickets/{id}/triage/rerun` | `ticket:assign` (admin) | new suggestion now (AI if configured, else rules); earlier ones kept · `TICKET_CLOSED` |
| POST | `/tickets/{id}/triage/apply` `{version}` | `ticket:assign` (admin) | take the suggestion's category and priority (deadline follows); internal `triage_applied` note · `NO_TRIAGE`, `NO_CHANGE`, `VERSION_CONFLICT`, `TICKET_CLOSED` |
| GET | `/reports/overview?from=&to=` (step 6c) | `report:read` (admins only) | business report for a period of IST calendar days (default: the first of the month five months ago to today; at most 24 calendar months · `INVALID_PERIOD`, `PERIOD_TOO_LONG`, both 422). `sales`: orders, booked value (orders placed, not cancelled, incl. GST), average order value, collected (payments received, not voided), cancelled orders, outstanding balance *today*, per month (IST), by category (line totals), by salesperson (who prepared the accepted quotation), top 5 products. `leads` (created in the period, followed to today): created, quoted (a quotation was sent), won, lost, still open, conversion (won ÷ created), win rate (won ÷ closed), average days to win, by source; open pipeline by stage *today*. `service` (raised in the period): raised, resolved, open, SLA met/missed (resolved or closed by `sla_due_at`, as on the ticket page), average resolution hours overall and by priority, per month, by category, open tickets past their deadline *today*, triage (suggestions, by AI, applied, agreement of the latest suggestion with the final category — not accuracy, hazards flagged). `technicians`: visits scheduled in the period per technician (completed, needs revisit, upcoming, booked hours, revisit rate) and open tickets *today*; every active technician listed. `recommendations`: runs, quote requests, by category, leads from the wizard and how many were won. `forecast`: always `available: false` with months of order history vs the 24 needed. Rates are null when there is nothing to divide by. Read-only |
| GET | `/recommendations/questionnaires` | `recommendation:run` (admin, sales, customer) | the questions per supported category this business sells (`solar`, `cctv`, `purifier`): labels, type, unit, help, options, defaults, limits, and `one_of` groups (e.g. monthly units or bill) |
| POST | `/recommendations/{solar\|cctv\|purifier}/runs` `{inputs, lead_id?, customer_id?}` | `recommendation:run` | **201** rule-based ranking (docs/AI_DESIGN.md §A) stored as a run: `derived` needs, `assumptions`, `recommendations[]` (rank, score 0-1, price at the time, headline, `factors[]` with weight/normalised/contribution/sentence, warnings), `excluded[]` with reasons, `nearest[]` when nothing fits, engine and ruleset versions, `actions`. Answers are validated per category (`VALIDATION_ERROR` with `inputs.<field>` errors). Customers run for themselves (`lead_id`/`customer_id` → `FIELD_NOT_ALLOWED`); staff may give a lead they can see (404 otherwise) or a customer (`CUSTOMER_NOT_FOUND`, `CUSTOMER_MISMATCH`). `CATEGORY_NOT_FOUND` when the category does not exist |
| GET | `/recommendations/runs?lead_id&customer_id&category&page&page_size` · `/recommendations/runs/{id}` | `recommendation:run` + record-level | admins all; sales the runs they made and those on leads they can see; customers their own; others 404 |
| — | Prompt 6 additions to runs | — | questionnaires add solar `roof_type`, `shading` and CCTV `cameras`. Each recommended product adds `installation_charge`, `installed_price` (what the budget is compared with), `availability` (`in_stock`/`made_to_order`/`out_of_stock`), `available_units` and `attributes[]` (label/value, "Not listed" when missing); excluded products add `installed_price` and `availability` (out of stock is a hard exclusion by default). Runs add `weights[]` (key, label, weight used), `config_source` (`default`/`organisation`) and `score_note` (the match score is a normalised ranking score, not a probability) |
| GET/PUT | `/recommendations/settings` (step 6.2) | `catalog:manage` (admins) | per category the factors with current and default weights and whether they are customised, plus `exclude_out_of_stock`. PUT `{weights: {category: {factor: 0-1}}, exclude_out_of_stock}`: each category's weights must name exactly its factors and add up to 1 (422 `VALIDATION_ERROR`, `weights.<category>`); categories not sent keep their weights; audit-logged |
| POST | `/quotations` (step 6.2 addition) | `quotation:write` | optional `recommendation_run_id`: the run must be visible to the caller (404 `RECOMMENDATION_NOT_FOUND`) and for the same customer (422 `RECOMMENDATION_CUSTOMER_MISMATCH`); returned on quotations and copied to revisions. Questionnaire questions carry a `section` (the guided form's step). `/reports/overview` → `recommendations` adds `quotations_from_runs`, `quoted_first_choice`, `quoted_top_three`, `quoted_not_recommended`, `orders_from_runs`, `first_choice_rate` |
| POST | `/recommendations/runs/{id}/request-quote` `{notes?}` | customers only (`CUSTOMERS_ONLY` for staff) | creates an unassigned lead (source `recommendation`, follow-up tomorrow, estimate = first choice's price) and notifies admins and sales, or adds a note to the customer's open lead in that category and tells its owner; repeating it returns the run unchanged |

Catalogue, stock and movement lists are paginated (`{items,total,page,page_size}`); the customer list still returns a plain array. A database constraint that the service layer did not anticipate returns `409 CONSTRAINT_VIOLATION` without echoing database details.

## 1. Conventions

**Success**
```json
// list
{ "items": [...], "next_cursor": "eyJpZCI6...", "total": null }
// single
{ "id": "0192...", "...": "..." }
```

**Errors (RFC 9457 Problem Details)**
```json
{
  "type": "https://docs.example.com/errors/insufficient-stock",
  "title": "Insufficient stock",
  "status": 409,
  "code": "INSUFFICIENT_STOCK",
  "detail": "Only 2 units of SKU SOL-PNL-540 available.",
  "errors": [{ "field": "items[0].quantity", "message": "Exceeds available stock" }],
  "request_id": "req_01HF..."
}
```

| Status | Use |
|---|---|
| 400 | malformed request |
| 401 | not authenticated or session expired/revoked (`NOT_AUTHENTICATED`) — sign in again |
| 403 | authenticated but not permitted |
| 404 | not found **or** not visible to this user/org (don't leak existence) |
| 409 | state conflict (`QUOTE_EXPIRED`, `VERSION_CONFLICT`, `TECHNICIAN_UNAVAILABLE`) |
| 422 | validation error (Pydantic) — mapped to Problem Details shape |
| 429 | rate limited |

**Headers:** `X-Request-ID` (echoed), `Idempotency-Key` (payments, order creation, quote acceptance), `If-Match: <version>` on updates of versioned resources.

**Lists:** `limit` (≤ 100, default 25), `cursor`, `sort` (e.g. `-created_at`), filters per resource, `q` for search.

## 2. Endpoint map

### Auth & users
| Method | Path | Permission |
|---|---|---|
| POST | `/auth/login` | public (rate-limited) |
| POST | `/auth/logout` | authenticated |
| POST | `/auth/register` | public — creates customer account |
| POST | `/auth/password/forgot`, `/auth/password/reset` | public (rate-limited) |
| GET | `/auth/me` | authenticated — profile, role, permissions |
| GET/POST | `/users` | `user:manage` |
| PATCH | `/users/{id}` (role, active) | `user:manage` |

### Catalogue
| Method | Path | Permission |
|---|---|---|
| GET | `/catalog/categories` | public |
| GET | `/catalog/categories/{id}/attributes` | public |
| GET | `/catalog/products?category=&q=&spec.<key>=&min_price=&max_price=` | public (published only) / staff (all) |
| GET | `/catalog/products/{id_or_slug}` | public |
| POST/PATCH | `/catalog/products`, `/catalog/products/{id}` | `catalog:manage` |
| POST | `/catalog/products/{id}/archive` | `catalog:manage` |
| POST | `/catalog/products/{id}/images/upload-url` | `catalog:manage` |
| GET | `/catalog/products/{id}/price-history` | `catalog:manage` |

### Inventory
| GET | `/inventory/levels?product_id=&location_id=&low_stock=true` | `inventory:read` |
| POST | `/inventory/receipts` | `inventory:manage` |
| POST | `/inventory/adjustments` (reason required) | `inventory:manage` |
| GET | `/inventory/movements?product_id=` | `inventory:read` |

### CRM
| GET/POST | `/customers` (`?q=` fuzzy by name/phone) | `customer:read` / `customer:write` |
| GET/PATCH | `/customers/{id}` | record-level |
| GET | `/customers/{id}/timeline` (leads, quotes, orders, tickets) | record-level |
| POST | `/customers/duplicates/check` | `customer:write` |
| GET/POST | `/leads?status=&assigned_to=me&overdue=true&band=hot` | `lead:read` / `lead:write` |
| GET/PATCH | `/leads/{id}` | record-level |
| POST | `/leads/{id}/assign` | `lead:assign` |
| POST | `/leads/{id}/status` `{status, lost_reason?, next_follow_up_at?}` | record-level |
| GET/POST | `/leads/{id}/activities` | record-level |
| POST | `/public/enquiries` | public (captcha/rate-limited) → customer + lead |

### Recommendations
| POST | `/recommendations/{category_slug}/runs` `{inputs, lead_id?}` | public (anonymous session) / authenticated |
| GET | `/recommendations/runs/{id}` | owner or staff |
| GET | `/recommendations/{category_slug}/questionnaire` | public — field definitions for dynamic form |

### Sales
| GET/PATCH | `/quotations/{id}` (draft only) | record-level |
| PUT | `/quotations/{id}/items` (replace lines, server recomputes totals) | record-level |
| POST | `/quotations/{id}/send` | record-level |
| POST | `/quotations/{id}/revise` → new revision (draft) | record-level |
| POST | `/quotations/{id}/accept` · `/reject` | customer (own) or staff on behalf |
| GET | `/quotations/{id}/pdf` → presigned URL | record-level |
| GET/POST | `/orders` (POST `{quotation_id}`) | `order:read` / `order:write` |
| GET | `/orders/{id}` | record-level |
| POST | `/orders/{id}/cancel` `{reason}` | `order:cancel` |
| GET/POST | `/orders/{id}/payments` | `payment:write` |
| POST | `/payments/{id}/void` `{reason}` | `payment:void` (admin) |

### Field service
| GET/POST | `/appointments?technician_id=&from=&to=` | `appointment:read` / `appointment:write` |
| GET | `/appointments/availability?skill=&date=` | `appointment:write` |
| POST | `/appointments/{id}/status` | assigned technician / admin |
| POST | `/appointments/{id}/complete` `{serials[], checklist, notes}` | assigned technician |
| POST | `/appointments/{id}/photos/upload-url` | assigned technician |
| GET | `/assets?customer_id=` · `/assets/{id}` (with warranties, schedule) | record-level |
| GET | `/maintenance/due?within_days=30` | `appointment:write` |

### Support
| GET/POST | `/tickets?status=&priority=&assigned_to=me&sla=breaching` | record-level |
| GET/PATCH | `/tickets/{id}` | record-level |
| POST | `/tickets/{id}/assign` | `ticket:assign` |
| POST | `/tickets/{id}/status` | assigned / admin |
| POST | `/tickets/{id}/comments` (`is_internal`) | record-level |
| POST | `/tickets/{id}/parts` | assigned technician |
| POST | `/tickets/{id}/triage/rerun` | `ticket:assign` |
| GET/POST/PATCH | `/kb/articles`, `POST /kb/articles/{id}/approve` | `kb:manage` |

### Engagement, AI, reports, admin
| GET | `/notifications`, `POST /notifications/read-all` | authenticated |
| POST | `/feedback` `{subject_type: installation \| ticket, subject_id, rating 1-5, comment?}` (step 8.1: own completed installation visit or resolved/closed ticket; 422 `FEEDBACK_NOT_AVAILABLE`, 409 `FEEDBACK_EXISTS`, 403 `CUSTOMERS_ONLY`; ratings ≤ 2 notify admins) | `feedback:submit` |
| GET | `/feedback/pending` (the customer's finished, unrated jobs) | `feedback:submit` |
| GET | `/feedback/{subject_type}/{subject_id}` (own, or any for `feedback:read`; 404 otherwise or when not rated) | signed in |
| GET | `/assistant/status` (built in step 7.1: `ai` or `search` mode with the reason, and the tools this user's assistant may use) | `assistant:use` |
| GET/POST | `/assistant/conversations` (own only, newest first) · start one with `{content}` → `Exchange {conversation, user_message, reply}` (201) | `assistant:use` |
| GET/DELETE | `/assistant/conversations/{id}` (owner only, else 404 `CONVERSATION_NOT_FOUND`) | `assistant:use` |
| POST | `/assistant/conversations/{id}/messages` `{content ≤ 1000}` → `Exchange`; reply `mode` ai · search · safety · fallback · blocked, with `products` (catalogue snapshots), `sources`, `follow_ups`, `links`, `action`, `notice`. 429 `RATE_LIMITED`, 422 `CONVERSATION_FULL`. Replies are not streamed. | `assistant:use` |
| POST | `/assistant/actions/{id}/confirm` · `/cancel` (owner only; confirm creates or updates a lead with source `assistant`; idempotent; 409 `ACTION_CANCELLED`/`ACTION_CONFIRMED`, 422 `ACTION_EXPIRED`) | `assistant:use` (customers) |
| GET | `/tickets/{id}/guidance` (step 7.2: approved troubleshooting passages; customer-safe only for customers, safety notice only for possible hazards, technician checks for technicians/admins) · `/tickets/{id}/brief` (technician brief from records, staff only: 403 `STAFF_ONLY` for customers) | `ticket:read` + ticket visibility |
| GET | `/knowledge/search?q=&category=&limit=` (approved passages the user's role may read) | `assistant:use` |
| GET | `/knowledge/documents` · `/knowledge/documents/{id}` (with chunks) · POST `/knowledge/documents/{id}/status` `{status: approved \| withdrawn}` (audited) | `knowledge:manage` (admins) |
| GET | `/reports/overview?from=&to=` (built in step 6c; replaces the planned per-topic report endpoints; step 8.1 adds `quotations`, `products`, `inventory`, `open_tickets`, `feedback` and voided payments — definitions in docs/METRICS.md) | `report:read` |
| GET | `/audit-logs?entity_type=&entity_id=` | `audit:read` |
| GET/PATCH | `/settings/organization` | `settings:manage` |
| POST | `/internal/jobs/{job_name}` | job secret header, not exposed via frontend rewrite |
| GET | `/health/live`, `/health/ready` | public |

## 3. Example: create quotation

`POST /api/v1/quotations`
```json
{
  "customer_id": "0192f1c4-...",
  "lead_id": "0192f1c5-...",
  "from_recommendation_run_id": "0192f1c6-...",
  "valid_until": "2026-11-13",
  "items": [
    { "product_id": "0192...", "quantity": "1", "discount_percent": "5.00" }
  ]
}
```
Response `201`:
```json
{
  "id": "0192f1d0-...",
  "quotation_number": "QT-2026-00042",
  "revision": 1,
  "status": "draft",
  "items": [{
    "line_no": 1, "sku_snapshot": "SOL-KIT-3KW-ONG", "quantity": "1.000",
    "unit_price": "185000.00", "discount_percent": "5.00", "discount_amount": "9250.00",
    "tax_rate": "12.00", "tax_amount": "21090.00", "line_total": "196840.00"
  }],
  "subtotal": "185000.00", "discount_total": "9250.00",
  "tax_total": "21090.00", "grand_total": "196840.00",
  "discount_requires_approval": false,
  "version": 1
}
```
(Tax rate shown is an example value only; real rates are configured per product.)
