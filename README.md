# TrustRoom: your own AI space in e-banking

**Hack Apertus Zurich 2026 · Challenge partner ti&m · Built on Apertus v1.5 70B**

People already ask ChatGPT, Claude and Gemini about their money, and upload their bank data to do it. The TrustRoom
gives them the same freedom inside their bank: a personal AI space, powered by the Swiss open model Apertus, that
**shapes itself around each customer**, answers questions about their own money with **figures the bank computed**,
and **never lets data leave the bank** without the customer's yes.

[Technical report](technical_report.md) ([PDF](TrustRoom_Report.pdf)) · [Pitch deck](docs/pitch-deck/) ([PDF](docs/pitch-deck/TrustRoom_Pitch_Deck.pdf)) · [Challenge](challenge_description.md) ·
[Detailed feature guide](src/trustroom/README.md) · Demo video: _link follows_

---

## Four customers, four different rooms

There is no single thing people want from an AI, so there is no single TrustRoom. Each customer answers a minute of
questions; the room picks its modules, their order and their level of detail, and keeps adapting (only with consent)
to how it is used.

| Daniela, single parent on a tight budget | Jana, saving for a car |
|---|---|
| ![Daniela's calm view: one thing to do today, money left until payday](docs/images/room-daniela.png) | ![Jana's goal view: progress road, a plan from her own spending, projection](docs/images/room-jana.png) |
| **Calm view.** One thing needs her today, in plain words with one button. Money left until payday. Free budget counselling, never a credit offer. | **Built around her goal.** A plan from her own spending with levers she can tick ("40% less shopping = +CHF 206 a month") and the date she gets there. |

