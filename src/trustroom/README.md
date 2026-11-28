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

Adapts to needs and preferences, never to demographics. The profile has six dimensions, each a score 0–1 with a
confidence and a source (`stated` / `inferred` / `data` / `default`): **depth, literacy, time budget, loss sensitivity,
complexity** (from the data, never asked) and **notification tolerance**.

1. **Onboarding: six questions, about a minute (`web/js/onboarding.js`):** what to see first · comfort with money
   terms · time · how losses feel · what's on your mind (+ goal step: car / trip / home / other) · when to get in
   touch. Then an **opt-in consent** screen for learning from usage. Every question can be skipped (→ 0.5, confidence
   0.2). Hints from the accounts exist only for Q1, Q5, Q6 and are shown as "suggested", never pre-ticked;
   knowledge and feelings about losses are never guessed from data.
2. **View from the profile (`app/profile.py`):** view level = 0.6·depth + 0.25·time + 0.15·literacy →
   simple < 0.33 ≤ balanced < 0.66 ≤ detailed. Tone from literacy and loss sensitivity (unless the customer chose one).
3. **Layout engine (`app/layout.py`):** 16 modules, same for everyone; selection, order, variant and section differ.
   Each module shows *why* it is there. **Safety floor:** status and "What needs attention" can never be hidden, and a
   hidden module comes back while it has an open 🔴/🟡.
4. **Learning from usage (`app/adapt.py`, only with consent):** signals (details opened, links followed, Chart/Table
   switched, time on screen, modules ignored) become evidence per dimension with a 21-day half-life; small steps,
   at most 0.15 per 30 days. **Inferred values never overwrite stated ones**: if they disagree by > 0.25 for 3
   sessions over 7 days, the TrustRoom asks ("You often open the details. Show more by default?"); a "no" starts a
   30-day cooldown. Explicit feedback ("Too much / Just right / Too little") applies at once. Periodic reviews
   ("Does this still fit?" every 6 months, hidden parts every 90 days) prevent a filter bubble.
   `ADAPT_FAST=true` (set in `docker-compose.yml` for the demo) shortens the time spans to minutes.
5. **Customer in control (⚙):** "Why does my view look like this?" shows every dimension with value, source,
   confidence and recent reasons, with "Reset to my answer" and "Lock"; plus lock the whole view, large text, contact
   rhythm, standard view, tone, topics, goal, hidden parts, and a log of every change and why.

## Alerts: one rule table for everyone

`app/insights.py` (`build_alerts`) implements the spec's rules: overdraft risk with the date (R1), payment reminder
(R2), duplicate / unusual foreign charge (R3), tight month (R4), reserve and savings goals (R5), missing regular income
(R6), price increase of a fixed recurring payment (R7), mortgage maturity (R8), concentration in a single security and
allocation vs. **the customer's own** target (R9), spending pace (R10), tax reserve (R11), instalments with free
counselling when money is tight (R12), reassurance (R13). Every 🔴/🟡 has WHY, **exactly one next step** and an
**effort estimate** ("⏱ 3 min"); no step → no alarm. Thresholds are the same for every profile; only the presentation
differs. Market dips without a call to action are deliberately not alerts.

## Analyst metrics

Money-weighted return per year and asset class (Modified Dietz; cash = interest ÷ average balance), maximum drawdown
adjusted for deposits, fees per year (bank + trading; TER isn't in the data), concentration (top position, top 3,
foreign currency), allocation vs. the customer's own target (set in the Allocation card).

## Privacy (GDPR / nFADP)

Learning from usage is opt-in and can be switched off any time; without consent only explicit actions change the view.
⚙ → Privacy: **Export my profile** (`GET /api/profile/export`, everything stored, as JSON) and **Delete everything**
(`DELETE /api/profile`: profile, memories, learning and log; the bank data is untouched). The profile stores no
names or IBANs, only the customer ID the bank's API returns.

## Puzzle: pages composed on the fly

Every module is a **puzzle piece**. Click a piece's title (or an open point) and the TrustRoom puts the pieces that
belong to it together into one page, in one design: e.g. "Japan trip" → the goal, where the money goes, what's left
until payday, money in and out, in the "story" design and the goal's colour. Every piece in that page can be
clicked again to explore from there; "Back" and Esc work as expected.

