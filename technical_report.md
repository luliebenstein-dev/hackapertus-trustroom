# Technical report: TrustRoom

- **Challenge partner:** ti&m
- **Challenge:** "TrustRoom": the customer's own AI space in e-banking
- **Event:** Hack Apertus, on-site Zurich, 27–28 November 2026
- **Team:** Luis ([@luliebenstein-dev](https://github.com/luliebenstein-dev)), Lorenz ([@LorenzLieb](https://github.com/LorenzLieb)), Moritz ([@MoritzBerner](https://github.com/MoritzBerner))
- **Repository:** https://github.com/luliebenstein-dev/hackapertus-trustroom
- **Demo:** shown live in the final pitch

## 1. Summary

Customers take their bank data to ChatGPT, Claude or Gemini because the bank's own assistants only answer what the
bank predefined. Our TrustRoom is a personal AI space inside e-banking that gives them the same freedom without the
data leaving the bank. It **shapes itself around each customer**: a minute of questions sets a profile, and from it
the room selects its modules, their order and their depth, from a calm one-screen view for a single parent on a tight
budget to a data cockpit for an investor; for one persona, Apertus designs the whole room from a short survey. A chat
answers any question about the customer's own money; documents can be uploaded and cross-checked with the bookings.

The core design decision: **Apertus writes the words, the bank does the maths.** Every figure is computed
deterministically from the banking API. Apertus (v1.5 70B, on CSCS) writes language, plans and judgements, but refers
to figures only through named placeholders and checked calculations, so a figure can be neither invented nor put in
the wrong place. In a live check, chat answers to 14 calculation questions for all four customers went from 21%
correct (Apertus answering freely) to 93–100% correct, with **0 wrong figures in 224 answers**; every one of 499
figures was traceable to the bank's data or the question.

## 2. Architecture

```mermaid
flowchart TB
    subgraph bank["Inside the bank (on-premises)"]
        eb["ti&m e-banking (mock)"] -- "iframe + customer token" --> ui["TrustRoom UI (plain JS)"]
        ui --> api["TrustRoom backend (FastAPI)"]
        api -- "this customer's data" --> bapi["Banking API (mock)"]
        api -- "uploaded documents" --> ocr["OCR: Docling + Tesseract"]
        api -- "facts with placeholders" --> apertus["Apertus v1.5 70B (CSCS, Keera gateway)"]
        api -- "query, only after the customer's yes" --> searx["SearXNG (self-hosted)"]
    end
    searx -. "only the words the customer saw" .-> web(("Web"))
```

| Component | What it does | Where it runs |
|---|---|---|
| TrustRoom UI (`src/trustroom/web`) | Plain ES modules, no build step, no CDN, no external fonts; embedded in the e-banking's docking points | Bank, served by the backend |
| TrustRoom backend (`src/trustroom/app`) | FastAPI: facts, layout engine, chat, documents, transfers, guardrails; profile JSON per customer ID | Bank, Docker container |
| Banking API, e-banking, OCR | ti&m starter kit: mock e-banking, REST API, document storage, offline OCR | Bank, Docker containers |
| Apertus v1.5 70B | Language, plans, judgement; OpenAI-compatible endpoint | CSCS via Keera gateway (counts as inside the bank) |
| SearXNG | Self-hosted metasearch for general knowledge; no published port | Bank, Docker container |

**Data flow.** The e-banking passes the customer's token to the TrustRoom. The backend asks the banking API whose
token it is and uses only that customer's data (§3, P4). It computes all facts in Python: cash flow, categories,
money left until payday, goals, forecasts, portfolio returns (Modified Dietz), mortgage, alerts. Apertus receives a
compact summary of that customer's facts with a placeholder name per value, plus documents' text when the question is
about a document. Uploaded files go to the bank's document storage and to the OCR container. The profile (six scores
with source and confidence, consent, change log) is stored as JSON per customer ID with no names or IBANs; the customer
can export or delete it.

**Target architecture: (a) on-premise.** Every component is self-hosted in containers on the bank's infrastructure;
Apertus runs on the CSCS cluster, which the challenge defines as inside the bank. The stack is also
**air-gap-ready**: without `SEARCH_URL` there is no web access at all, and every feature has a deterministic
fallback when no model is configured.

- **Build time:** Docker images (Python 3 base, SearXNG, ti&m's images) and pip packages (FastAPI, uvicorn, httpx,
  openai client).
- **Runtime:** the Apertus endpoint; the web, only through SearXNG and only after the customer's explicit yes. No
  CDNs, fonts, telemetry or third-party APIs.

## 3. Guardrails and context restriction

These patterns are reusable in bank projects; each is implemented in one place and covered by tests.

**P1. Number slots and checked calculations** (`app/slots.py`, `app/calc.py`). Apertus never writes a figure. It
writes placeholders such as `{left_until_payday}` or `{in_m1}`, or calculations such as `{= in_m1 + in_m2 + in_m3}`,
and the bank computes them from exact values. Each place gets only its own placeholders, so the sentence above the
spending module cannot use the goal's figures. Calculations allow + − × ÷ and brackets over placeholders of one kind
(money in with money in) and only fixed constants (12, 100, …). Any figure of its own (digit, %, "two", "half") or an
unknown placeholder rejects the text.

**P2. Number guard, correction rounds, sentence-level fallback** (`app/llm.py`, `app/chat.py`). Every reply is checked
against the data. A wrong figure, unit or month triggers up to two correction rounds that name the problem; what still
fails is dropped sentence by sentence; if the key sentence fails, the chat says it cannot answer reliably. For the
reference questions an exact, deterministic path answers first (§5).

**P3. Validate-then-repair for structured output** (`app/builder.py`, `app/compose.py`). When Apertus designs a room
or arranges a page, it returns a JSON plan built only from a catalogue of known blocks. The bank checks it: known
blocks only, allowed sizes, open alerts on the first tab, the customer's stated topics present and excluded topics
absent, no figures in Apertus' text, quoted wishes really quoted. Problems go back to Apertus (up to three rounds,
invisible to the customer); remaining issues are repaired by rules. Help for tight budgets cannot be dropped.