| Lukas, investor who loves data | The chat, for any question |
|---|---|
| ![Lukas's detailed view: asset classes over 36 months, returns, costs](docs/images/room-lukas.png) | ![Chat answer to "Can I afford the Japan trip?" with linked figures](docs/images/room-chat.png) |
| **Detailed view.** Assets over time, money-weighted returns, costs, largest dip, every table sortable. | **Exact answers.** "Can I afford the Japan trip?" Yes: CHF 37'566 saved for CHF 12'000. Every figure links to its bookings. |

Marco, the homeowner, gets a room that **Apertus designs** from a five-question survey: it picks the tabs and building
blocks and explains each choice; the bank checks the plan before it is shown.

## Why customers can trust it

- **Apertus writes the words, the bank does the maths.** Apertus never types a figure. It writes placeholders such as
  `{left_until_payday}` or calculations such as `{= in_m1 + in_m2}`, and the code fills in the exact value. A reply
  with a figure of its own is corrected or left out; it never reaches the customer.
- **Every figure is traceable.** Hover a number to see what it is; click it to open the bookings behind it.
- **Nothing leaves the bank without a yes.** For general knowledge (the pillar 3a limit, a car's price) the TrustRoom
  shows the exact search words that would go out, stripped of anything personal, and waits. Search runs on the bank's
  own self-hosted SearXNG.
- **The customer stays in control.** "Why does my view look like this?" shows every setting with its source; the
  Memory tab lists everything the room remembers (editable, deletable, importable from ChatGPT or Claude); export or
  delete everything in one click. Learning from usage is opt-in.
- **Responsible by design.** Tight budgets get free counselling services, never credit offers; investment modules say
  they are not advice. Transfers are drafts with a fraud check (wrong IBAN, scam words, unusual amounts), and nothing
  is sent without a click.

## The reference questions

Every reference question from the challenge has its own exact path, computed from the customer's data and linked to
the bookings. Apertus handles everything else, behind the same number checks.

| Question | What the customer gets |
|---|---|
| How much did I spend at online shops last month? | The card's online purchases, refunds included, each linked |
| Did I pay my rent in each of the last 3 months? | A month-by-month check with the payment for each month |
| Show me my monthly spending over the last 6 months as a chart | A chart in the chat, pinnable to the e-banking dashboard |
| Create a widget listing payments due in the next 30 days | A widget preview, refinable ("only the next 14 days"), then "Add to my dashboard" |
| Does the salary on this payslip match what I received? | Net pay read from the uploaded payslip vs. the salary booking, to the centime |
| Can I afford the Japan trip with my current savings? | Matched to the savings goal and its account; with a travel offer uploaded, its exact price |
| How much mortgage interest did we pay in 2025, and when does my next tranche mature? | The interest paid (matches the bank's interest statement) and the next maturity |

Plus scenarios ("Am I heading for a shortfall in the next 3 months?", "What if I spend 500 more a month?"), document
questions for all 13 sample documents, and transfers in plain language.

## How it works

```mermaid
flowchart TB
    subgraph bank["Inside the bank (on-premises)"]
        eb["ti&m e-banking<br/>(mock)"] -- iframe + token --> ui["TrustRoom UI<br/>plain JS, no CDN"]
        ui --> api["TrustRoom backend<br/>FastAPI"]
        api -- customer's data --> bapi["Banking API<br/>(mock)"]
        api -- uploaded documents --> ocr["OCR<br/>Docling + Tesseract"]
        api -- "placeholders, plans, words" --> apertus["Apertus v1.5 70B<br/>CSCS via Keera gateway"]
        api -- "query, only after the customer's yes" --> searx["SearXNG<br/>self-hosted search"]
    end
    searx -. "the shown words only" .-> web(("Web"))
```

- **Deterministic core:** every figure, category, forecast and check is computed in Python from the banking API.
- **Apertus for language and judgement:** headlines in the customer's tone, chat answers through placeholders, the
  plan for Marco's room, arranging pages, writing search queries. Each output is validated before it is shown, and
  every feature still works without a model (deterministic fallbacks).
- **Context restriction:** the backend asks the bank's API whose token it is, so one customer can never read another
  customer's data; Apertus only ever sees that customer's facts.

The [technical report](technical_report.md) covers the architecture, guardrails, data flow and every model used.

### What is real and what is mocked

| Real (built by us, runs as shown) | Mocked or provided |
|---|---|
| The TrustRoom backend and UI: personalised rooms, chat, documents, memory, transfers, guardrails | The e-banking, banking API and customer data: ti&m's mock, with four fictitious customers |
| Live calls to Apertus v1.5 70B on CSCS | Payments: created as pending proposals in the mock bank, never executed |
| OCR of uploaded documents (ti&m's offline Docling + Tesseract service) | Today's date: fixed at 27 Nov 2026 in the mock bank |
| Self-hosted web search (SearXNG), only after the customer's yes | Learning from usage: sped up from weeks to minutes for the demo (`ADAPT_FAST`) |

## Run it

You need Docker with Compose (8 GB memory for the OCR service) and, for Apertus, a Keera gateway key. Without a
key everything runs on deterministic text.

```bash
# 1. The ti&m starter stack (mock e-banking, banking API, OCR), with the e-banking pointing at the TrustRoom
cd starter
TRUSTROOM_URL=http://localhost:3000 docker compose up -d --build banking-api banking-frontend ocr

# 2. Configuration (from the repository root)
cd ..
echo "SEARXNG_SECRET=$(openssl rand -hex 24)" > src/.env      # secret for the self-hosted search
cp src/trustroom/.env.example src/trustroom/.env              # then put your key into LLM_API_KEY

# 3. The TrustRoom and its search service
cd src && docker compose up -d --build
```

- **In the e-banking:** http://localhost:8090, log in as `daniela` / `daniela2026` (or `lukas`, `jana`, `marco`, each
  with `…2026`), then click the TrustRoom icon.
- **Directly:** http://localhost:3000/?demo=daniela (or `jana`, `lukas`, `marco`).
- **Tests:** `docker compose run --rm trustroom python -m unittest discover -s tests` (303 tests).
- **Fresh demo state:** `python3 src/trustroom/scripts/demo_personas.py`.

Model settings come from `LLM_NAME`, `LLM_BASE_URL` and `LLM_API_KEY`, as the template requires.

## Repository

| Path | What it is |
|---|---|
| [`src/trustroom/`](src/trustroom/) | The TrustRoom: FastAPI backend (`app/`), UI (`web/`), tests, and the [feature guide](src/trustroom/README.md) |
| [`src/docker-compose.yml`](src/docker-compose.yml) | TrustRoom + self-hosted SearXNG, joined to the starter's network |
| [`starter/`](starter/) | ti&m's starter kit: mock e-banking, banking API, OCR service, demo data |
| [`technical_report.md`](technical_report.md), [`TrustRoom_Report.pdf`](TrustRoom_Report.pdf) | Architecture, data flow, guardrails, models, limitations |
| [`docs/pitch-deck/`](docs/pitch-deck/) | The pitch deck: web page (`index.html`) and 10-slide PDF |
| [`challenge_description.md`](challenge_description.md) | The challenge as set by ti&m |

## Templates and AI tools we used

- **Template:** the [Hack Apertus Zurich template](https://github.com/HackApertus/zurich-ti8m) (repository layout,
  `LICENSE`, `technical_report.md`) and **ti&m's starter kit** in `starter/` (mock e-banking, banking API, OCR, demo
  data). The TrustRoom in `src/` was written during the hackathon.
- **AI tools:** **Claude Code** (Anthropic's Claude) as a coding assistant during development, and Claude for drafting
  the pitch deck. At runtime the TrustRoom uses **only Apertus** and open-source components; no closed model or
  proprietary AI API.

## Team

Built in 24 hours at Hack Apertus Zurich by Luis ([@luliebenstein-dev](https://github.com/luliebenstein-dev)),
Lorenz ([@LorenzLieb](https://github.com/LorenzLieb)) and Moritz ([@MoritzBerner](https://github.com/MoritzBerner)).

## License

Apache-2.0, see [LICENSE](LICENSE). All Hack Apertus projects are open source
([Terms & Conditions](https://hackapertus.ch/terms-and-conditions)). The starter kit and demo data in `starter/` are
ti&m's; all customers in it are fictitious.