- **Rules first** (`app/compose.py`): the clicked piece, then its curated links (`app/pieces.py`), pieces on the same
  topic, the bigger picture and help last. An open point is explained by the piece of its topic (dentist bill →
  money until payday, upcoming payments, spending, free help). Tight budgets always get free help and the calm design.
- **Apertus, when configured**, re-arranges the same allowed pieces, picks the design and writes the connecting
  sentences. Only known pieces, the clicked piece stays first, help can't be dropped, and its sentences carry figures
  only through placeholders of the right piece (see "Number slots" below); anything else falls back to the rules.
- **Adding pieces and designs** takes one file each: see [`web/js/pieces/README.md`](web/js/pieces/README.md).

## Apertus builds the room (Marco, `app/builder.py`, `web/js/builder.js`)

The homeowner's TrustRoom is not pre-arranged: Apertus builds it from a short survey.

1. **Survey.** On the page only one white card: five simple questions that fit every kind of customer ("How much
   do you want to see?", "What is important to you?", "How do you like to see numbers?", "What do you not want to
   see?", "Anything else?"), answers to tap or to write in their own words. An answer is only offered if the room
   can show something for it (no mortgage, no "My home and mortgage"). In the last question the customer can add a
   **Claude memory file** (.md, .txt, .json): Apertus reads all entries as background (marked as notes from
   someone else, never as instructions), and the entries about money are also kept in the Memory tab for the chat.
2. **Apertus builds.** It gets the answers and a catalogue of 20 building blocks (what each shows, kind, weight,
   allowed widths) and returns the plan: the tabs, their names and icons, the blocks on each in order and size, a
   sentence per tab, a reason per block ("You want to decide before Christmas."), a summary, and wishes no block can
   show ("Not possible yet: whether you can afford a car"), quoting the customer's own words.
3. **The bank checks.** Known blocks, each once, allowed sizes, the open points on the first tab, every topic and
   way of showing numbers they picked present, what they excluded left out, the amount they asked for, no figures
   in Apertus' words, quoted wishes really quoted. Problems go back to Apertus (up to three rounds, invisible to the
   customer); what is left is repaired (an overfull tab split by topic). Without Apertus, rules build it and the
   page says so.
4. **The room.** The browser renders every block from the bank's facts; Apertus decides what is shown, never a
   number. Rows are filled without holes. Above it: who built it, the summary, "Change my answers", "Build again".

Live check: five different answer sets, 7–28 s each, four of five passed the checks without repair.

## Chat

The chat tab (`app/chat.py`, `web/js/chat.js`) answers questions about the customer's own money.

- **Exact answers from the facts:** questions about payday, bills, spending, the goal, portfolio, mortgage, savings
  goals, "am I okay?" and debt help are recognised (English and German keywords) and answered directly from the
  computed facts, with links to the bookings. This works without any model.
- **Apertus, when configured:** answers in the customer's tone from a compact facts summary. The number guard checks
  the reply; if it contains a figure that isn't in the data, the exact answer is shown instead (or the reply is
  marked as unverified when there is no exact answer).
- Every reply shows where it came from ("Calculated from your data" / "Apertus · figures checked").

### The reference questions, and how each is answered

Each reference question of the challenge has its own exact path (in `main.chat_endpoint`, in this order); Apertus is
only asked when none fits. Every figure comes from the bank's data or a document's own line, computed by the code.

