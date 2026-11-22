# Security & Privacy

Baseline: **OWASP ASVS Level 1**, OWASP API Security Top 10 (2023), India **DPDP Act 2023** principles.

## 1. Threat model (summary)

| Asset | Threat | Control |
|---|---|---|
| Customer PII (names, phones, addresses) | Cross-tenant / cross-customer access (BOLA/IDOR) | org scoping from token on every query; record-level policies; UUIDv7 ids; 404 for invisible records; automated permission-matrix tests |
| Prices, discounts | Sales rep gives unauthorised discount | server-side totals; approval threshold; audit log on approve/price change |
| Accounts | Credential stuffing, brute force | argon2id; rate limit on login and reset; generic error messages; constant-time-ish verification for unknown emails |
| Sessions | Token theft via XSS | httpOnly cookies; strict CSP; React auto-escaping; no `dangerouslySetInnerHTML` without sanitiser |
| Sessions | CSRF | SameSite=Lax cookie + required `X-Requested-With` header + Origin/Referer check on mutations |
| Sessions | Stolen cookie replay | opaque token stored hashed; server-side revocation on logout/reset/role change; idle + absolute expiry |
| Financial records | Tampering | immutability triggers on sent quotes, ledger tables, audit log; payments voided not deleted |
| AI features | Prompt injection, data exfiltration, cost abuse | tools are read-only except confirmed enquiry; grounding checks; PII redaction; rate limits & token budgets |
| Uploads | Malware, oversized files, stored XSS via SVG | content-type whitelist (jpeg/png/webp/pdf), size limits, no SVG uploads, presigned URLs scoped to one key, re-encode images |
| Secrets | Leak via repo or frontend bundle | env vars only on Vercel/Render; `.env` gitignored; gitleaks in CI + pre-commit; only `NEXT_PUBLIC_*` reaches browser and contains no secrets |
| Infrastructure | Dependency vulnerabilities | Dependabot; `pip-audit` and `npm audit --omit=dev` in CI |

## 2. Authentication (implemented in Phase 1 — see ADR-020)
- **Sessions, not JWTs.** Login issues a 256-bit random token in an `httpOnly`, `SameSite=Lax` cookie (`vl_session`; `Secure` is forced in production). Only its SHA-256 digest is stored in `user_sessions`, so a database leak does not reveal usable tokens.
- Lifetime: 14 days absolute, 72 hours idle; `last_seen_at` is touched at most every 5 minutes.
- Logout, password reset, role change and deactivation **revoke sessions server-side** — the next request is rejected immediately (no waiting for a token to expire).
- Passwords: **argon2id** (t=3, m=64 MiB, p=1; production refuses settings below the OWASP minimum). Hashes are upgraded transparently on login when parameters change. Policy: 10–128 characters, rejects a common-password list, the user's email, and highly repetitive strings. No forced rotation (NIST 800-63B).
- Login failures return one generic `INVALID_CREDENTIALS` message whether the email exists, the password is wrong or the account is inactive; a dummy hash is verified for unknown emails so response time does not reveal which.
- Password reset: always answers `202`; the single-use token (stored hashed, 30-minute expiry) is delivered through the outbox; using it revokes every session.
- Self-registration creates **customer** accounts only. Role fields in the payload are rejected (`extra="forbid"` → 422). An email matching an existing customer record is not auto-linked (`ACCOUNT_LINK_REQUIRED`), so nobody can claim another person's history by registering with their email.
- Rate limiting: login is limited per account and per IP; registration and password-reset requests per IP (5 per 15 minutes by default). Over the limit the API answers `429` with `Retry-After`. A successful login clears the account counter.
- CSRF: every state-changing request must carry `X-Requested-With` and, when the browser sends `Origin`/`Referer`, it must be an allowed origin. Combined with `SameSite=Lax` this blocks cross-site form posts and simple-request forgery.

