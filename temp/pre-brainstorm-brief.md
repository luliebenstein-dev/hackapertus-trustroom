# TrustRoom: Pre-Brainstorm Brief

Nov 27, 2026 · Live version: https://claude.ai/artifact/CAM1iA5d4SKVi9sC5Dn5Sc

## The challenge

Build the **TrustRoom**: a protected AI space inside e-banking where customers use Apertus to create their own analyses, charts, reports and dashboard widgets by text or voice. Hack Apertus Zurich, 27–28 Nov 2026, set by ti&m.

- **Problem:** customers upload bank data to ChatGPT or Claude because the bank's own assistants only answer what the bank predefined. The data leaves the bank.
- **Idea:** the customer decides what the AI does, not the bank. Motto: "Here is your AI space – use it and sharpen it to your needs."
- **Focus:** not banking quality, but that the AI *reliably delivers the requested output* (a number, a yes/no, a chart, a widget) from the customer's own data, and can be refined in follow-up messages.

Example uses from the brief: explain an uploaded payslip or rental contract and cross-check it with bookings; spending per category over months; "Can I afford a higher rent?"; an optional advisor avatar.

## The system

The starter kit gives us everything except the TrustRoom itself. We build a separate web app that the e-banking loads in an iframe, plus its backend.

```
 Browser
 ┌───────────────────────────────────────────────────────────┐
 │  Mock e-banking :8090   ◄── postMessage ──►  TrustRoom UI  │   (* = ours)
 │  pages, dashboard,         (context, token,  iframe: panel │
 │  widgets                    navigate)        + full page * │
 └────────┬──────────────────────────────────────────┬───────┘
          │ REST + token                             │ our API
          ▼                                          ▼
 ┌───────────────────┐   REST + token   ┌──────────────────────────┐ ──► Apertus v1.5 (Keera / CSCS)
 │ Banking API :8000 │ ◄─────────────── │ TrustRoom backend *       │ ──► MCP server :8001 (our tools)
 │ same data for UI  │                  │ in src/, holds API key    │ ──► OCR service :8002 (PDF → MD)
 └───────────────────┘                  └──────────────────────────┘
```

The e-banking and our AI read the same bank API, which is what makes our figures traceable. The e-banking passes our app the page the customer is on and their access token. Our app can ask it to open a page (e.g. the bookings behind an answer) or to reload the dashboard.

**Where we plug in:**

- **Side panel:** opened from the header icon, over any page.
- **`/trustroom` page:** full screen, room for chat plus results.
- **Custom dashboard widgets:** saved through the API in two formats: `declarative` (kpi, chart, list specs) or `html`.
- **Deep links:** send the customer to the exact bookings or page behind an answer.

**Also provided:** an example TrustRoom (Python, calls Apertus with tools), an example MCP server, and demo data that resets with `POST /api/admin/reset`.

```bash
cd starter
docker compose up --build banking-api banking-frontend mcp-server
# http://localhost:8090  → log in as lukas / lukas2026
# our app on :3000 → TRUSTROOM_URL=http://localhost:3000 docker compose up
```

## The data

Four fictional customers, all synthetic, served by the mock API. Amounts are in CHF and booking texts and documents are in German.

| Login | Customer | Situation | Sample documents |
| --- | --- | --- | --- |
| `lukas` / `lukas2026` | Lukas Meier, 38, Zürich | Well-off planner | Payslip, Japan trip offer, insurance policy, pension certificate |
| `jana` / `jana2026` | Jana Widmer, 26, Bern | Career starter after university | Payslip, rental contract, pension certificate |
| `daniela` / `daniela2026` | Daniela Rüegg, 34, Winterthur | Single parent, tight budget | Payslip, dentist payment reminder, instalment contract |
| `marco` / `marco2026` | Marco Baumann, 46, Wädenswil | Homeowner, mortgage renewal coming | Mortgage contract, renewal offer, interest statement |

