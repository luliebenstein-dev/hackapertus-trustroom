# Adaptive TrustRoom

A TrustRoom that arranges itself around the customer. A few questions at the start, then a fully personal view,
and it keeps adapting to how the customer actually uses it.

| Daniela (single parent, tight budget) | Marco (homeowner) | Lukas (investor, data lover) |
|---|---|---|
| **Simple view**: one big status ("Something needs your attention"), plain-language action cards with one button each, money left until payday, next bills, free budget/debt counselling | **Balanced view**: key figures, mortgage tranches on a timeline with the renewal in 4 months, savings goal, upcoming payments | **Detailed view**: assets over 36 months stacked by asset class, year-by-year progression, portfolio vs. paid in, allocation, 12-month category breakdown with tables |

## How it adapts

1. **Onboarding (4 steps, < 1 min):** how much detail, which topics, which tone, plus an optional free-text note.
   Answers the accounts suggest are preselected and labelled "suggested from your accounts"
   (e.g. a portfolio suggests the detailed view, a tight budget suggests the calm one).
2. **Layout engine (`app/layout.py`):** the same 14 modules for everyone; what changes is the selection, order and
   variant (simple / balanced / detailed). Each module shows *why* it is there ("You said: my investments").
3. **Learning from usage (`app/adapt.py`, `web/js/tracker.js`):** time on screen, opened details, followed links,
   pinned and hidden modules. Used modules move up ("Moved up: you look at this often"). Bigger changes are
   only **suggested**, never done silently:
   - opened the details 3× in the simple view → "Shall I show a bit more by default?"
   - modules shown but unused for 3 sessions → "Hide them for a calmer view?"
   - often checks something outside their topics → "Add this topic?"
4. **Customer in control:** detail level, tone and topics can be changed anytime; "What your TrustRoom learned"
   lists every change with its reason; usage learning can be reset.

## Reliability and traceability

- **Every number is computed deterministically** in `app/insights.py` from the banking API (bookings, accounts,
  upcoming payments, portfolio, loans). Categorisation is rule-based and reproducible.
- **Every figure links to its source:** "Show the bookings" deep links (`/movements?ids=…`, month filters,
  `/payments`, `/loans/…`) open exactly the bookings behind a number in the e-banking.
- **Apertus only writes words:** the headline in the customer's tone and the interpretation of the free-text note.
  A guard rejects any model text containing a number that isn't in the facts it was given (fallback: template text).
  Without `LLM_*` configured, everything works with deterministic text.
- **Ethics built in:** the simple view for tight budgets shows free counselling (Budgetberatung Schweiz,
  Schuldenberatung Schweiz), never offers credit; the portfolio module says it's not investment advice.
- Any module can be **pinned to the e-banking dashboard** as a declarative widget (`POST /dashboards/{id}/widgets`).

## Alerts it finds in the demo data

| Customer | Status | Examples |
|---|---|---|
| Daniela | urgent | Dentist bill CHF 440 at the 2nd reminder, due Mon 30 Nov · CHF 125 left for 28 days · child support of CHF 1'050 not received this month · emergency fund at CHF 284 of 3'000 |
| Jana | attention | Spent CHF 822 more than usual by this day · emergency fund 49%, reached ~Aug 2028 at current pace |
| Marco | attention | Mortgage tranche (CHF 350'000) matures 31 Mar 2027 · SARON tranche in 16 months |
| Lukas | good | Japan trip goal covered · Privatkonto may run ~CHF 278 short, savings cover it (with a prefilled transfer link) |

## Run

```bash
# 1. The starter stack, with the e-banking pointing at us (from starter/)
TRUSTROOM_URL=http://localhost:3000 docker compose up -d --build banking-api banking-frontend mcp-server
# 2. The TrustRoom (from src/)
docker compose up -d --build
```

- In the e-banking: http://localhost:8090, log in (e.g. `daniela` / `daniela2026`), click the TrustRoom icon or the
  TrustRoom entry in the sidebar.
- Directly: http://localhost:3000/?demo=daniela (also `lukas`, `jana`, `marco`), or http://localhost:3000 to pick.
- Optional Apertus: `cp trustroom/.env.example trustroom/.env`, set `LLM_API_KEY`, then `docker compose up -d`.
- Tests: `docker compose run --rm trustroom python -m unittest discover -s tests -v`
- Start a customer over: in the TrustRoom ⚙ → "Answer the questions again", or delete the `trustroom-data` volume.

## Files

| Path | What |
|---|---|
| `app/insights.py` | All facts: cash flow, categories, money left until payday, goals, asset history, yearly progression, portfolio, mortgage, alerts |
| `app/layout.py` | Module registry and layout engine (selection, order, variant, reasons) |
| `app/adapt.py` | Learning from usage events, suggestions, applying accepted suggestions |
| `app/profile.py` | Profile model and storage (JSON per customer in `DATA_DIR`, inside the bank) |
| `app/llm.py` | Apertus: headline and free-text interpretation, with number guard and fallbacks |
| `app/main.py` | FastAPI: `/api/room`, `/api/onboarding`, `/api/profile`, `/api/events`, `/api/suggestions/{id}`, `/api/narrative` |
| `web/` | The UI, plain ES modules without a build step: `modules.js` (the 14 modules × 3 variants), `charts.js` (SVG charts), `onboarding.js`, `tracker.js`, `host.js` (e-banking protocol) |

The customer is identified by the banking token from the e-banking context: the backend asks the bank API whose
token it is, so a browser can never read or change another customer's profile.