## 3. Authorisation (implemented in Phase 1)
- **Deny by default.** Every route depends on `require("<permission>")` or is listed in `PUBLIC_ROUTES` (`app/api/v1/router.py`). `test_every_route_is_protected_or_explicitly_public` walks the dependency tree of every route and fails the build otherwise.
- Permissions come from the role on the **server-side** session (`app/identity/permissions.py`, synced to the `role_permissions` table). Nothing in a request body or query string can change the caller's role, organisation or customer identity.
- Matrix (summary): Admin — everything. Sales executive — catalogue read, customers, leads, own quotations/orders, payments on own orders; discounts above the organisation limit need admin approval. Technician — inventory read, and the visits they are on: customer name, phone and address and what to install, never prices, orders, payments, users or audit; they update progress and complete only visits they are on (admins can cover). Customer — read their own sent quotations, orders, visits (crew names only, no internal notes) and installed products; accept/reject their own quotations. Sales — book, move and cancel visits for orders they can see, plus service and maintenance visits; raise and follow every service ticket (assignment, priority, charges and closing are admin decisions). Technicians work only on tickets assigned to them (they can read tickets with a visit they are on). Customers raise and follow their own tickets, confirm or reopen them, and never see internal notes.
- Record-level rules in `app/sales/policies.py` and `app/crm/service.py`: a salesperson sees only quotations they created; a customer sees only their own records and never drafts; anything outside the caller's scope answers **404**, not 403, so ids cannot be probed.
- Hiding buttons in the frontend is **not** a control; every rule above is enforced in the API and tested there.
- `organization_id` is never accepted from clients.
- Stock figures (on hand, reserved, available) are returned only to users with `inventory:read`; the public catalogue only says in stock / out of stock. Technicians see stock but never prices or price history.
- Leads: admins see all; a sales executive sees leads assigned to them plus unassigned leads, and must claim a lead before changing it. Reassigning someone else's lead needs `lead:assign` (admins). Other leads answer 404. Technicians and customers have no lead access.
- Notifications are per user; reading or marking another user's notification returns 404. Notification links are stored as relative app paths only (database CHECK), and the web app re-checks them before rendering.
- The web app accepts a post-login redirect only to `/app…` paths, so `/login?next=https://evil.example` cannot send users elsewhere.

