# Design System

Goal: a calm, dense, trustworthy B2B tool (think Linear / Stripe Dashboard / Attio), not a template. Colour carries meaning; decoration does not.

## 1. Foundations

**Typography**
- UI: **Inter** (variable) via `next/font`; numbers use `font-variant-numeric: tabular-nums` in tables and money.
- Mono (SKUs, document numbers): **JetBrains Mono**.
- Scale (px): 12 caption · 13 table/body-small · 14 body (default in app) · 16 body (marketing) · 18 h4 · 20 h3 · 24 h2 · 30 h1 · 36–48 marketing hero. Line-height 1.5 body, 1.25 headings. Weights 400/500/600 only.

**Spacing & layout** — 4 px base; Tailwind scale. Page padding 24 px desktop / 16 px mobile. Content max-width 1280 px (app), 1120 px (marketing). Radius: 6 px controls, 8 px cards, 12 px dialogs. Shadows: only `sm` on popovers/dialogs; cards use 1 px borders.

**Colour** (CSS variables → shadcn tokens; light and dark themes)
- Brand primary: deep teal-blue `hsl(199 89% 32%)` (evokes solar/water/tech without being generic purple); hover one step darker.
- Accent: warm amber `hsl(38 92% 50%)` — used sparingly for solar highlights and the "recommended" marker.
- Neutrals: slate scale for text, borders, backgrounds (`slate-50` page bg, `white` surfaces in light mode).
- Semantic: success `green-600`, warning `amber-600`, danger `red-600`, info `blue-600`; each with a subtle background (`*-50`) and text pairing that passes 4.5:1.

**Status colour map** (single source: `StatusBadge` component)

| Meaning | Colour | Examples |
|---|---|---|
| Neutral / not started | slate | draft, new, scheduled, upcoming |
| In progress | blue | contacted, assigned, in_progress, en_route |
| Waiting / attention | amber | pending_approval, on_hold, awaiting_stock, due soon |
| Positive outcome | green | accepted, won, completed, resolved, paid |
| Negative / blocked | red | rejected, lost, cancelled, SLA breached, critical |
| Terminal inactive | slate muted | expired, superseded, closed |

Never rely on colour alone: badges always include text; priority also shows an icon.

**Icons:** Lucide, 16 px in tables, 20 px in nav.

## 2. Layouts

- **Staff app:** collapsible left sidebar (Dashboard, Leads, Customers, Quotations, Orders, Schedule, Tickets, Catalogue, Inventory, Reports, Settings — filtered by role), top bar with global search (⌘K command palette), notifications bell, user menu.
- **List → detail:** list page with filter bar + table; detail pages with header (title, status badge, primary action, overflow menu), tabs (Overview, Activity, Documents) and a right-hand summary panel on wide screens.
- **Customer portal:** simple top nav, card-based (My quotations, My orders, My products & warranties, Support).
- **Technician view:** mobile-first "Today" list of jobs, large tap targets, one primary action per screen.
- **Marketing:** clear category entry points, product pages with spec tables, "Find the right system" questionnaire as a stepper.

## 3. Components & patterns

- **Tables:** TanStack Table; server-side pagination/sort/filter; sticky header; row hover; right-aligned numeric columns; column visibility saved per user; bulk actions bar; row click → detail.
- **Filters:** inline filter chips + "More filters" popover; filters reflected in URL query string (shareable).
- **Forms:** label above field, helper text, inline validation on blur, errors from server mapped to fields; money inputs with ₹ prefix and en-IN grouping; long forms split into sections; sticky footer with Save/Cancel; unsaved-changes guard.
- **Dialogs:** for short confirmations and small creates; destructive actions require typing or explicit confirm, describe consequence.
- **Notifications:** toasts (sonner) for transient results; persistent in-app notifications in the bell; inline alerts for page-level problems.
- **Charts:** only where they answer a question (revenue trend, pipeline by stage, SLA compliance). In-house accessible components (`components/charts`, ADR-041): neutral palette + brand, no 3D, no gradients, always with labels and a screen-reader table; CSV for the monthly figures.
- **AI UI:** AI-generated fields carry a small "AI" label with confidence and an "Edit" affordance; recommendation cards show score breakdown in an expandable "Why this?" section; assistant replies render product cards from data.

## 4. States
- **Loading:** skeletons matching final layout (no full-page spinners); buttons show inline spinner and disable.
- **Empty:** short explanation + primary action ("No leads yet — Add lead"), and a different message for "no results for filters" with a clear-filters button.
- **Error:** human message + retry; show `request_id` in a details disclosure for support.
- **Success:** toast + navigate to the created record.
- **Cold start (free hosting):** after 3 s of no response, show "Waking up the server, this can take a few seconds".

## 5. Accessibility & responsiveness
- WCAG 2.2 AA; shadcn/Radix primitives for focus management; visible focus ring (2 px brand); all interactive elements reachable by keyboard; `aria-live` for toasts and async results; form errors linked via `aria-describedby`.
- Breakpoints: 360 (mobile) · 768 (tablet) · 1024 (sidebar expands) · 1280+. Tables collapse to card lists below 768 px for portal/technician views; staff tables scroll horizontally with a sticky first column.
- Respect `prefers-reduced-motion`; motion limited to 150–200 ms transitions.
- Dates `14 Oct 2026`, times `4:05 PM IST`; money `₹1,96,840.00` (Indian grouping via `Intl.NumberFormat('en-IN', {style:'currency', currency:'INR'})`).
