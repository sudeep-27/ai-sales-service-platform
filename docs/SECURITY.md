# Security & Privacy

Baseline: **OWASP ASVS Level 1**, OWASP API Security Top 10 (2023), India **DPDP Act 2023** principles.

## 1. Threat model (summary)

| Asset | Threat | Control |
|---|---|---|
| Customer PII (names, phones, addresses) | Cross-tenant / cross-customer access (BOLA/IDOR) | org scoping from token on every query; record-level policies; UUIDv7 ids; 404 for invisible records; automated permission-matrix tests |
| Prices, discounts | Sales rep gives unauthorised discount | server-side totals; approval threshold; audit log on approve/price change |
| Accounts | Credential stuffing, brute force | argon2id; rate limit + progressive delay on login; generic error messages; optional lockout after N failures |
| Sessions | Token theft via XSS | httpOnly cookies; strict CSP; React auto-escaping; no `dangerouslySetInnerHTML` without sanitiser |
| Sessions | CSRF | SameSite=Lax + custom header / double-submit token on mutations |
| Refresh tokens | Replay | rotation + reuse detection revokes token family |
| Financial records | Tampering | immutability triggers on sent quotes, ledger tables, audit log; payments voided not deleted |
| AI features | Prompt injection, data exfiltration, cost abuse | tools are read-only except confirmed enquiry; grounding checks; PII redaction; rate limits & token budgets |
| Uploads | Malware, oversized files, stored XSS via SVG | content-type whitelist (jpeg/png/webp/pdf), size limits, no SVG uploads, presigned URLs scoped to one key, re-encode images |
| Secrets | Leak via repo or frontend bundle | env vars only on Vercel/Render; `.env` gitignored; gitleaks in CI + pre-commit; only `NEXT_PUBLIC_*` reaches browser and contains no secrets |
| Infrastructure | Dependency vulnerabilities | Dependabot; `pip-audit` and `npm audit --omit=dev` in CI |

## 2. Authentication
- Password policy: min 10 chars, checked against common-password list; no forced rotation (NIST 800-63B).
- Access JWT 15 min (HS256 with 256-bit secret in MVP; claims: `sub`, `org`, `role`, `perms_version`, `exp`, `jti`). Refresh 14 days, rotating, stored hashed.
- Deactivating a user or changing role bumps `perms_version` → existing access tokens rejected at next request.
- Email verification required before customer portal access to quotes/orders.
- Admin accounts: TOTP 2FA (phase 2; designed for now via `user_mfa` table).

## 3. Authorisation
- Deny by default. Every router has an explicit permission dependency; a test enumerates all routes and fails if any route lacks one (except an explicit public allowlist).
- Record-level policies live in `<module>/policies.py` and are unit-tested per role.
- `organization_id` never accepted from clients.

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
