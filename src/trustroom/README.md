# Adaptive TrustRoom

A TrustRoom that arranges itself around the customer. A few questions at the start, then a fully personal view,
and it keeps adapting to how the customer actually uses it. Next to it, a **chat** tab for quick questions.

## The three demo scenarios

| Daniela Rüegg, single mother, tight budget | Jana Widmer, "in the middle", saving for a sports car | Lukas Meier, investor who enjoys data |
|---|---|---|
| **Simple view**, no boxes: a traffic light that says at a glance whether there is active stress ("You're doing fine" / "A few things worth noting" / "This needs your attention now"), then only what to do, in plain words with one button each (dentist bill at the 2nd reminder, child support missing), money left until payday, what's fine, free budget/debt counselling | **Balanced view** built around her own goal: a car-themed goal module with a progress road (the car sits at her 12%), a plan from her own spending with levers she can tick on and off (e.g. 40% less shopping = +CHF 206 a month), "at current pace" vs. "with your plan" (Feb 2040 → May 2031), what her target date would need, projection chart and milestones | **Detailed view**: assets over 36 months stacked by asset class, year-by-year progression, portfolio vs. paid in, allocation, 12-month category breakdown with tables |

Marco (homeowner, mortgage renewal in 4 months) gets a balanced view with the mortgage timeline.

There is no manual Simple/Balanced/Detailed switch: each customer gets their own view. A **Standard view** button in
the corner shows the same balanced view every customer would get, as a fallback if the personalisation got it wrong.

## How it adapts

1. **Onboarding (< 1 min):** how much detail, which topics, a goal step when "Saving for something special" is picked
   (car / trip / home / other, name, amount, optional date, the account it's saved on), tone, plus an optional
   free-text note. Answers the accounts suggest are preselected and labelled "suggested from your accounts"
   (a portfolio suggests the detailed view, a tight budget the calm one).
2. **Layout engine (`app/layout.py`):** the same 15 modules for everyone (incl. the goal module); what changes is the
   selection, order and variant (simple / balanced / detailed). Each module shows *why* it is there.
3. **Learning from usage (`app/adapt.py`, `web/js/tracker.js`):** time on screen, opened details, followed links,
   pinned and hidden modules. Used modules move up ("Moved up: you look at this often"). Bigger changes are
   only **suggested**, never done silently:
   - opened the details 3× in the simple view → "Shall I show a bit more by default?"
   - modules shown but unused for 3 sessions → "Hide them for a calmer view?"
   - often checks something outside their topics → "Add this topic?"
4. **Customer in control:** tone, topics and goal can be changed anytime; "What your TrustRoom learned" lists every
   change with its reason; usage learning can be reset; the questions can be answered again.

## Puzzle: pages composed on the fly

Every module is a **puzzle piece**. Click a piece's title (or an open point) and the TrustRoom puts the pieces that
belong to it together into one page, in one design: e.g. "Japan trip" → the goal, where the money goes, what's left
until payday, money in and out, in the "story" design and the goal's colour. Every piece in that page can be
clicked again to explore from there; "Back" and Esc work as expected.

- **Rules first** (`app/compose.py`): the clicked piece, then its curated links (`app/pieces.py`), pieces on the same
  topic, the bigger picture and help last. An open point is explained by the piece of its topic (dentist bill →
  money until payday, upcoming payments, spending, free help). Tight budgets always get free help and the calm design.
- **Apertus, when configured**, re-arranges the same allowed pieces, picks the design and writes the connecting
  sentences. Only known pieces, the clicked piece stays first, help can't be dropped, and every number must be in the
  customer's data; anything else falls back to the rules.
- **Adding pieces and designs** takes one file each: see [`web/js/pieces/README.md`](web/js/pieces/README.md).

## Chat

The chat tab (`app/chat.py`, `web/js/chat.js`) answers questions about the customer's own money.

- **Exact answers from the facts:** questions about payday, bills, spending, the goal, portfolio, mortgage, savings
  goals, "am I okay?" and debt help are recognised (English and German keywords) and answered directly from the
  computed facts, with links to the bookings. This works without any model.
- **Apertus, when configured:** answers in the customer's tone from a compact facts summary. The number guard checks
  the reply; if it contains a figure that isn't in the data, the exact answer is shown instead (or the reply is
  marked as unverified when there is no exact answer).
- Every reply shows where it came from ("Calculated from your data" / "Apertus · figures checked").

## Memory

The Memory tab (`app/memory.py`, `web/js/memory.js`) shows everything the TrustRoom remembers about the customer,
as plain sentences they can read, edit, delete and add to:

- **From your accounts:** derived from the data (salary day, rent, regular income, biggest everyday costs, savings
  goals, portfolio, mortgage, family), each with a "show source" link to the bookings or page.
