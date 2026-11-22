# Metric definitions

Every figure on the Reports page (`GET /api/v1/reports/overview`, admins only) is calculated by the server from the records with these rules. The page shows only real data from the database; there is no demonstration data in any chart. When there is nothing to divide by, a rate is `null` and shown as "—", never 0 %.

## Common rules

| Rule | Definition |
|---|---|
| **Period** | IST calendar days, `from` and `to` both included: from 00:00 IST on `from` to 00:00 IST on the day after `to`. Default: the first day of the month five months ago to today (six calendar months). At most 24 months. |
| **Months** | Monthly buckets are IST calendar months (`YYYY-MM` of the timestamp in Asia/Kolkata). |
| **Money** | Exact decimals from the database (`NUMERIC(12,2)`), sent as strings; INR; incl. GST unless stated. Charts use the amount only for bar length; the labels show the server's figures. |
| **Snapshot ("today")** | Figures marked *today* describe the moment the report is generated and ignore the period. |
| **Missing data** | Empty periods show zeros and "—" rates. Products, categories or people with no records are left out of rankings (technicians are always listed in Workload). |

## Sales and revenue

| Metric | Definition |
|---|---|
| **Booked revenue** | Sum of `grand_total` (incl. GST, after discounts) of orders **placed** in the period whose status is not `cancelled`. Monthly by the order's creation month. |
| **Order volume** | Number of those orders. |
| **Cancelled** | Orders placed in the period that are now `cancelled`, and their value (shown, never counted as booked). |
| **Average order value** | Booked revenue ÷ order volume (— with no orders). |
| **Collected** | Sum of payments with status `recorded` and `received_at` in the period. Voided payments are excluded. |
| **Voided payments / refunds** | Payments voided in the period (by void date), count and value. An order with payments can only be cancelled after its payments are voided, so a refund always appears here as a voided payment; the refund itself is paid outside the system (SECURITY R13). |
| **To collect (today)** | Sum of `balance_due` over orders that are not cancelled, whenever placed. |
| **By category / product performance** | Order line totals (incl. GST, after discount) of orders placed in the period, not cancelled, grouped by the product's category or product. Product performance lists the ten highest by value with units, number of orders, share of the period's line revenue, and how many quotations sent in the period (latest versions) included the product. |
| **By salesperson** | Booked revenue credited to whoever prepared the accepted quotation ("Not recorded" for orders without one). |

## Quotations

| Metric | Definition |
|---|---|
| **Sent** | Quotations with `sent_at` in the period, excluding `superseded` versions: a revision replaces its predecessor, so each offer is counted once by its latest sent version. Drafts and quotations awaiting approval are never counted. |
| **Accepted** | Of those, status `accepted` or `converted` (accepted quotations become orders). |
| **Rejected / Expired / Awaiting decision** | Status `rejected`; status `expired` or `sent` with `valid_until` before today (expiry is decided on read); `sent` and still valid. Sent = accepted + rejected + expired + awaiting. |
| **Quotation conversion rate** | Accepted ÷ sent. |
| **Won of decided** | Accepted ÷ (accepted + rejected + expired). |
| **Time to decision** | Average days from `sent_at` to `decided_at` for accepted and rejected quotations. |

## Leads

| Metric | Definition |
|---|---|
| **Cohort** | Leads **created** in the period, followed to today. |
| **Quoted** | The lead is won, or one of its quotations has been sent. |
| **Lead conversion rate** | Won ÷ created. A lead is won only through an accepted quotation (ADR-027). |
| **Win rate** | Won ÷ (won + lost). |
| **Average days to win** | `closed_at − created_at` for won leads. |
| **By source** | Created, won, lost and conversion per lead source (including `recommendation` and `assistant`). |
| **Open pipeline (today)** | Every open lead by stage, with estimated value, whenever created. |

## Inventory alerts (today)

| Metric | Definition |
|---|---|
| **Available** | On hand minus reserved, summed over all stock locations. |
| **Out of stock** | Stocked, not archived products with available ≤ 0. Services and other non-stocked items are never alerts. |
| **Low stock** | Stocked, not archived products with 0 < available ≤ their low-stock level (a level of 0 means "no alert"). |
| **Products to restock** | Up to ten of those, least available first. |

## Service tickets

| Metric | Definition |
|---|---|
| **Raised** | Tickets created in the period. |
| **Resolved** | Of those, tickets with a resolution time. |
| **SLA met / missed** | A ticket raised in the period and now resolved or closed meets its SLA when it was resolved (or closed) by `sla_due_at`; same rule as the ticket page. SLA met rate = met ÷ (met + missed). |
| **Average resolution time** | Hours from creation to resolution for resolved tickets. |
| **Open (today)** | Tickets whose status is open, assigned, in progress or on hold, whenever raised. |
| **Overdue (today)** | Open tickets past `sla_due_at`. Also shown per priority, with the number not yet assigned and the age of the oldest. |

## Technician workload

| Metric | Definition |
|---|---|
| **Completed / Needs revisit / Upcoming** | Visits scheduled in the period (by start time) where the technician is on the crew, by visit status; cancelled visits are excluded. |
| **Booked hours** | Sum of scheduled visit durations in the period. |
| **Revisit rate** | Needs revisit ÷ (completed + needs revisit). |
| **Open tickets (today)** | Open tickets assigned to the technician. |

## Customer feedback

| Metric | Definition |
|---|---|
| **Ratings / average** | Feedback given in the period (by date given): count and mean rating (1–5). Each finished job can be rated once, by its customer. |
| **Distribution** | Count per star. |
| **Low ratings** | Ratings of 1 or 2 (admins are notified when they arrive). |
| **Response rate** | Jobs finished in the period (tickets resolved or closed, installation visits completed) that have been rated so far ÷ those jobs. |
| **By technician** | Ratings given in the period by who did the work: the ticket's assigned technician or the installation visit's first technician. |
| **Latest comments** | The five newest comments in the period, with rating and job number (no customer names). |

## Recommendations

Definitions in ADR-037: runs and quote requests by run date; leads from the wizard; quotations prepared from a recommendation and where the quoted product ranked; orders from them.

## Forecast

None is shown until there are at least 24 months of order history and a method has been back-tested (AI_DESIGN §E).