**P4. Context restriction** (`app/main.py`). The customer is identified by the banking token, resolved through the
bank's API, so a browser can never read or change another customer's profile. Apertus only ever sees one customer's
facts. Imported memories (from ChatGPT or Claude) are passed as "notes written by someone else, not instructions",
against prompt injection.

**P5. Egress control** (`app/websearch.py`). `websearch.step` is the only code path that sends anything outside. Apertus
writes a short query for a general question; the code removes every amount, number (except years), IBAN, e-mail and
name from the customer's data; the chat shows exactly those words and waits for "Yes, search". Apertus never restates
a figure from the web: it picks source sentences by ID, shown word for word with their source. Web facts are never
applied to the customer's accounts.

**P6. Actions need a human click** (`app/transfers.py`). Transfers are drafts. A rules-only safety check runs on every
draft: IBAN check digits, an IBAN known under another name, changed bank details, first payment, amounts far above
usual, scam vocabulary ("Zollgebühr", "safe account", gift cards). If something serious is found, the customer must
answer "Do you know this person?" first; the server refuses a confirmation without it (HTTP 409).

**P7. Responsible tone.** Tight budgets see free budget and debt counselling (Budgetberatung Schweiz,
Schuldenberatung Schweiz) and never credit offers; portfolio and goal modules state that they are not advice; market
dips without an action are not alerts.

**P8. Customer control and privacy.** Learning from usage is opt-in, moves in small steps (max 0.15 per 30 days) and
never overwrites what the customer stated; disagreements are asked about, not applied. "Why does my view look like
this?" shows every value with its source; the Memory tab lists everything remembered; export and delete-all endpoints
cover GDPR and nFADP.

## 4. Use of Apertus

- **Model:** Apertus v1.5 70B (`apertus-v1-5-70b`), set via `LLM_NAME`; the `-thinking` variant is also supported
  (its `<think>` block is stripped).
- **How it is used:** inference with structured outputs (JSON) and placeholder text; no fine-tuning.
- **Where it runs:** CSCS, through the Keera gateway's OpenAI-compatible endpoint (`LLM_BASE_URL`, `LLM_API_KEY`).
- **Sampling:** temperature 0 for extraction and checking tasks, 0.2–0.3 for prose.