- **From you / learned:** what the customer said in the questions (view, tone, topics, goal, free-text note) and what
  the TrustRoom learned from usage.
- **Imported:** memories from another AI assistant (ChatGPT, Claude, Gemini, …): paste the text or upload a `.txt`,
  `.md` or `.json` export. The TrustRoom shows every memory first; money-related ones are preselected, and only what
  the customer ticks is stored.
- Edits and deletions of derived memories are kept as overrides and can be restored. Memories give the chat (Apertus)
  background; the numbers in the TrustRoom always come from the accounts, never from a memory.
- API: `GET/POST /api/memories`, `PATCH/DELETE /api/memories/{id}`, `POST /api/memories/restore`,
  `POST /api/memories/import/preview`, `POST /api/memories/import`.

## Layout

Little scrolling: a slim status bar, then **section tabs** (Overview · the goal · Spending · Wealth), each packed on a
12-column grid without gaps (`SECTION` and `SIZE` in `app/layout.py`). Tables sit behind a "Chart | Table" switch and
long lists show the first five. The simple view is one screen in two columns. Goal visuals fit the goal: a car on a
road, a house that fills up from foundation to roof, a plane on its flight path, a progress ring.

Direct links for demos: `?demo=jana&section=goal`, `?demo=lukas&section=wealth`, `?demo=daniela&tab=chat`,
`?demo=jana&tab=memory`.

## Reliability and traceability

- **Every number is computed deterministically** in `app/insights.py` from the banking API (bookings, accounts,
  upcoming payments, portfolio, loans). Categorisation is rule-based and reproducible.
- **The goal plan** (`plan_goal`): what's left over = average monthly income − spending of the last 12 months,
  minus pillar 3a payments (locked money). Levers = realistic cuts in everyday categories only (eating out −30%,
  shopping −40%, leisure −25%, subscriptions −20%, from the last 3 months; at least CHF 20 a month), each linked to
  its bookings. Fixed costs are never levers.
- **Every figure links to its source:** "Show the bookings" deep links (`/movements?ids=…`, month filters,
  `/payments`, `/loans/…`) open exactly the bookings behind a number in the e-banking.
- **Apertus only writes words:** the headline in the customer's tone, chat replies and the interpretation of the
  free-text note, always behind the number guard. Without `LLM_*` configured, everything works with deterministic text.
- **Ethics built in:** tight budgets see free counselling (Budgetberatung Schweiz, Schuldenberatung Schweiz), never
  offers of credit; portfolio and goal modules say they're not advice.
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
- Demo of the sports car: log in as `jana`, pick "Saving for something special", then "A car", e.g. "Sports car",
  CHF 40'000, saved on Sparkonto.
- Optional Apertus: `cp trustroom/.env.example trustroom/.env`, set `LLM_API_KEY`, then `docker compose up -d`.
- Tests: `docker compose run --rm trustroom python -m unittest discover -s tests -v`
- Start a customer over: in the TrustRoom ⚙ → "Answer the questions again", or delete the `trustroom-data` volume.

## Files

| Path | What |
|---|---|
| `app/insights.py` | All facts: cash flow, categories, money left until payday, goals, asset history, yearly progression, portfolio, mortgage, alerts, and the plan for the customer's own goal (`plan_goal`) |
| `app/layout.py` | Module registry and layout engine (selection, order, variant, reasons) |
| `app/adapt.py` | Learning from usage events, suggestions, applying accepted suggestions |
| `app/profile.py` | Profile model and storage (JSON per customer in `DATA_DIR`, inside the bank), goal validation, the standard view |
| `app/chat.py` | Chat: intent detection, exact answers from the facts, Apertus with number guard |
| `app/memory.py` | Memories: derived from data and profile, the customer's edits, own and imported memories, import parsing |
| `app/llm.py` | Apertus: headline and free-text interpretation, number guard, fallbacks |
| `app/pieces.py` | The puzzle pieces: what each is about, its role, its links to other pieces (for the composer and Apertus) |
| `app/compose.py` | Composes a page around what was clicked: rules, then Apertus (checked), see "Puzzle" above |
| `app/main.py` | FastAPI: `/api/room`, `/api/onboarding`, `/api/profile`, `/api/events`, `/api/suggestions/{id}`, `/api/narrative`, `/api/chat`, `/api/compose` |
| `web/` | The UI, plain ES modules without a build step: `simple.js` (traffic-light view), `modules.js` (modules × variants), `dream.js` (goal module), `chat.js`, `puzzle.js` (piece and design registry), `composer.js` (the composed page), `pieces/` and `designs/` (new pieces and designs, one file each), `charts.js` (SVG charts), `onboarding.js`, `tracker.js`, `host.js` (e-banking protocol) |

The customer is identified by the banking token from the e-banking context: the backend asks the bank API whose
token it is, so a browser can never read or change another customer's profile.