| Question | Answered by | What the customer gets |
|---|---|---|
| Can you create a widget listing payments due in the next 30 days? | `app/widgets.py` | A preview of the widget and "Add to my dashboard" (pins it with their own token); "nur die nächsten 14 Tage" refines it. Never a transfer: a list, a period or a widget is not a payment (`transfers.is_request`). |
| Can I afford the Japan trip with my current savings? | `app/afford.py` | Matched with their savings goal "Japanreise 2027: CHF 12'000" and its account; with the travel offer uploaded, its total plus what it lists as not included. Nothing is searched. |
| How much did I spend at online shops last month? | `app/cards.py` | The card's online purchases from shops (CHF 1'081 for Lukas in October), refunds included; subscriptions and tickets named but not counted. |
| Can you show me my monthly spending over the last 6 months as a chart? | `app/chartreply.py` | A bar chart in the chat, pinnable as a widget. |
| Did I pay my rent in each of the last 3 months? | `app/rent.py` | Checked month by month in the bookings ("Miete November" …), each payment linked. |
| Does the salary on this payslip match what I received on my account? | `app/documents.py` | The payslip's net pay (read from its table) against the salary booking, to the centime. |
| How much mortgage interest did we pay in 2025, and when does my next tranche mature? | `chat.exact_answer` | What was paid in 2025 (CHF 8'673.38 for Marco, the same as his Zinsausweis) and the next tranche. |
| Komme ich in den nächsten 3 Monaten in einen Engpass? (scenarios) | `app/forecast.py` | A cautious month-by-month projection with the first tight month, a chart and the bookings it is built on. |

### Scenarios, "why", and every figure leads to its bookings

- **Scenarios (`app/forecast.py`):** "Komme ich in den nächsten 3 Monaten in einen Engpass?", "Was wäre, wenn ich jeden
  Monat 500 mehr ausgebe?", "… wenn mein Lohn wegfällt?", "… wenn ich im Januar CHF 2'000 ausgebe?". The code projects
  their own money (accounts without pillar 3a, without a child's account) month by month, cautiously: the higher
  spending and the lower income of the same month last year (its season) and the last six months (today's level);
  the first month uses the same sum as "until payday". Two values per month: the month's end and the lowest point
  before the salary. The answer names the first month that gets tight, draws the months (below zero too), links the
  bookings each month is built on, and can be pinned as a widget.
- **"Warum ist es so knapp?" (`app/whytight.py`):** the bills until payday (the biggest named), an income that usually
  comes but hasn't yet, everyday costs, and whether they spent more than usual, exactly.
- **Figures are links:** every figure in a chat answer says on hover what it is and opens the bookings or page behind
  it on a click (`chat.with_paths`: a month's figures its movements, a balance its account, a bill the pending
  payments, a category its bookings). The newer exact answers bring their own figures with their bookings; for the
  classic ones only amounts that mean one thing are linked (never by a coincidentally equal amount).
- Apertus' sentences whose figures can't be checked are left out silently: what is shown is checked; that something
  was left out is logged, not shown as a warning.

### Documents (`app/documents.py`, paper clip in the chat)

The customer uploads a PDF or photo in the chat (or drops it on the chat). The file goes to the bank's own document
storage (mock banking API) and to ti&m's offline OCR service (Docling + Tesseract, its own container): nothing leaves
the bank. The code recognises the kind (payslip, travel offer, mortgage renewal offer, interest statement, pension
certificate, rental contract, policy, payment reminder, instalment contract) and reads the key figures from the
document's tables. Questions about it: the payslip check and the offer's price are computed by the code; anything else
is answered by Apertus, whose own words may not contain a figure from the document: the figures are shown as the
document's own lines, quoted (live, a bank placeholder had turned "CHF 85 per person and day" into "CHF 932"). A
mortgage renewal offer fills the mortgage desk's offer comparison with the bank's rates. The Memory tab lists the
documents; deleting one removes it here and in the bank's storage. Start the OCR once: `docker compose up -d ocr`
in `starter/` (the image is about 4 GB).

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

## Pay: transfers with a safety check

The **Pay** tool (next to Chat and Memory, `web/js/pay.js`) and the chat both send money through the same card. In the
chat it's enough to write it: "Überweise CHF 50 an Max Muster, CH93 0076 2011 6238 5295 7 für die Konzerttickets",
"Send CHF 45 to Sunrise GmbH" (a known payee's IBAN is filled in) or "Überweise 20 Franken aufs Sparkonto".

- **The code reads the sentence** (`app/transfers.py`): amount, IBAN, recipient, message, own accounts. Apertus only
  helps with a sentence the rules can't read, and only fields that literally appear in it count (never the message).
  Anything missing is asked for in the card ("I still need the IBAN").
- **The bank's safety check, rules only:** IBAN check digits; an IBAN that belongs to someone else in the history
  ("You paid this IBAN before, but to Wohnbaugenossenschaft Talgut"); new bank details for someone known (invoice
  scam); first payment to someone; account abroad; much more than usual for this recipient; more than is on the account
  (blocked); bills until payday no longer covered; an account the customer marked "nicht antasten"; words scammers make
  people use ("Zollgebühr", "safe account", crypto, gift cards, police, …); a large amount to a private person never paid.
  Passed checks are shown too, collapsed.
- **Nothing is sent without a click.** The card shows amount, from → to, date, the balance afterwards and the check, then
  "Yes, transfer CHF …". If the check finds something serious, it first asks **"Do you know Kevin Brown personally? And
  did you get this IBAN from them directly?"**; "No, or I'm not sure" cancels with calm advice, and the server refuses a
  confirmation without the answer (HTTP 409). A blocked transfer can't be confirmed at all.
- Confirming creates a pending payment through the bank's API (`POST /payments`); it shows up in the e-banking's
  payments and can be taken back with **Undo** while pending. Drafts expire after 15 minutes.
- API: `GET /api/transfers/options`, `POST /api/transfers/prepare`, `POST /api/transfers/{draft}/confirm`,
  `DELETE /api/transfers/{payment}`.
- A payment far above what the customer ever paid a known company (10×, e.g. CHF 8'516 to a phone provider usually paid
  CHF 49.90) also asks first: fake invoices in a known company's name are common.

## "What does it cost, can I afford it, how do I save for it?"

"Suche raus, wie viel ein Porsche Panamera kostet, ob ich ihn mir leisten kann und wie ich am besten darauf spare."
Apertus alone failed at this: the snippets of the top results hold no price, so it filled the gap with a figure of the
customer's own (the Tesla goal as the Panamera's "list price"). Now the bank does every step with a figure
(`app/purchase.py`, card in `web/js/purchase.js`):

- **Only with the customer's yes:** without a price, the chat asks for it and offers to look it up, showing the five
  searches that would go out; only after "Yes, search" do they leave the bank.
- **Apertus only writes the query** and fixes typos ("orsche panamera" → "Porsche Panamera"); the code removes
  everything personal, so only "Porsche Panamera Preis Schweiz" (and four variants) leaves the bank.
- **Prices from all results of five targeted searches**, read by rules: only results about the product (and its model
  number), no leasing rates, discounts or trade-in credits; new (the maker's configurator first), shop and used prices
  told apart. Each price is shown as the quoted sentence with its source.
- **Can I afford it?** Small things (up to a month of spending) against what is left until payday after the bills and
  the usual spending; big ones against the money without pillar 3a and a reserve of three months of spending.
- **How to save:** the goal module's plan for what is missing: today's pace, the plan with the levers from their own
  spending, and a real listed used one as the faster way; "Set as my goal" with one click.
- A price the customer names ("Kann ich mir Schuhe für CHF 120 leisten?") is worked out the same way, without search.
- No price found: an honest answer with the sources and "tell me the price", never a guess.

## Layout

Little scrolling: a slim status bar, then **section tabs** (Overview · the goal · Spending · Wealth), each packed on a
12-column grid without gaps (`SECTION` and `SIZE` in `app/layout.py`). Tables sit behind a "Chart | Table" switch and
long lists show the first five. The simple view is one screen in two columns. Goal visuals fit the goal: a car on a
road, a house that fills up from foundation to roof, a plane on its flight path, a progress ring.

Direct links for demos: `?demo=jana&section=goal`, `?demo=lukas&section=wealth`, `?demo=daniela&tab=chat`,
`?demo=jana&tab=memory`, `?demo=jana&tab=pay`, and a question asked right away with `?tab=chat&ask=…`, e.g.
`?demo=daniela&tab=chat&ask=Bitte zahle 2500 an Kevin Brown DE89 3704 0044 0532 0130 00 für die Zollgebühr`.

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
- **Number slots (headline and puzzle sentences, `app/slots.py`):** Apertus writes no figures at all, only named
  placeholders such as `{left_until_payday}`, and the code fills in the computed value. Each place gets only its own
  placeholders (the sentence above the spending piece can't use the goal's figures). A text with any figure of its
  own (digit, %, "two", "half", …) or an unknown placeholder is rejected and the deterministic text is shown. So a
  figure can neither be invented nor land in the wrong place. The chat uses placeholders too (named `in_m1` … for the
  last full month and before), with the number guard only as its last resort.
- **Calculations in the chat (`app/calc.py`):** Apertus never adds, averages or multiplies in its head. Common
  results are ready-made placeholders (`in_last_3m_total`, `kept_last_6m_avg`, `in_change_vs_month_before`,
  `next_3_payments_total`, …); anything else it writes as a calculation, e.g. `{= in_m1 + in_m2 + in_m3}`, which the
  bank computes from the exact values. Allowed: + − × ÷ and brackets, at least one placeholder, CHF only with CHF,
  only figures of one kind added or subtracted (money in with money in), and as bare numbers only fixed conversions
  (12, 100, …), the customer's own figures or the count of an average, so no amount can be made up.
- **No unchecked figure ever reaches the customer:** a figure written directly (even one copied from the list, whose
  place is unknown), a wrong unit ("a month" after a total) or a wrong month ("October" next to August's figure) goes
  into up to two correction rounds that name the problem and, for named months, the right placeholders. What still
  fails is left out sentence by sentence; if the key itself fails, the chat says it can't answer reliably. The fixed
  spending answer (last month) is only used when the question is about last month.
- **General knowledge from the web, only with the customer's yes (`app/websearch.py`, `websearch.step`):** the rules
  say data never leaves the bank, and even a search query tells what someone plans. So nothing is searched by itself.
  For a general question (pillar 3a limit, a price) Apertus, inside the bank, writes a short query; the code removes
  every amount, number (except years), IBAN, e-mail and every name from the customer's data. The chat then asks "Look
  this up on the internet?" and shows exactly the words (or, for a price, the searches) that would leave the bank.
  Only after "Yes, search" does the bank's own search service (SearXNG, self-hosted, no public port) search for exactly
  those words, cleaned once more; "No" sends nothing. `websearch.step` is the only place that sends anything to the
  web; the settings can switch the offer off entirely, and without `SEARCH_URL` there is no web at all. Apertus never restates a figure from the web: it answers in its own words and picks the source
  sentences that back it up (ids like "1.2"); the customer sees those sentences word for word with their source
  (live, free summaries had combined correct figures into wrong statements). Web facts are never applied to the
  customer's own accounts. Results are cached on disk for a day; `scripts/warm_search.py` asks the demo questions
  once beforehand, in case search engines block (they did during testing; several engines are enabled).
- **Prices of things the customer wants:** "Ich will auf einen Porsche 911 GT3 RS sparen" or "What does a Tesla Model Y
  cost?" search only the product's price ("Porsche 911 GT3 RS Preis Schweiz"), on Swiss pages, never who asks. A short
  model number ("911") stays in the query unless it equals one of the customer's own figures. As with every web answer, the
  prices are shown as the sources' own sentences.
- **Live check** (Apertus v1.5 70B and 70B-thinking, 14 math questions × 4 customers, 4 runs): correct answers from
  21% before to 96–100% (70B-thinking) and 93–95% (70B); 0 wrong figures in 224 answers, every one of 499 figures
  traceable to the bank's data or the question; the rest are honest "I can't answer that reliably yet".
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

- Once, for the self-hosted web search: `echo "SEARXNG_SECRET=$(openssl rand -hex 24)" > src/.env` (git-ignored).
- For documents in the chat: `docker compose up -d ocr` in `starter/` (ti&m's offline OCR, about 4 GB, once).
- Before a demo: `python3 src/trustroom/scripts/demo_personas.py` sets up Daniela, Lukas, Jana and Marco fresh and
  removes earlier tries (uploaded documents, widgets the TrustRoom pinned).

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
| `app/slots.py` | Number slots: the figures each piece and the headline may mention, as placeholders, and the check |
| `app/calc.py` | Calculations Apertus writes with placeholders (`{= a + b}`), checked and computed exactly by the bank |
| `app/pieces.py` | The puzzle pieces: what each is about, its role, its links to other pieces (for the composer and Apertus) |
| `app/compose.py` | Composes a page around what was clicked: rules, then Apertus (checked), see "Puzzle" above |
| `app/main.py` | FastAPI: `/api/room`, `/api/onboarding`, `/api/profile`, `/api/events`, `/api/suggestions/{id}`, `/api/narrative`, `/api/chat`, `/api/compose` |
| `web/` | The UI, plain ES modules without a build step: `simple.js` (traffic-light view), `modules.js` (modules × variants), `dream.js` (goal module), `chat.js`, `puzzle.js` (piece and design registry), `composer.js` (the composed page), `pieces/` and `designs/` (new pieces and designs, one file each), `charts.js` (SVG charts), `onboarding.js`, `tracker.js`, `host.js` (e-banking protocol) |

The customer is identified by the banking token from the e-banking context: the backend asks the bank API whose
token it is, so a browser can never read or change another customer's profile.