## 4. Transport & headers
- HTTPS only (Vercel/Render provide TLS); HSTS.
- CORS: backend allows only the production and preview frontend origins (browser traffic normally goes through the same-origin rewrite, so CORS is defence-in-depth).
- Headers via Next.js config: `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, `frame-ancestors 'none'`.

## 5. Data protection & privacy
- Data minimisation: no Aadhaar/PAN collection. GSTIN only for business customers.
- Marketing consent stored with timestamp; transactional messages don't require it.
- Customer data export and erasure (anonymisation) endpoints for admin to fulfil requests.
- PII never logged; logs scrubbed by a structlog processor; Sentry `send_default_pii=False` + scrubbing.
- LLM calls: redact phone/email/addresses; send only necessary text.
- Backups: managed Postgres daily backups; restore drill documented in DEPLOYMENT.

## 6. Input validation
- Pydantic strict models on every request (extra fields forbidden).
- SQLAlchemy parameterised queries only; dynamic sort/filter fields whitelisted.
- Phone normalised with `phonenumbers` (default region IN); pincode 6 digits.

## 7. Audit
Actions always audited: login success/failure (security log), role/permission changes, user (de)activation, product price changes, discount approval, quotation send/accept, order cancel, payment record/void, stock adjustment, ticket reassignment, data export/erasure.

## 8. Security testing
- Automated: permission-matrix API tests, IDOR tests (user A cannot read user B's records), gitleaks, pip-audit, npm audit, Bandit, OWASP ZAP baseline scan against preview (phase 2 workflow).
- Manual checklist before each production release in `TEST_PLAN.md`.


## 9. Residual risks and limitations (honest status, Phase 1)
Passing tests show the listed behaviours work; they do **not** make the system "secure" or "compliant" with ASVS, DPDP or any other standard. Known gaps:

| # | Gap | Impact | Plan |
|---|---|---|---|
| R1 | Rate limiter is **in-process memory** | Limits reset on restart and are per-instance; with several API instances an attacker gets N× the attempts | Move to Postgres- or Redis-backed counters before scaling beyond one instance |
| R2 | Login is limited per account **and** per IP (5 per 15 min each) | An attacker can lock a real user out of login for 15 minutes by failing 5 times (nuisance denial of service); a slow, widely distributed guess campaign stays under the limits | Progressive delay instead of hard block; alerting on spikes; CAPTCHA after repeated failures |
| R3 | Client IP is taken from the socket | Behind Render's proxy all requests may share one IP unless `--proxy-headers` with trusted proxies is configured | Configure uvicorn `--proxy-headers --forwarded-allow-ips` for the host in DEPLOYMENT |
| R4 | **No email verification** yet | Anyone can register with an address they do not own (they cannot see another customer's data — see ACCOUNT_LINK_REQUIRED — but can create noise accounts) | Verification email via the outbox in the engagement phase |
| R5 | Reset links sit in `outbox_messages` until an email worker exists | Anyone with database read access can use an unexpired reset link | Email worker phase; purge sent messages; DB access limited to admins |
| R6 | Registration reveals whether an email is already registered (`EMAIL_TAKEN`) | Account enumeration via the sign-up form (login and reset do not leak) | Accept the trade-off for UX, or switch to "check your inbox" flow once email verification exists |
| R7 | No 2FA / TOTP for admins | A phished admin password is full compromise | Phase 2 (`user_mfa` designed) |
| R8 | CSP / security headers not yet configured in Next.js | XSS impact is not reduced by CSP; sessions are httpOnly so tokens cannot be read by script, but script could act as the user | Add headers in the deployment phase and test with a scanner |
| R9 | Session cookie is `SameSite=Lax`, not `Strict` | Top-level GET navigations from other sites carry the cookie; safe only because GET endpoints never change state | Keep GETs side-effect free (reviewed in tests); revisit if needed |
| R10 | Audit log is append-only at the **database trigger** level only | A database superuser can disable the trigger | Ship audit events to external log storage in production |
| R11 | PII scrubbing in logs relies on not logging bodies | No automated test proves logs are PII-free | Add a structlog redaction processor + test |
| R12 | Single organisation in practice | Tenant isolation is coded (`organization_id` scoping) but not exercised with two real tenants | Add a two-organisation test before onboarding a second tenant |
| R13 | Payments are recorded by staff; there is no payment gateway and refunds happen outside the system | A salesperson could record money that never arrived; a refund is not tracked here | Every payment records who entered it and is audited; an admin can void it with a reason (kept in history); the paid amount always equals recorded payments (database check). If online payments are added, use the gateway's verified webhook in its test mode first, never a "paid" button |
| R14 | Dependency and container scanning only in CI | A vulnerable dependency can exist between scans | Dependabot alerts enabled on the repository |
| R15 | Product images are loaded from admin-supplied external https hosts | The image host learns viewers' IPs; a compromised host could serve offensive images | No referrer is sent; https-only and alt text enforced by the database; move to own storage (ADR-024) and add a CSP `img-src` list |
| R16 | Notifications poll every minute per open tab | Extra load if many tabs are open | Light indexed query; switch to server-sent events if needed |
| R17 | Quotation emails are queued in the outbox but no dispatcher sends them yet | Customers learn about a quotation only in their account (in-app notification) | Add the outbox dispatcher with a transactional email provider; templates escape all customer data |
| R18 | Staff can record a customer's acceptance or rejection on their behalf | A salesperson could accept for a customer without real consent | Limited to the quotation's owner or an admin, written to the audit log with the actor; customers can see the decision in their account. Consider requiring the customer's own confirmation for large orders |
| R19 | "Print / Save as PDF" is produced by the viewer's browser | Layout varies slightly by browser; no tamper-evident document | Server-generated, signed PDF in a later phase if customers need it for financing |
| R20 | Payment, receipt and cancellation emails are queued but not sent (no dispatcher yet, see R17) | Customers see payments only in their account | Outbox dispatcher in a later phase |
| R21 | Technicians see the customer's name, phone number and site address for every visit they are on, including finished ones | Personal data stays visible after the job | Needed to do the work; limited to the crew, never prices or payments. Consider hiding contact details some days after completion |
| R22 | Completion trusts the technician's checklist and serial numbers; there are no photos or customer signature yet | A technician could mark unfinished work as complete | Every completion is audited with who and when; serial numbers are unique per product; the customer is notified and can raise a complaint. Photo upload (private storage, short-lived links) and customer sign-off are planned |
| R23 | The "Map" button opens Google Maps with the site address | The address is sent to Google when a technician uses it | Only on click, only to staff; no API key or tracking in the app |
| R24 | A completed installation cannot be undone in the app | A wrong completion (e.g. wrong serial number) needs a database fix | Deliberate: stock, warranties and history must not be rewritten casually. A future "correction" flow should add records, not edit them |
| R25 | SLA deadlines count wall-clock hours (nights, Sundays and holidays included) | Deadlines can be stricter than the business promises | Hours per priority are configurable per organisation (`sla_hours`); business-hours calendars are future work |
| R26 | Ticket charges are recorded, not invoiced or collected | A chargeable repair can be done without the money being collected | The charge and chargeable parts are visible to admins and the customer; payment collection for service work is a later phase |
| R27 | Tickets have no photo or file attachments yet | Customers describe problems in words only | Private storage with short-lived links is planned (same as installation photos, R22) |
| R28 | The customer's ticket text is free text shown to staff | Could contain personal data or abusive content | Rendered as plain text (React escapes it; no HTML), length-limited by the database; nothing is sent to an AI service yet |
| R29 | Recommendations need a signed-in account; there is no anonymous visitor flow | Visitors must register before they can try the wizard | Deliberate: an anonymous endpoint that writes runs and leads needs per-IP limits, bot protection and data retention rules first |
| R30 | No limit on how many recommendation runs an account makes | A signed-in user could fill the database with runs | Runs are small and need an account; add a per-account rate limit (shared limiter, R1) and a retention job if abused |
| R31 | Answers (monthly bill, household size, budget) are stored with each run and shown to staff who can see it | Mildly personal data kept indefinitely | Needed to explain and reproduce the recommendation; visible only to the customer, admins and sales on their leads; include runs in any data-export or erasure flow |
| R32 | A customer's quote request notifies every admin and sales executive | Notification noise if a customer repeats requests | One request per run (idempotent), and further requests in the same category join the open lead as notes instead of new leads |
| R33 | Redaction before the AI call is pattern-based (emails, phone-like numbers, long digit runs, the customer's name) | Other personal details written in free text (a neighbour's name, an address) can reach the AI provider | Only when an AI provider is configured; the redacted prompt is stored so it can be reviewed; use a provider setting that excludes data from training; consider an NER-based redactor |
| R34 | The AI provider key is a secret in the API's environment | A leaked key costs money and exposes prompts | Only in `.env` / the host's secret store (never in git or `NEXT_PUBLIC_*`); monthly token budget caps spend; rotate on suspicion |
| R35 | Hazard keywords can be gamed or missed | A customer could add "smoke" to jump the queue; an unusual description of a hazard could be missed | Admins can lower the priority (recorded on the timeline); the rule errs on the side of urgency; staff read every P1. Missing a hazard is checked by the safety recall test |
| R36 | Triage quality is measured only on a small synthetic set written by the developer | Real-world accuracy is unknown | Labelled as such in docs and UI ("check before applying"); track applied vs changed suggestions from the timeline once real tickets exist |
| R37 | Reports show business-wide revenue, collections, salesperson results and technician workload | Sensitive commercial and staff-performance data | Admin-only permission `report:read`, checked on the endpoint (the hidden menu item is not the control); queries scoped to the signed-in organisation; no customer names or contact details in the report; the CSV export contains monthly totals only |
| R39 | Record times come from the API server's clock, which the demo story can shift for its own task | A wrong server clock would mis-date records; misuse of the simulated clock could back-date records | The shift lives in a per-task `ContextVar` and is only called by the demo script and tests (refuses production; no endpoint or setting reaches it); hosts use NTP; sign-in sessions keep a separate real clock |
| R40 | Admins can change the recommendation weights for the whole organisation | A careless or malicious change could push expensive or unsuitable products up the ranking | Hard limits (fit, budget, stock) are not configurable through weights; weights are validated; every change is audit-logged with before/after; each run stores the weights it used, so a result can always be explained afterwards |
| R41 | The assistant's grounding and safety checks are text heuristics | A wrong statement without a number (e.g. "this kit suits a sloping roof") can still be shown; a correct answer can be withheld | Prices, stock and product facts on screen come from tool results, not the model; invented amounts, discounts, warranty periods and dates are blocked; AI answers are labelled and the page says they can be wrong; the redacted request and answer are stored for review; grounding evaluation in step 7.3 |
| R42 | Prompt injection through the user's message or a document passage | The model could be talked into ignoring its instructions | User text and tool results are wrapped as data; the model can only call allow-listed tools, each checked again for the user's permission and validated; no tool changes data except preparing an enquiry the user must confirm; invented discounts are blocked by the grounding check |
| R43 | Conversations store whatever the user types | Personal data in free text is kept in our database and, redacted, sent to the AI provider | Visible only to the owner (not admins), deletable by the owner, messages cannot be edited; redaction before any AI call (R33); a retention job for old conversations and AI call records is still to be built |
| R44 | Assistant cost and abuse | Many messages cost tokens and server time | 1,000 characters per message, 20 messages per user per 10 minutes (per process, R1), 50 per conversation, a monthly token budget per organisation after which it falls back to search mode; tool turns and time are capped per message |
| R45 | Knowledge documents are approved by their file's front matter and the shipped ones are sample wording | Anyone who can change the repository can publish "approved" text; sample policies are not a real business's terms | Changes go through code review; admins can withdraw a document at once (audited); the documents state that they are samples and must be replaced before going live; prices, discounts and dates are kept out of documents (tested) |
| R46 | The technician brief lists earlier tickets on the same installed product | Someone who can open the current ticket sees the category, status and resolution notes of earlier ones they may not be assigned to | Needed to diagnose repeat faults; no prices, contact details or internal comments; customers cannot open the brief at all (403) |
| R47 | Feedback comments are free text from customers | Could contain personal details or abuse; shown to admins in Reports and to admins/sales on the job | Limited to 1,000 characters, rendered as plain text, no customer names in the report; only the customer of the job can submit it, once; a retention rule for comments is not defined yet |
| R38 | Each report request runs about 25 aggregate queries | A user refreshing a 24-month report repeatedly adds database load | Admins only; period capped at 24 months; indexes on the period columns; cache or materialised views if volumes grow; add the shared rate limiter (R1) |
