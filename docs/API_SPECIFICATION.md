# API Specification (outline)

Base URL: `/api/v1` · JSON · `snake_case` · money as strings · auth via httpOnly cookies.
The **generated OpenAPI document** (`/api/v1/openapi.json`) is the source of truth once code exists; this file defines conventions and the endpoint map so frontend and backend can be built against the same plan.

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
| 401 | not authenticated / token expired (`TOKEN_EXPIRED` → client refreshes) |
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
| POST | `/auth/refresh` | refresh cookie |
| POST | `/auth/logout` | authenticated |
| POST | `/auth/register` | public — creates customer account |
| POST | `/auth/password/forgot`, `/auth/password/reset` | public (rate-limited) |
| GET | `/me` | authenticated — profile, role, permissions |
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
| GET/POST | `/quotations` (`from_recommendation_run_id` optional) | `quotation:read` / `quotation:write` |
| GET/PATCH | `/quotations/{id}` (draft only) | record-level |
| PUT | `/quotations/{id}/items` (replace lines, server recomputes totals) | record-level |
| POST | `/quotations/{id}/submit-approval` · `/approve` · `/reject-approval` | write / `quotation:approve` |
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
| POST | `/feedback` | customer (own completed job) |
| POST | `/assistant/conversations` · `POST /assistant/conversations/{id}/messages` (SSE stream) | public (rate-limited) / authenticated |
| GET | `/reports/sales-summary?from=&to=&group_by=month|category|salesperson` | `report:read` |
| GET | `/reports/pipeline`, `/reports/tickets-sla`, `/reports/technician-utilization` | `report:read` |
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