Per customer: accounts, 36 months of bookings, card transactions, payments, payees, standing orders, upcoming payments, loans, portfolio and FX rates. Transactions are **not categorised**, so categorising them with Apertus is part of the job.

Reference questions to test against:

- How much did I spend at online shops last month?
- Did I pay my rent in each of the last 3 months?
- Show my monthly spending over the last 6 months as a chart.
- Create a widget listing payments due in the next 30 days.
- Does the salary on this payslip match what I received?
- Can I afford the Japan trip with my current savings?
- How much mortgage interest did we pay in 2025, and when does my next tranche mature?

## Rules and constraints

All reasoning, analysis and generation at runtime must be done by Apertus v1.5, with no closed models or proprietary AI APIs.

- **Models:** `apertus-v1-5-8b` or `apertus-v1-5-70b` via the Keera gateway (`https://gateway.keera.ch/api/v1`, OpenAI-compatible). The `-thinking` variants can't call tools.
- **Env vars:** `LLM_NAME`, `LLM_BASE_URL`, `LLM_API_KEY`. Keep the key on the backend, never in the browser.
- **Other components:** only self-hosted open-weights ones, e.g. speech-to-text, text-to-speech, embeddings, a vector store. No ElevenLabs.
- **Architecture:** must be deployable on-premise, air-gapped, or in a sovereign Swiss cloud. The Apertus cluster counts as "inside the bank".
- **Fixed parts:** the bank API and the e-banking frontend stay as they are. Plug in through the panel, the page, widgets and deep links. Anything extra lives in your own backend.
- **Ethics:** never invent figures and show which data a result is based on. No regulated investment advice. Be empathetic with customers on a tight budget: don't promote new credit, and point to free debt counselling.
- **Repo:** keep the template layout, put your code in `src/`, licence Apache-2.0, and make the repo public before submitting.

## How we're judged

Sixty percent of the score is customer freedom plus reliable, traceable output. The top 2 teams go to the final.

| Criterion | Weight | Question the jury asks |
| --- | --- | --- |
| Customer value and freedom | 30% | How well can customers shape the TrustRoom to their own needs? |
| Reliable output and traceability | 30% | Does the AI deliver the requested output, and can the figures be traced to the data? |
| Technical rigour and sovereign architecture | 20% | Is the on-prem architecture on Apertus clean, and is the model choice reasoned? |
| Feasibility and integration | 20% | How realistic is integration into an existing e-banking? |

Other success criteria: a non-technical user gets a first result within minutes without instructions, and response times are acceptable.

**Deliverables:**

- [ ] Working prototype, demoed live in the pitch
- [ ] Public repo URL
- [ ] Technical report, max 6 pages, as `TeamName_Report.pdf` in the repo root. It covers the data flow, the guardrails and every model used.
- [ ] Demo video, max 2 min, linked in `technical_report.md`
- [ ] Pitch deck, max 10 slides, as a PDF

## Questions for the brainstorm

- [ ] **Persona focus:** design for one persona deeply, or for all four?
- [ ] **Killer feature:** which 2–3 flows do we demo? E.g. document vs bank cross-check, spending chart to widget, affordability scenario.
- [ ] **Traceability:** how do we show the bookings behind each number? Deep links into Movements, a citation list?
- [ ] **Reliability:** should the LLM call tools that do the maths, so it never adds numbers itself? Do we use fixed output schemas for charts and widgets?
- [ ] **8B vs 70B:** which model for which job, given speed vs quality? Can the thinking models help without tools?
- [ ] **Categorisation:** do we categorise bookings once with Apertus and cache the result, or on the fly?
- [ ] **Guardrails:** how do we keep the AI to the customer's own data and handle debt and investment questions?
- [ ] **Voice and avatar:** add self-hosted speech-to-text, or skip it?
- [ ] **Stack and roles:** do we extend the Python example TrustRoom in `src/`, or build fresh? Who owns frontend, backend, prompts and tools, and the pitch?