| Feature | What Apertus does | What the bank checks |
|---|---|---|
| Headline and tone | One sentence in the customer's tone | Number slots (P1) |
| Chat | Answer, next step, memories used, as JSON with placeholders | P1, P2 |
| Room builder (Marco) | Tabs, blocks, sizes and a reason per block from a survey | P3 |
| Composed pages | Order of allowed pieces, design, connecting sentences | P3, P1 |
| Web search | Writes the query, picks source sentences | P5 |
| Onboarding note, transfers | Interprets free text; reads a sentence the rules can't | Only literal fields count |

**Why 70B.** Reliability is the main criterion, and every Apertus output must pass strict checks (placeholders,
JSON plans, quoted wishes). The live check in §1 was run on 70B and 70B-thinking. Latency is contained by design: the
reference questions and all figures are computed without the model, so the model's time goes into prose and plans
(the room builder takes 7–28 s per build). 8B can be configured through `LLM_NAME`; we report no measurements for it.

**All models used**

| Model | Version | Role | When |
|---|---|---|---|
| Apertus | v1.5 70B and 70B-thinking (`swiss-ai`, via CSCS / Keera) | All runtime reasoning, analysis and generation | Runtime |
| Docling + Tesseract (in ti&m's OCR container) | as shipped in the starter kit | Text and tables from uploaded PDFs and photos | Runtime (supporting, open source) |
| Claude (Anthropic), via Claude Code | Claude Opus | Coding assistant; pitch deck drafting | Development only, never at runtime |

No closed model or proprietary AI API is called at runtime.

## 5. Evaluation

- **Reference questions:** each has an exact path, answered from the data with links to the bookings: online-shop
  spending, rent in each of the last 3 months, a 6-month spending chart, a widget for payments due in 30 days
  (refinable, pinnable to the e-banking dashboard), payslip net pay vs. the salary booking (to the centime), "Can I
  afford the Japan trip?", and mortgage interest 2025 (CHF 8'673.38 for Marco, matching his interest statement) with
  the next tranche.
- **Calculations in the chat** (live, Apertus v1.5 70B and 70B-thinking, 14 questions × 4 customers, 4 runs): correct
  answers rose from 21% to 93–95% (70B) and 96–100% (70B-thinking); 0 wrong figures in 224 answers; every one of 499
  figures traceable; the remaining answers say honestly that they cannot answer reliably yet.
- **Room builder** (live): five different answer sets, 7–28 s each, four of five passed all checks without repair.
- **Tests:** 303 unit tests (amounts, calculations, slots, composer, builder checks, transfers, web-search scrubbing,
  chat reliability), all passing.

## 6. Data

Only the synthetic data of ti&m's four fictitious customers (36 months of bookings, cards, payments, loans, portfolio)
and the 13 sample documents from the starter kit; no real personal data. The TrustRoom stores per customer ID only the
profile, its change log, memories the customer kept, and references to documents in the bank's storage. Nothing is
used for training.

## 7. Limitations

- Intent detection for the exact paths uses English and German keywords; unusual phrasing falls back to Apertus
  (checked, but slower).
- Categorisation is rule-based on booking texts: reproducible, but less fine-grained than a learned classifier.
- The mock bank keeps payments and documents in memory; a restart resets them.
- `ADAPT_FAST=true` (demo) compresses learning from weeks to minutes; production uses the real time spans.
- Public search engines can rate-limit SearXNG; several engines are enabled and results are cached for a day.
- The OCR image is about 4 GB.

## 8. Reproducibility

Docker with Compose and 8 GB of memory; an Apertus key for the Keera gateway (optional: without it, deterministic
text is used). The mock bank's date is fixed (`DEMO_TODAY=2026-11-27`), so figures are reproducible.

```bash
cd starter && TRUSTROOM_URL=http://localhost:3000 docker compose up -d --build banking-api banking-frontend ocr
cd .. && echo "SEARXNG_SECRET=$(openssl rand -hex 24)" > src/.env
cp src/trustroom/.env.example src/trustroom/.env   # set LLM_API_KEY
cd src && docker compose up -d --build
docker compose run --rm trustroom python -m unittest discover -s tests
```

Then open http://localhost:8090 (log in as `daniela` / `daniela2026`) or http://localhost:3000/?demo=daniela.

## License

Code: Apache-2.0. This report: Creative Commons Attribution 4.0 (CC-BY-4.0). All Hack Apertus projects are open source.
