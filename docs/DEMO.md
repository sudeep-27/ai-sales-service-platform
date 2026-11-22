# Demo guide

How to fill a local database with a realistic history and walk someone through the system in about ten minutes. Everything here is demo data in a development database; the commands refuse to run in production.

## 1. Prepare the data (once)

From `apps/api`, with the database migrated:

```bash
SEED_DEMO_PASSWORD='<choose a strong one>' uv run python -m app.scripts.seed
SEED_DEMO_PASSWORD='<the same password>' uv run python -m app.scripts.demo_story
```

On Windows PowerShell:

```powershell
$env:SEED_DEMO_PASSWORD="<the same password>"; uv run python -m app.scripts.seed; uv run python -m app.scripts.demo_story
```

* **Seed:** the demo business (Voltline), five accounts, the catalogue with stock, a set of open leads, and the approved knowledge documents (`python -m app.scripts.knowledge_ingest` loads or refreshes them on their own).
* **Demo story:** about five months of history for 12 customers, played through the real API as the right person each time (salesperson, admin, technician, the portal customer). Only the clock is moved to past dates (`simulated_clock`, ADR-035), so every rule, permission check, stock movement, document number and timeline entry is real. It runs once; a second run changes nothing. It makes about 200 requests: seconds on a local database, about 5–7 minutes on a remote one such as Neon. Ticket triage uses the keyword rules (no AI calls).

Accounts (password = `SEED_DEMO_PASSWORD`): `admin@voltline.test` (Priya, owner), `sales@voltline.test` (Karthik), `tech@voltline.test` (Imran), `tech2@voltline.test` (Suresh), `customer@voltline.test` (Ravi, portal customer).

### What the story contains

| Customer | Journey |
|---|---|
| Anita Rao (Mysuru) | Phone enquiry → solar recommendation → quotation → accepted → 50 % advance → installed by Imran → balance paid. Two months later: "Generation has dropped", raised as *Other*; the admin applies the triage suggestion (*Performance*); fixed within the SLA |
| Deepak Hegde (Bengaluru) | Walk-in → CCTV for his shop → paid in full → installed by Suresh. Later "Camera 3 shows no video": fixed after 42 hours, **SLA missed** |
| Lakshmi Iyer (Mysuru) | Referral → purifier quotation → **rejected** ("cheaper brand") → lead lost |
| Mohammed Farooq (Hassan) | Website → 5 kW three-phase solar with a 3 % discount → 30 % paid by cheque → installed; **balance still due** |
| Sneha Kulkarni (Mandya) | Phone enquiry → called → **lost** ("not ready this year") |
| Ravi Gowda (portal) | Uses the **recommendation wizard himself** → requests a quote → Karthik claims the lead and quotes → Ravi **accepts online** → paid → installed. Later reports a leak from the portal; fixed the same day; Ravi confirms the fix |
| Prakash Shetty (Udupi) | Referral → 2 kW solar → paid in two parts → installed. **Two hours ago:** "Burning smell near the inverter" → the safety rule raised it to **P1**; assigned to Imran |
| Kavya Reddy (Bengaluru) | Website → 8-camera office CCTV → paid → installed |
| Rohan Das (Mysuru) | Referral → contacted → **follow-up overdue** |
| Nandini Gowda (Mysuru) | Solar quotation accepted last week → 50 % paid → **installation tomorrow** (Suresh) |
| Arjun Menon (Mysuru) | Hybrid solar quotation sent 3 days ago, **waiting for his decision** |
| Farida Begum (Mysuru) | Walk-in two days ago, **new lead** |

## 2. The walkthrough (about fifteen minutes)

1. **Sign in as Ravi (customer) → Recommendations.** Answer the solar questions: the result explains every score factor and why products were excluded. *Point out:* rule-based and explained, not a black box (ADR-032).
2. **Sign in as Karthik (sales).** Dashboard: his pipeline, the overdue follow-up (Rohan), hot leads. Open **Arjun Menon's lead** → recommendation card → the sent quotation. *Point out:* totals and GST are computed on the server; sent quotations are frozen (revisions instead).
3. **Sign in as Priya (admin) → Reports.** Six months of booked vs collected, sales by category and salesperson, the funnel (including the wizard lead), SLA met vs missed, technician workload, and the forecast notice ("not enough history"). *Point out:* numbers come straight from the records; rates show "—" when there is nothing to divide by; nothing is forecast without enough data (ADR-034).
4. **Service tickets** (still as Priya): the **P1 burning-smell ticket** at the top. Open it: the timeline shows "System" raising the priority, and the triage card shows *Safety · Critical* from the keyword rules. Open Anita's closed ticket to see an applied suggestion. *Point out:* safety rule first; AI optional with rule fallback; staff decide (ADR-033).
5. **Orders:** Farooq's order with a balance due, payments with references, never card details. Stock levels and the movement history behind each installation.
6. **Sign in as Suresh (technician).** Tomorrow's installation for Nandini: checklist, address, no prices shown.
7. **Sign in as Ravi (customer).** His quotation and order history, his installed purifier with warranty and next maintenance date, his resolved ticket.
8. **Assistant** (as Ravi, then as Priya). Ask "solar kit warranty": product cards with prices and stock come from the catalogue and the sources from the approved documents. Ask "There are sparks from my inverter": a fixed safety reply with a link to raise a ticket, and the model is never asked. Without an AI key a yellow banner says AI answers are unavailable (search mode). *Point out:* the AI can only use allow-listed tools that check permissions, invented prices or discounts are withheld, enquiries need the customer's Confirm (ADR-039).
9. **Ticket guidance** (as Ravi, then as Imran or Priya on Prakash's P1 ticket). Ravi sees customer-safe steps; on a hazard only the red safety notice. Staff also see the technician checks, "why this priority", and the **Technician brief** with Copy. *Point out:* built from the records and approved documents, no AI (ADR-040). **Knowledge base** (as Priya): withdraw a document and it disappears from answers at once; "Try a search" shows what the assistant would find.
10. **Close with the engineering:** permissions are enforced on the server for every endpoint (hidden buttons are not the security); database CHECKs and triggers protect money, stock and timelines; hundreds of automated backend and web tests, including one that plays this whole story (`tests/integration/test_demo_story.py`).

## 3. Honest limits to mention

* The data is synthetic and the business is fictional.
* Triage quality was measured on a small synthetic set written by the developer (ADR-033); the AI path has not been evaluated with a real key.
* Recommendations are rule-based scoring, not machine learning.
* The assistant's guards and the document search were measured on synthetic sets with known misses (AI_DESIGN §B); the knowledge documents are sample wording.
* Stock history: the seed's opening stock is dated when the seed ran, so it appears after the story's earlier movements in the stock history list.
