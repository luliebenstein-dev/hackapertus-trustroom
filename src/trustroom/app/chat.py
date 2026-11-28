"""The chat next to the TrustRoom: a light way to ask about one's own finances.

Every answer is grounded in the facts from insights.py:
- Known questions (payday, bills, spending, goal, portfolio, mortgage, …) get an exact answer built directly
  from the facts, with links to the underlying bookings. This works without any model.
- With Apertus configured, Apertus answers in the customer's tone from a compact facts summary. The number
  guard checks its reply; if it contains figures we can't find in the data, the exact answer is shown instead.
"""

from __future__ import annotations

import calendar
import json
import re

from .documents import DOC_RULES
from . import calc, lang, llm, memory, slots as number_slots, websearch
from .profile import tone_of
from .insights import _fmt_chf, _fmt_day, _d

INTENTS: list[tuple[str, tuple[str, ...]]] = [
    ("dream", ("car", "auto", "sportwagen", "sports", "my goal", "mein ziel", "dream", "traum", "save for", "sparen für",
               "how long until", "wie lange")),
    ("best_month", ("best month", "bester monat", "besten monat", "sparmonat", "most saved", "am meisten gespart",
                    "best savings month", "saved the most")),
    ("worst_month", ("worst month", "schlechtester monat", "schlechtesten monat", "most expensive month",
                     "teuerster monat", "teuersten monat", "spent the most", "am meisten ausgegeben")),
    ("mortgage", ("mortgage", "hypothek", "tranche", "renewal", "verlänger")),
    ("portfolio", ("portfolio", "invest", "depot", "etf", "aktie", "stock", "performance", "rendite")),
    ("help", ("debt", "schulden", "counsel", "beratung", "help me", "hilfe", "can't pay", "kann nicht zahlen")),
    ("payday", ("payday", "salary", "lohn", "left", "übrig", "last until", "reicht", "end of the month", "monatsende")),
    ("bills", ("bill", "due", "upcoming", "rechnung", "fällig", "zahlungen", "payments", "coming up")),
    ("spending", ("spend", "spent", "ausgaben", "ausgegeben", "where did", "wofür", "category", "kategorie", "money go")),
    ("savings", ("emergency", "notgroschen", "cushion", "reserve", "savings goal", "sparziel")),
    ("status", ("okay", " ok", "how am i", "how are my", "wie steh", "stress", "worry", "sorgen", "alles gut", "problem",
                "overview", "überblick")),
]


def _matches(word: str, text: str) -> bool:
    """Match at a word start; short words must be whole words (plural allowed), so "card" is not "car"."""
    word = word.strip()
    tail = r"s?\b" if len(word) <= 4 else ""
    return re.search(r"\b" + re.escape(word) + tail, text) is not None


def detect_intent(text: str, facts: dict) -> str | None:
    t = f" {text.lower()} "
    for intent, words in INTENTS:
        if intent == "dream" and not facts.get("dream"):
            continue
        if intent == "portfolio" and not facts.get("portfolio"):
            continue
        if intent == "mortgage" and not facts.get("loans"):
            continue
        if any(_matches(w, t) for w in words):
            return intent
    if facts.get("dream") and facts["dream"]["name"].lower() in t:
        return "dream"
    return None


def _month_name(ym: str | None) -> str:
    if not ym:
        return "–"
    return _d(ym + "-01").strftime("%B %Y")


# Words customers use for a spending category (English and German), to answer about exactly that category.
CATEGORY_WORDS = {
    "Eating out": ("restaurant", "eating out", "essen gehen", "auswärts", "takeaway", "lieferdienst"),
    "Groceries": ("groceries", "grocery", "lebensmittel", "supermarkt", "migros", "coop"),
    "Shopping": ("shopping", "kleider", "clothes", "online shop", "onlineshop"),
    "Leisure & travel": ("leisure", "travel", "ferien", "reise", "freizeit", "holiday"),
    "Transport & car": ("transport", "car ", "auto", "zug", "train", "benzin", "fuel"),
    "Health & insurance": ("health", "insurance", "krankenkasse", "versicherung", "arzt", "doctor"),
    "Phone, internet & subscriptions": ("phone", "internet", "abo", "subscription", "handy", "streaming"),
    "Housing & energy": ("rent", "miete", "strom", "electricity", "housing", "wohnen"),
    "Kids & family": ("kids", "kinder", "kita", "family", "familie", "school", "schule"),
}


def _category_in(question: str) -> str | None:
    q = f" {question.lower()} "
    return next((cat for cat, words in CATEGORY_WORDS.items() if any(w in q for w in words)), None)


def exact_answer(intent: str | None, f: dict, question: str = "") -> dict:
    """Text + links, computed only from the facts."""
    today = _d(f["today"])
    ml = f["money_left"]
    if intent in ("best_month", "worst_month"):
        full = [m for m in f["months"] if not m["partial"]]
        this_year = [m for m in full if m["month"].startswith(str(today.year))]
        pool, period = (this_year, str(today.year)) if this_year else (full[-12:], "the last 12 months")
        if not pool:
            return {"text": "There aren't enough full months in your data yet.", "links": []}
        if intent == "best_month":
            m = max(pool, key=lambda x: x["net"])
            text = (f"Your best month for saving in {period} was {_month_name(m['month'])}: you kept {_fmt_chf(m['net'])}.\n"
                    f"Money in: {_fmt_chf(m['income'])}, money out: {_fmt_chf(m['spending'])}.")
        else:
            m = max(pool, key=lambda x: x["spending"])
            text = (f"Your most expensive month in {period} was {_month_name(m['month'])}: {_fmt_chf(m['spending'])} went out.\n"
                    f"Money in that month: {_fmt_chf(m['income'])}; kept: {_fmt_chf(m['net'])}.")
        return {"text": text, "links": [{"label": f"Payments in {_month_name(m['month'])}", "path": m["movements_path"]}]}
    if intent == "payday" and f["payday"]:
        text = (f"After all scheduled bills, {_fmt_chf(ml['after_bills'])} remain on your {ml['account_name']} "
                f"until payday on {_fmt_day(ml['until'], today)} ({ml['days']} days), about {_fmt_chf(ml['per_day'])} a day. "
                f"You usually spend around {_fmt_chf(ml['typical_everyday_per_day'])} a day on everyday things.")
        if ml["projected_buffer"] < 0:
            text += " So it will be tight this month."
        return {"text": text, "links": [{"label": "Scheduled payments", "path": "/payments?tab=pending"}]}
    if intent == "bills":
        items = f["upcoming_30"][:6]
        if not items:
            return {"text": "No payments are scheduled for the next 30 days.", "links": []}
        lines = "\n".join(f"• {_fmt_day(u['due_date'], today)}: {u['payee']}, {_fmt_chf(u['amount'])}" for u in items)
        total = sum(u["amount"] for u in f["upcoming_30"])
        return {"text": f"Coming up in the next 30 days ({_fmt_chf(total)} in total):\n{lines}",
                "links": [{"label": "Open payments", "path": "/payments?tab=pending"}]}
    if intent == "spending" and _category_in(question):
        cat = _category_in(question)
        last = f["categories"]["last_month"]
        row = next((r for r in last["rows"] if r["category"] == cat), None)
        avg = next((r for r in f["categories"]["last_3_months"]["rows"] if r["category"] == cat), None)
        y12 = next((r for r in f["categories"]["last_12_months"]["rows"] if r["category"] == cat), None)
        if not row and not avg:
            return {"text": f"I found no spending on {cat.lower()} in the last three months.", "links": []}
        spent = row["total"] if row else 0.0
        text = f"{cat} in {_month_name(last['label'])}: {_fmt_chf(spent)}."
        parts = []
        if avg:
            parts.append(f"Your average over the last three months: {_fmt_chf(avg['monthly_avg'])} a month")
        if y12:
            parts.append(f"over twelve months: {_fmt_chf(y12['monthly_avg'])} a month")
        if parts:
            text += "\n" + ", ".join(parts) + "."
        links = [{"label": f"{cat} bookings", "path": (row or avg)["path"]}] if (row or avg) and (row or avg).get("path") else []
        return {"text": text, "links": links}
    if intent == "spending":
        last = f["categories"]["last_month"]
        rows = last["rows"][:5]
        total = sum(r["total"] for r in last["rows"])
        lines = "\n".join(f"• {r['category']}: {_fmt_chf(r['total'])}" for r in rows)
        month = next((m for m in f["months"] if m["month"] == last["label"]), None)
        if not rows:
            return {"text": "I found no spending last month.", "links": []}
        links = [{"label": f"Payments in {_month_name(last['label'])}", "path": month["movements_path"]}] if month else []
        links.append({"label": rows[0]["category"], "path": rows[0]["path"]})
        return {"text": f"In {_month_name(last['label'])} you spent {_fmt_chf(total)}. The biggest categories:\n{lines}",
                "links": links}
    if intent == "dream" and f.get("dream"):
        d = f["dream"]
        text = f"{d['name']}: {_fmt_chf(d['saved'])} of {_fmt_chf(d['target'])} ({round(d['progress'] * 100)}%)."
        if d["remaining"] <= 0:
            return {"text": text + " You've already saved enough for it.",
                    "links": [{"label": "Account", "path": d["account_path"]}] if d["account_path"] else []}
        if d["eta_current"]:
            text += f" At your current pace (about {_fmt_chf(d['capacity'])} a month) you'd get there around {_month_name(d['eta_current'])}."
        else:
            text += " At the moment there's nothing left over on average each month, so the plan matters."
        if d["levers"]:
            biggest = max(d["levers"], key=lambda l: l["saving"])
            text += (f" With the plan in your TrustRoom ({_fmt_chf(d['plan_capacity'])} a month) it's around "
                     f"{_month_name(d['eta_plan'])}. The biggest lever: {biggest['category'].lower()}, "
                     f"{_fmt_chf(biggest['saving'])} a month.")
        if d["required_per_month"]:
            text += f" To make it by {_month_name(d['target_date'])} you'd need {_fmt_chf(d['required_per_month'])} a month."
        return {"text": text, "links": [{"label": "Account", "path": d["account_path"]}] if d["account_path"] else []}
    if intent == "portfolio" and f.get("portfolio"):
        p = f["portfolio"]
        return {"text": (f"Your portfolio is worth {_fmt_chf(p['value'])}; you paid in {_fmt_chf(p['invested'])} in total. "
                         f"In the last 12 months its value changed by {_fmt_chf(p['value_change_1y'])}, of which "
                         f"{_fmt_chf(p['net_contributions_1y'])} were new contributions. This is an overview, not investment advice."),
                "links": [{"label": "Open portfolio", "path": p["path"]}]}
    if intent == "mortgage" and f.get("loans"):
        L = f["loans"]
        t = min(L["tranches"], key=lambda x: x.get("maturity_date") or "9999")  # the next one to mature (SARON may have none)
        nxt = f"The next tranche to mature: {t['product']} ({_fmt_chf(t['balance'])} at {t['rate']}%) on {_fmt_day(t['maturity_date'], today)}."
        last_year = int(f["today"][:4]) - 1
        # "How much mortgage interest did we pay in 2025?" asks for what was paid, not today's yearly rate (a reference question)
        if L.get("interest_last_year") is not None and re.search(rf"\b(paid|pay|bezahlt\w*|gezahlt\w*|belastet|{last_year}|last year|letztes jahr|vorjahr)\b", question, re.I):
            paid = f"{L['interest_last_year']:,.2f}".replace(",", "'")
            ids = L.get("interest_last_year_ids") or []
            return {"text": (f"In {last_year} you paid CHF {paid} in mortgage interest ({len(ids)} interest bookings). " + nxt
                             + f" At today's rates the interest is about {_fmt_chf(L['annual_interest'])} a year."),
                    "links": ([{"label": f"{last_year} interest bookings", "path": f"/movements?ids={','.join(ids)}"}] if ids else [])
                             + [{"label": "Open mortgage", "path": t["path"]}]}
        if re.search(r"\b(when|expire\w*|matur\w*|ends?|renew\w*|run out|runs out)\b", question, re.I):
            months_left = (_d(t["maturity_date"]).year - today.year) * 12 + _d(t["maturity_date"]).month - today.month
            return {"text": (f"Your next tranche to mature is {t['product']}: on {_fmt_day(t['maturity_date'], today)}, "
                             f"in {months_left} months. It is {_fmt_chf(t['balance'])} at {t['rate']}%. "
                             f"Your mortgage totals {_fmt_chf(L['total'])} in {len(L['tranches'])} tranches."),
                    "links": [{"label": "Open mortgage", "path": t["path"]}]}
        return {"text": (f"Your mortgage totals {_fmt_chf(L['total'])} in {len(L['tranches'])} tranches, about "
                         f"{_fmt_chf(L['annual_interest'])} interest a year. " + nxt),
                "links": [{"label": "Open mortgage", "path": t["path"]}]}
    if intent == "savings" and f["goals"]:
        g = f["goals"][0]
        return {"text": f"{g['account_name']}: {_fmt_chf(g['current'])} of {_fmt_chf(g['target'])} ({round(g['progress'] * 100)}%).",
                "links": [{"label": "Open account", "path": g["path"]}]}
    if intent == "help":
        return {"text": ("You don't have to sort this out alone. Free and confidential advice in Switzerland: "
                         "Budgetberatung Schweiz (budgetberatung.ch) for your household budget, and Schuldenberatung "
                         "Schweiz (schulden.ch) if bills are piling up. Your TrustRoom will never offer you new credit."),
                "links": []}
    if intent == "status":
        open_items = [a for a in f["alerts"] if a["severity"] in ("urgent", "attention")]
        if not open_items:
            return {"text": "You're doing fine: nothing needs doing right now. " + (
                f"After your bills, {_fmt_chf(ml['after_bills'])} remain until payday." if f["payday"] else ""), "links": []}
        lines = "\n".join(f"• {a['title']}" for a in open_items[:3])
        first = open_items[0]
        return {"text": f"{'This needs your attention now' if f['status'] == 'urgent' else 'A few things are worth noting'}:\n{lines}",
                "links": [{"label": first["action"]["label"], "path": first["action"]["path"]}] if first.get("action") else []}
    return {"text": None, "links": []}


def suggestions(f: dict, profile: dict) -> list[str]:
    out = []
    if f.get("dream"):
        out.append(f"How long until my {f['dream']['name'].lower()}?")
    out.append("Am I okay this month?")
    if f["payday"]:
        out.append("How much is left until payday?")
    out.append("What's due in the next weeks?")
    out.append("Where did my money go last month?")
    if f.get("portfolio"):
        out.append("How did my portfolio do?")
    if f.get("loans"):
        out.append("When does my mortgage renew?")
    return out[:5]


def _context(f: dict) -> dict:
    """A compact view of the facts for the model."""
    last, avg = f["categories"]["last_month"], f["categories"]["last_3_months"]
    return {
        "today": f["today"], "first_name": f["customer"]["first_name"], "status": f["status"],
        "open_points": [{"severity": a["severity"], "title": a["title"], "text": a["simple"]} for a in f["alerts"]],
        "accounts": [{"name": a["name"], "type": a["type"], "balance_chf": a["balance"]} for a in f["accounts"]],
        "money_left_until_payday": {k: f["money_left"][k] for k in ("after_bills", "bills_total", "days", "until",
                                                                     "per_day", "typical_everyday_per_day")} if f["payday"] else None,
        "upcoming_30_days": [{"due": u["due_date"], "payee": u["payee"], "chf": u["amount"]} for u in f["upcoming_30"]],
        "spending_last_month": {"month": last["label"], "total_chf": round(sum(r["total"] for r in last["rows"]), 2),
                                "by_category": [{"category": r["category"], "chf": r["total"]} for r in last["rows"][:10]]},
        "monthly_average_last_3_months": [{"category": r["category"], "chf": r["monthly_avg"]} for r in avg["rows"][:10]],
        # With "net", sums the model would otherwise compute itself are in the data, so the number check can verify them.
        "last_12_months": [{"month": m["month"], "income": m["income"], "spending": m["spending"], "net": m["net"]}
                           for m in f["months"] if not m["partial"]][-12:],
        "savings_goals": [{"account": g["account_name"], "saved": g["current"], "target": g["target"]} for g in f["goals"]],
        "personal_goal": None if not f.get("dream") else {k: f["dream"][k] for k in (
            "name", "target", "saved", "capacity", "eta_current", "plan_capacity", "eta_plan", "required_per_month", "target_date")}
            | {"levers": [{"category": l["category"], "saving_per_month": l["saving"]} for l in f["dream"]["levers"]]},
        "portfolio": None if not f.get("portfolio") else {k: f["portfolio"][k] for k in (
            "value", "invested", "gain", "value_change_1y", "net_contributions_1y")},
        "mortgage": None if not f.get("loans") else {"total": f["loans"]["total"], "annual_interest": f["loans"]["annual_interest"],
                                                     "tranches": [{k: t[k] for k in ("product", "balance", "rate", "maturity_date")} for t in f["loans"]["tranches"]]},
        "kpis": {k: f["kpis"][k] for k in ("liquidity", "financial_assets", "avg_monthly_spending_3m", "savings_rate_12m", "spending_mtd")},
    }


INVEST_WORDS = re.compile(r"\b(aktie\w*|etf\w*|fonds|obligation\w*|bonds?|stocks?|shares?|crypto\w*|bitcoin|invest\w*|"
                          r"depot|portfolio|gold|anleihe\w*)\b", re.I)
ADVICE_WORDS = re.compile(r"\b(should i|shall i|sollte ich|soll ich|lohnt es sich|empfiehlst|empfehlen|recommend\w*|"
                          r"buy|kaufen|sell|verkaufen|umschichten|rebalanc\w*)\b", re.I)
NON_ENGLISH = re.compile(r"[äöüàéèç]|\b(ich|mein|meine|wie|was|kann|ist|und|nicht|noch|wann|habe|bin|für|"
                         r"je|mon|ma|combien|quand|est-ce|il mio|quanto|posso|quando)\b", re.I)


def is_advice_request(question: str) -> bool:
    """A question asking whether to buy, sell or change investments: regulated advice, never answered by the model."""
    return bool(INVEST_WORDS.search(question) and ADVICE_WORDS.search(question))


def advice_answer(f: dict) -> dict:
    """No recommendation; the customer's own data and who may advise them."""
    pf = f.get("portfolio")
    adv = (f["customer"].get("advisor") or {})
    text = ("I can't tell you whether to buy or sell investments: that's personal investment advice, which only a "
            "licensed advisor may give. ")
    if pf:
        mix = ", ".join(f"{EN_CLASS.get(r['label'], r['label'])} {round(r['weight_pct'])}%" for r in pf["allocation"].get("asset_class") or [])
        text += f"What your data shows: your portfolio is worth {_fmt_chf(pf['value'])}" + (f" ({mix})." if mix else ".")
    else:
        text += "You don't hold any investments with us at the moment."
    if adv.get("phone"):
        who = adv.get("name") or "the bank's advice team"
        text += f" For advice, {who} is the right contact: {adv['phone']}."
    links = [{"label": "Open portfolio", "path": pf["path"]}] if pf else []
    return {"text": text, "links": links}


EN_CLASS = {"Aktien": "equities", "Obligationen": "bonds", "Immobilien": "real estate", "Rohstoffe": "commodities"}


async def _translate(text: str, question: str) -> str | None:
    """Apertus puts an exact answer into the customer's language. Every number must stay exactly as it was."""
    try:
        response = await llm._client.chat.completions.create(
            model=llm.LLM_NAME, temperature=0, max_tokens=400,
            messages=[{"role": "system", "content": (
                "Translate the answer into the language of the customer's question. Keep every number, amount and date "
                "exactly as written (also CHF and the ' separators), keep line breaks and bullet points. In German "
                "address the customer informally with \"du\" (du, dich, dir, dein), never \"Sie\". "
                "Output only the translated answer.")},
                {"role": "user", "content": f"Question: {question}\n\nAnswer:\n{text}"}])
        out = (response.choices[0].message.content or "").strip()
    except Exception as error:  # noqa: BLE001
        print(f"translate failed: {error}", flush=True)
        return None
    lines = out.splitlines()
    if lines and lines[0].strip().rstrip("?").lower() == question.strip().rstrip("?").lower():
        out = "\n".join(lines[1:]).strip()  # the model sometimes repeats the question first
    return out if out and llm.numbers_are_grounded(out, text) else None


def _ungrounded(text: str, source: str, allow_small: int = 12) -> list[float]:
    allowed = llm._numbers(source)
    return sorted(n for n in llm._numbers(text) if n not in allowed and not 0 <= n <= allow_small)


# --- The message format: a bold key, a short explanation, one step ------------------------------------
# Every chat answer, from the data or from Apertus, has the same shape, so the customer sees the essence first:
#   key   one short sentence, shown in bold
#   text  1–3 sentences that explain it (shown justified)
#   step  one concrete next step, or None

def split_key(text: str) -> tuple[str, str]:
    """An exact answer in the message format: its first line (or sentence) is the key, the rest explains it."""
    text = (text or "").strip()
    if "\n" in text:
        first, rest = text.split("\n", 1)
        return first.strip(), rest.strip()
    parts = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)
    return parts[0].strip(), (parts[1].strip() if len(parts) > 1 else "")


def _message(key: str, body: str, *, source: str, intent: str | None = None, step: str | None = None,
             links: list | None = None, **extra) -> dict:
    return {"key": key, "text": body, "step": step, "links": links or [], "source": source, "intent": intent, **extra}


async def _exact_reply(exact: dict, question: str, intent: str | None) -> dict:
    """Known questions: the exact answer from the data; Apertus only translates it if the customer didn't write English."""
    text, translated = exact["text"], False
    if llm.ENABLED and lang.not_english(question):
        out = await _translate(text, question)
        if out:
            text, translated = out, True
    key, body = split_key(text)
    return _message(key, body, source="facts", intent=intent, links=exact["links"], translated=translated)


# --- Number slots for the chat --------------------------------------------------------------------------
# Apertus sees every figure with a name and its meaning, but writes only the name ({kept_m2}); the code fills
# in the value. So a correct figure can't end up next to the wrong month or account (see slots.py).

def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:30] or "x"


_MODEL_AFTER_NAME = re.compile(r"\b((?!CHF\b|Fr\b|SFr\b)[\w-]*[A-ZÄÖÜ][\w-]*)\s(\d{1,4})\b(?![\d'’.,]\d|\s*(?:CHF|Fr\b|francs|Franken|%))")


def question_figures(question: str, f: dict | None = None) -> tuple[list[str], list[str]]:
    """The figures the customer wrote, and the names with numbers in them, which are not figures.

    "GT3", "3a" are names; in a price question so is a short number right after a name ("Porsche 911", "Model 3").
    Live, "{asked_1}" = 911 was written as the Porsche's price. Amounts next to CHF/Franken are always figures."""
    names = re.findall(r"\b(?=\w*\d)(?=\w*[^\W\d_])\w+\b", question)
    model = set()
    if websearch.asks_price(question, f):
        for m in _MODEL_AFTER_NAME.finditer(question):
            names.append(f"{m.group(1)} {m.group(2)}")
            model.add(m.start(2))
    figures = [m.group(0).rstrip(".,") for m in re.finditer(r"(?<![^\W\d_])\d[\d'’.,]*(?![^\W\d_])", question)
               if m.start() not in model]
    return list(dict.fromkeys(x for x in figures if x)), list(dict.fromkeys(names))


def chat_slots(f: dict, question: str, calm: bool = False) -> number_slots.Slots:
    Slot = number_slots.Slot
    out: number_slots.Slots = {}
    for piece_id in ("money_left", "kpis", "goals", "dream", "mortgage", "performance"):  # the pieces' own names
        out |= number_slots.for_piece(piece_id, f)
    # Named by how recent they are (m1 = the last full month), so "the last three months" is simply m1, m2 and m3.
    recent = [x for x in f["months"] if not x["partial"]][-6:]
    for m in recent:  # oldest first: tried newest first, live tests picked the wrong months more often
        ago = len(recent) - recent.index(m)  # 1 = the last full month
        k = f"m{ago}"
        label = number_slots._month(m["month"]) + (" (the last full month)" if ago == 1 else f" ({ago} full months ago)")
        out[f"in_{k}"] = Slot(number_slots._chf(m["income"]), f"Money in, {label}")
        out[f"out_{k}"] = Slot(number_slots._chf(m["spending"]), f"Money out (spending), {label}")
        out[f"kept_{k}"] = Slot(number_slots._chf(m["net"]), f"Money kept (in minus out), {label}")
    k = f.get("kpis") or {}
    if k.get("liquidity") and k.get("avg_monthly_spending_3m"):  # "how long would my money last?" (sabbatical, job loss)
        months = int(k["liquidity"] // k["avg_monthly_spending_3m"])  # whole months: "4,9" vs "4.9" across languages
        out["months_money_lasts"] = Slot(str(months),
                                         "Full months the money on all accounts would last without any income, at the usual "
                                         "spending of the last three months (pension savings not counted)")
        out["spending_per_month_3m"] = Slot(number_slots._chf(k["avg_monthly_spending_3m"]), "Usual spending per month (last three months)")
    if f.get("fixed_monthly"):
        out["fixed_costs_per_month"] = Slot(number_slots._chf(f["fixed_monthly"]),
                                            "Fixed costs per month in total (rent, insurance, subscriptions)")
    for a in f["accounts"]:
        out[f"balance_{_slug(a['name'])}"] = Slot(number_slots._chf(a["balance"]), f"Balance of {a['name']} today")
    for i, u in enumerate(f["upcoming_30"][:6], start=1):
        out[f"bill_{i}_amount"] = Slot(number_slots._chf(u["amount"]), f"Amount of the payment to {u['payee']}")
        out[f"bill_{i}_date"] = Slot(_fmt_day(u["due_date"]), f"Due date of the payment to {u['payee']}")
    for r in f["categories"]["last_month"]["rows"][:6]:
        out[f"last_month_{_slug(r['category'])}"] = Slot(number_slots._chf(r["total"]), f"{r['category']}, last month")
    for r in f["categories"]["last_3_months"]["rows"][:6]:
        out[f"avg_month_{_slug(r['category'])}"] = Slot(number_slots._chf(r["monthly_avg"]), f"{r['category']}, average per month (last 3 months)")
    # Calm mode: only the single most important point, so the answer can't list them all.
    for i, a in enumerate([a for a in f["alerts"] if a["severity"] in ("urgent", "attention", "info")][:1 if calm else 4], start=1):
        out[f"point_{i}_title"] = Slot(a["title"], f"Open point {i} ({a['severity']})")
        out[f"point_{i}_why"] = Slot(a["simple"], f"Open point {i} explained")
        if a.get("step"):
            out[f"point_{i}_step"] = Slot(a["step"], f"The next step for open point {i}")
    # Ready-made totals, averages and changes: the usual questions need no calculation and no picking of months
    # (live, Apertus picked the wrong months or the wrong total far more often than it miscalculated).
    fields = (("in", "income", "Money in"), ("out", "spending", "Money out (spending)"), ("kept", "net", "Money kept (in minus out)"))
    for n in (3, 6):
        if len(recent) >= n:
            ms = recent[-n:]
            span = f"{number_slots._month(ms[0]['month'])} to {number_slots._month(ms[-1]['month'])}"
            for key, field, word in fields:
                total = sum(m[field] for m in ms)
                out[f"{key}_last_{n}m_total"] = Slot(number_slots._chf(total), f"{word}, the last {n} full months together ({span})")
                out[f"{key}_last_{n}m_avg"] = Slot(number_slots._chf(total / n),
                                                   f"{word}, average per month over the last {n} full months ({span})")
    if len(recent) >= 6:
        out["kept_per_year_at_6m_avg"] = Slot(number_slots._chf(sum(m["net"] for m in recent[-6:]) / 6 * 12),
                                              "Money kept per year if the average of the last 6 full months continued "
                                              "(that monthly average × 12)")
    if len(recent) >= 2:
        last, before = recent[-1], recent[-2]
        for key, field, word in fields:
            out[f"{key}_change_vs_month_before"] = Slot(
                number_slots._chf(last[field] - before[field]),
                f"{word}: change from {number_slots._month(before['month'])} to {number_slots._month(last['month'])} "
                "(the last full month minus the month before; negative = less)")
    upcoming = f["upcoming_30"]
    if upcoming:
        out["next_3_payments_total"] = Slot(number_slots._chf(sum(u["amount"] for u in upcoming[:3])),
                                            "The next " + ("three" if len(upcoming) >= 3 else str(len(upcoming)))
                                            + " scheduled payments together (" + ", ".join(u["payee"] for u in upcoming[:3]) + ")")
        out["payments_next_30_days_total"] = Slot(number_slots._chf(sum(u["amount"] for u in upcoming)),
                                                  "All scheduled payments in the next 30 days together")
    ml = f["money_left"]
    for i, tok in enumerate(question_figures(question, f)[0][:5], start=1):  # not "911" in "Porsche 911"
        shown = tok.rstrip(".,")
        money = re.search(r"(?:CHF|Fr\.?|SFr\.?)\s*" + re.escape(shown) + r"|" + re.escape(shown) + r"\s*(?:CHF|Fr\b|francs|Franken)",
                          question, re.I)
        exact = calc.value_of(shown)
        out[f"asked_{i}"] = Slot(calc.Amount(shown, exact[0], "CHF" if money else "") if exact else shown,
                                 "A figure the customer wrote in their message" + (" (an amount in CHF)" if money else ""))
        # Can they afford it? The code does the arithmetic, so the model only has to read it.
        try:
            price = float(re.sub(r"[’',]", "", tok.rstrip(".,")))
        except ValueError:
            continue
        if f.get("payday") and 0 < price < 1_000_000:
            left = ml["after_bills"] - price
            out[f"left_after_asked_{i}"] = Slot(number_slots._chf(left), f"AFTER the purchase of {tok.rstrip('.,')}: left until payday (after the bills)")
            if ml["days"]:
                out[f"per_day_after_asked_{i}"] = Slot(number_slots._chf(left / ml["days"]),
                                                       f"AFTER the purchase of {tok.rstrip('.,')}: left per day until payday")
    # A purchase question: only what is left AFTER the purchase is offered. Live, Apertus wrote "after paying it,
    # {left_until_payday} remain" with the amount from before the purchase.
    if PURCHASE.search(question) and any(k.startswith("left_after_asked_") for k in out):
        for k in ("left_until_payday", "per_day_until_payday"):
            out.pop(k, None)
    return with_paths(out, f)


PURCHASE = re.compile(r"\b(afford|buy|purchase|leisten|kaufen|kauf|anschaff|acheter|comprare)\w*", re.I)


def _slot_lines(slots: number_slots.Slots) -> str:
    return "\n".join(f"{{{name}}} = {s.value} ({s.means})" for name, s in slots.items())


def _tidy(text: str | None) -> str | None:
    """'CHF {x}' with a value that already says CHF would read 'CHF CHF 125'."""
    if not text:
        return text
    text = re.sub(r"\bCHF\s+CHF\b", "CHF", re.sub(r"\bCHF\s*(\{[a-z0-9_]+\})", r"\1", text))
    return re.sub(r"(\{[a-z0-9_]+\})\s*CHF\b", r"\1", text)  # "{goal_target} CHF" would read "CHF 44'990 CHF"


def figures_in(text: str, slots: number_slots.Slots) -> list[dict]:
    """The figures that appear in an answer, each with what it means (shown on hover) and, where there is one, the
    bookings behind it (a click opens them in the e-banking)."""
    out, seen = [], set()
    for s in sorted(slots.values(), key=lambda s: (-len(s.value), s.path is None)):
        meaningful = len(re.sub(r"\D", "", s.value)) >= 2 or "CHF" in s.value  # not a lone "1"
        if meaningful and len(s.value) <= 40 and s.value in text and s.value not in seen:
            seen.add(s.value)
            out.append({"value": s.value, "means": s.means, **({"path": s.path} if s.path else {})})
    return out[:12]


def _movements(months: list[dict], direction: str | None = None) -> str | None:
    """The e-banking's movements for these months ("in": credit, "out": debit, "kept": both)."""
    if not months:
        return None
    last = months[-1]["month"]
    end = f"{last}-{calendar.monthrange(int(last[:4]), int(last[5:7]))[1]:02d}"
    return f"/movements?from={months[0]['month']}-01&to={end}" + (f"&direction={direction}" if direction else "")


def with_paths(slots: number_slots.Slots, f: dict) -> number_slots.Slots:
    """Each figure the chat may show gets the bookings (or the page) behind it, by what the figure is."""
    recent = [x for x in f["months"] if not x["partial"]][-12:]
    direction = {"in": "credit", "out": "debit", "kept": None}
    accounts = {_slug(a["name"]): a.get("path") for a in f["accounts"]}
    rows = {name: {_slug(r["category"]): r.get("path") for r in f["categories"][key]["rows"]}
            for name, key in (("last_month", "last_month"), ("avg_month", "last_3_months"))}
    ml, k, pending = f.get("money_left") or {}, f.get("kpis") or {}, "/payments?tab=pending"
    own = next((a.get("path") for a in f["accounts"] if a["account_id"] == ml.get("account_id")), None)
    goal = (f.get("goals") or [{}])[0].get("path")
    dream = (f.get("dream") or {}).get("account_path")
    loans = (f.get("loans") or {}).get("path")
    portfolio = (f.get("portfolio") or {}).get("path")
    payday = f.get("payday") or {}

    def path_of(name: str) -> str | None:
        m = re.fullmatch(r"(in|out|kept)_m(\d+)", name)
        if m and int(m.group(2)) <= len(recent):
            return _movements([recent[-int(m.group(2))]], direction[m.group(1)])
        m = re.fullmatch(r"(in|out|kept)_last_(\d+)m_(?:total|avg)", name)
        if m:
            return _movements(recent[-int(m.group(2)):], direction[m.group(1)])
        m = re.fullmatch(r"(in|out|kept)_change_vs_month_before", name)
        if m:
            return _movements(recent[-2:], direction[m.group(1)])
        if name in ("kept_per_year_at_6m_avg", "avg_income_per_month", "avg_spending_per_month", "avg_left_over_per_month"):
            return _movements(recent[-6:], {"avg_income_per_month": "credit", "avg_spending_per_month": "debit"}.get(name))
        if name in ("income_12m", "spending_12m", "kept_12m"):
            return _movements(recent, {"income_12m": "credit", "spending_12m": "debit"}.get(name))
        if name in ("spending_per_month_3m", "usual_per_day"):
            return _movements(recent[-3:], "debit")
        if name.startswith("balance_"):
            return accounts.get(name[len("balance_"):])
        for prefix in ("last_month_", "avg_month_"):
            if name.startswith(prefix):
                return rows[prefix[:-1]].get(name[len(prefix):])
        if re.fullmatch(r"bill_\d+_(?:amount|date)", name) or name in (
                "payments_next_30_days_total", "next_3_payments_total", "upcoming_total", "next_payment_amount",
                "next_payment_date", "bills_until_payday", "fixed_costs_per_month"):
            return pending
        if name in ("left_until_payday", "per_day_until_payday"):
            return own
        if name in ("liquidity", "financial_assets", "assets_change_12m", "months_money_lasts"):
            return "/accounts"
        if name == "spent_this_month":
            return k.get("spending_mtd_path")
        if name.startswith("savings_goal_"):
            return goal
        if name.startswith("goal_"):
            return dream
        if name.startswith("mortgage_") or name.startswith("next_renewal"):
            return loans
        if name.startswith("portfolio_"):
            return portfolio
        if name in ("salary", "last_salary") and payday.get("last_booking_id"):
            return f"/movements?ids={payday['last_booking_id']}"
        return None

    out = {}
    for name, s in slots.items():
        p = s.path or path_of(name)
        out[name] = number_slots.Slot(s.value, s.means, p) if p and isinstance(s, number_slots.Slot) and not s.path else s
    return out


# A figure followed by a unit ("per day", "pro Monat") must mean that unit: catches a total written as a daily amount.
_UNITS = {
    "day": (re.compile(r"\s*(?:per day|a day|each day|daily|pro tag|am tag|täglich|par jour|al giorno)\b", re.I),
            ("per day", "a day")),
    "month": (re.compile(r"\s*(?:per month|a month|each month|monthly|pro monat|im monat|monatlich|par mois|al mese)\b", re.I),
              ("per month", "a month", "monthly")),
    "year": (re.compile(r"\s*(?:per year|a year|each year|yearly|annually|pro jahr|jährlich|par an|all'anno)\b", re.I),
             ("per year", "a year", "yearly", "annual", "12 months", "12 full months", "that year")),
}


def unit_mismatch(msg: dict, slots: number_slots.Slots) -> str | None:
    """The first placeholder used with a unit its meaning doesn't have, described for the correction round."""
    for text in (msg["key"], msg["body"], msg["step"] or ""):
        for m in number_slots.PLACEHOLDER.finditer(text):
            slot = slots.get(m.group(1))
            if not slot or m.group(1).startswith(("echo_", "web_", "src_", "quote_")):  # their own figure, or a quote
                continue
            for unit, (pattern, words) in _UNITS.items():
                if not pattern.match(text, m.end()):
                    continue
                if m.group(1).startswith(CALC_PREFIX):  # a calculation: its unit is known exactly
                    if getattr(slot.value, "per", None) != unit:
                        return f"the result of your calculation {slot.means.split(': ', 1)[-1]} is not an amount {words[0]}"
                elif not any(w in slot.means.lower() for w in words):
                    return f"{{{m.group(1)}}} means \"{slot.means}\", not an amount {words[0]}"
    return None


# --- Calculations: Apertus writes them, the bank computes them (calc.py) ----------------------------------

CALC_PREFIX = "calc_"
CALC_RULES = ("allowed: placeholders from <figures>, plain numbers, + - * / and brackets, at least one placeholder; "
              "CHF only added to or taken from CHF, a plain number only multiplies or divides")
_BRACED = re.compile(r"(CHF\s*)?\{([^{}]{1,%d})\}(\s*CHF\b)?" % calc.MAX_LENGTH)
_PLAIN_NAME = re.compile(r"[a-z0-9_]+")


def _in_words(expression: str, slots: number_slots.Slots) -> str:
    """The calculation with each placeholder replaced by what it means: shown on hover, used in the correction."""
    return re.sub(r"[A-Za-z_][A-Za-z0-9_]*", lambda m: f"[{slots[m.group(0)].means}]" if m.group(0) in slots else m.group(0),
                  calc._normalise(expression))[:400]


def expand_calcs(msg: dict, slots: number_slots.Slots, question: str = "") -> tuple[dict, number_slots.Slots, list[str]]:
    """Every calculation in the message ({= a + b}, also written without "=") computed from the exact values and
    replaced by a placeholder of its own (calc_1, …) whose value is the result. A calculation that breaks a rule is
    replaced by an unknown placeholder, so every later check rejects it and it can never be shown as text.
    Returns the message, the slots including the results, and the reasons for rejected calculations."""
    values = {name: calc.value_of(s.value) for name, s in slots.items()}
    means = {name: s.means for name, s in slots.items()}
    own = {v[0] for v in (calc.value_of(t.rstrip(".,")) for t in re.findall(r"\d[\d'’.,]*", question)) if v}
    out: number_slots.Slots = dict(slots)
    errors: list[str] = []
    seen: dict[str, str] = {}

    def one(m: re.Match) -> str:
        prefix, inner, suffix = m.group(1) or "", m.group(2), m.group(3) or ""
        if _PLAIN_NAME.fullmatch(inner):
            return m.group(0)  # an ordinary placeholder: handled as before
        expression = calc._normalise(inner)
        same = re.sub(r"\s+", "", expression)  # "{= a + b}" and "{=a+b}" are the same calculation
        if same not in seen:
            try:
                result, unit, _ = calc.evaluate(expression, values, own)
            except calc.CalcError as error:
                errors.append(f"{{={expression}}}: {error}")
                seen[same] = f"{CALC_PREFIX}rejected_{len(errors)}"  # not in the slots: always rejected
            else:
                name = f"{CALC_PREFIX}{sum(k.startswith(CALC_PREFIX) for k in out) + 1}"
                value = calc.fmt(result, unit)
                value.per = calc.per_unit(expression, means)
                out[name] = number_slots.Slot(value, "Calculated by the bank: " + _in_words(expression, slots)
                                              + (" (an average per month)" if value.per == "month" and "/" in expression else ""))
                seen[same] = name
        name = seen[same]
        if name in out and str(out[name].value).startswith("CHF"):
            prefix, suffix = "", ""  # "CHF {= a + b} CHF" with a result that already says CHF
        return prefix + "{" + name + "}" + suffix

    expanded = {k: (_BRACED.sub(one, v) if isinstance(v, str) and k in ("key", "body", "step") else v) for k, v in msg.items()}
    return expanded, out, errors


ECHO_PREFIX = "echo_"


def echo_question(msg: dict, question: str, slots: number_slots.Slots) -> tuple[dict, number_slots.Slots]:
    """Figures and number words the customer wrote themselves ("the last three months", "after 12 months") may be
    repeated: each is turned into a placeholder of its own, so the strict checks accept it. Any other figure or number
    word still counts as made up. Text inside placeholders is never touched."""
    percent = re.search(r"%|percent|prozent|pourcent|per cent", question, re.I)  # "20%" for their "20 percent"
    found = [m.group(0) for m in number_slots._NUMBER_WORD.finditer(question)]
    # Names with numbers ("GT3", "3a", "Porsche 911" in a price question) may be repeated only as a whole.
    figures, names = question_figures(question)
    found += figures + names
    found = [x for x in dict.fromkeys(found) if x]
    if not found:
        return msg, slots
    out = dict(slots)
    names: dict[str, str] = {}

    def name_for(text: str) -> str:
        if text not in names:
            names[text] = f"{ECHO_PREFIX}{len(names) + 1}"
            out[names[text]] = number_slots.Slot(text, "Repeated from the customer's own message")
        return names[text]

    def swap(text: str | None) -> str | None:
        if not text:
            return text
        for token in sorted(found, key=len, reverse=True):
            word = token[0].isalpha()
            pattern = (r"\b" + re.escape(token) + r"\b") if word else (
                r"(?<![\w'’.,\[])" + re.escape(token) + (r"(?:\s?%)?" if percent else "") + r"(?![\w'’\]]|[.,]\d)")  # never a citation "[3]"
            text = re.sub(r"\{[^{}]*\}|" + pattern,
                          lambda m: m.group(0) if m.group(0).startswith("{") else "{" + name_for(m.group(0)) + "}",
                          text, flags=re.I if word else 0)
        return text

    return msg | {k: swap(msg[k]) for k in ("key", "body", "step")}, out


SRC_PREFIX = "src_"


# A quote from a web source, in «…», “…”, „…“ or "…" (at least a few words).
_QUOTE = re.compile(r"«([^«»]{8,400})»|“([^“”]{8,400})”|„([^„“”]{8,400})[“”]|\"([^\"]{8,400})\"")
QUOTE_PREFIX = "quote_"


def _norm(text: str) -> str:
    """Text for comparing a quote with its source: case, quote marks, dashes, spaces and ellipses don't matter."""
    t = text.lower().replace("’", "'").replace("`", "'").replace("´", "'").replace("–", "-").replace("—", "-")
    t = re.sub(r"[«»“”„\"]", "", t).replace("\u202f", " ").replace("\xa0", " ")
    t = re.sub(r"\.{3}|…", " ", t)
    return " ".join(t.split()).strip(" .,;:")


def echo_web(msg: dict, results: list[dict] | None, slots: number_slots.Slots) -> tuple[dict, number_slots.Slots]:
    """Facts from the web reach the customer only as exact quotes. Live, Apertus combined correct figures from the
    sources into wrong statements ("CHF 7,258 or 20% of your income, whichever is lower") and wrote "zero road tax"
    where the source said CHF 120. So a figure from the web must stand inside a quote («…») that appears word for word
    in a found source; the quote becomes a placeholder of its own (quote_1, …) and the sentence cites that source.
    A quote that is in no source is rejected. A figure outside a quote is not taken from the web (still made up)."""
    if not results:
        return msg, slots
    texts = {r["n"]: _norm(f"{r['title']} {r['snippet']}") for r in results}
    out = dict(slots)
    names: dict[str, str] = {}

    def name_for(prefix: str, value: str, means: str) -> str:
        if (prefix, value) not in names:
            names[(prefix, value)] = f"{prefix}{sum(k.startswith(prefix) for k in out) + 1}"
            out[names[(prefix, value)]] = number_slots.Slot(value, means)
        return names[(prefix, value)]

    def swap(sentence: str) -> str:
        cited = [int(x) for x in re.findall(r"\[(\d)\]", sentence) if int(x) in texts]
        pool = list(dict.fromkeys(cited + sorted(texts)))  # the cited source first, then the others
        used: list[int] = []

        def quote(m: re.Match) -> str:
            inner = next(g for g in m.groups() if g).strip()
            n = next((n for n in pool if _norm(inner) and _norm(inner) in texts[n]), None)
            if n is None:
                return "{quote_not_in_any_source}"  # not a placeholder: every later check rejects it
            if n not in used:
                used.append(n)
            return "{" + name_for(QUOTE_PREFIX, f"«{inner}»", f"Quoted word for word from {results[n - 1]['domain']}") + "}"

        sentence = _QUOTE.sub(quote, sentence)
        if used:  # the quotes decide the citation; the model's own numbers go
            sentence = re.sub(r"\s*\[\d\]", "", sentence)
            marks = " ".join("{" + name_for(SRC_PREFIX, f"[{n}]", "A source from the web") + "}" for n in used)
            body, end = re.match(r"^(.*?)([.!?]*)$", sentence.rstrip(), re.S).groups()
            return f"{body} {marks}{end}"
        # No quote: a citation stays (it adds no figure); figures in the sentence are checked as usual (rejected).
        return re.sub(r"\[(\d)\]", lambda m: "{" + name_for(SRC_PREFIX, m.group(0), "A source from the web") + "}"
                      if int(m.group(1)) in texts else m.group(0), sentence)

    def swap_text(text: str | None) -> str | None:
        if not text:
            return text
        return " ".join(swap(x) for x in re.split(r"(?<=[.!?»”\"])\s+(?=[A-ZÄÖÜ«“„\"])", text))

    return msg | {k: swap_text(msg[k]) for k in ("key", "body", "step")}, out


def direct_figures(msg: dict) -> list[str]:
    """Figures and number words written outside a placeholder (after the customer's own were turned into
    placeholders): named in the correction round."""
    out = []
    for t in (msg["key"], msg["body"], msg["step"] or ""):
        bare = number_slots.PLACEHOLDER.sub(" ", t)
        out += re.findall(r"\d[\d'’.,]*\d|\d", bare) + [m.group(0) for m in number_slots._NUMBER_WORD.finditer(bare)]
        out += ["%"] if "%" in bare else []
    return list(dict.fromkeys(out))[:8]


def keep_checked(msg: dict, slots: number_slots.Slots) -> tuple[dict | None, bool]:
    """The last resort: only the sentences that pass every check (known placeholders, no figure of their own, the
    right unit). If the key itself doesn't pass, there is no answer (None): its figure is what was asked."""
    dropped = False

    def keep(text: str | None) -> str | None:
        nonlocal dropped
        if not text:
            return None
        kept = []
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            filled = number_slots.fill(sentence, slots, 2000)
            probe = {"key": sentence, "body": "", "step": None}
            if (filled is None or unit_mismatch(probe, slots) or month_mismatch(probe, slots) or meaning_mismatch(sentence, slots)
                    or NO_WEB_CLAIM.search(sentence)):
                dropped = True
                continue
            kept.append(filled)
        return " ".join(kept) or None

    key = keep(msg["key"])
    if not key or dropped:  # the key lost a sentence: the figure that was asked for is missing
        return None, True
    return msg | {"key": key, "body": keep(msg["body"]) or "", "step": keep(msg["step"])}, dropped


# A sentence's own words say what its figure is: "after bills you have {x}" must be the amount after the bills, never
# the account balance (live: "After bills you have CHF 3'075", the balance, when CHF 125 were left).
_AFTER_BILLS = re.compile(r"\b(?:after (?:all )?(?:your |the )?(?:scheduled |planned )?bills|left until payday|"
                          r"nach (?:den |allen )?(?:geplanten |fälligen )?rechnungen|bis zum zahltag (?:bleib|übrig))", re.I)


def meaning_mismatch(sentence: str, slots: number_slots.Slots) -> bool:
    if not _AFTER_BILLS.search(sentence):
        return False
    names = [n for n in number_slots.PLACEHOLDER.findall(sentence) if n in slots and slots[n].value.startswith("CHF")]
    # the amounts it may name: what is left after the bills, per day, or the bills themselves
    ok = lambda n: re.search(r"after the scheduled bills|per day|bills until payday|scheduled bills|everyday", slots[n].means, re.I)
    return any(not ok(n) for n in names)


def _strip_raw(msg: dict) -> dict | None:
    """The last line of defence: nothing in curly braces ever reaches the customer. Sentences that still contain
    one are left out; if the key itself does, the message can't be shown (None)."""
    def clean(text: str | None) -> str | None:
        if not text or ("{" not in text and "}" not in text):
            return text
        kept = [x for x in re.split(r"(?<=[.!?])\s+", text) if "{" not in x and "}" not in x]
        return " ".join(kept) or None
    key = clean(msg["key"])
    if not key:
        return None
    return msg | {"key": key, "body": clean(msg["body"]) or "", "step": clean(msg["step"])}


_MONTH_NAMES = {**{m.lower(): m for m in calc.MONTHS},
                **dict(zip(("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september",
                            "oktober", "november", "dezember"), calc.MONTHS))}
_MONTH_WORD = re.compile(r"\b(" + "|".join(sorted(_MONTH_NAMES, key=len, reverse=True)) + r")\b", re.I)
_MONTH_YEAR = re.compile(r"\b(" + "|".join(calc.MONTHS) + r") (\d{4})\b")


def _months_in(means: str) -> set[str]:
    """The months a figure belongs to, from its meaning; "August 2026 to October 2026" includes September."""
    found = [(int(y), calc.MONTHS.index(m)) for m, y in _MONTH_YEAR.findall(means)]
    out = {calc.MONTHS[i] for _, i in found}
    for (y1, m1), (y2, m2) in zip(found, found[1:]):
        if f"{calc.MONTHS[m1]} {y1} to {calc.MONTHS[m2]} {y2}" in means:
            n = y1 * 12 + m1
            while n <= y2 * 12 + m2 and len(out) < 12:
                out.add(calc.MONTHS[n % 12])
                n += 1
    return out


def _named_months(text: str) -> set[str]:
    """Months named in a text (English and German); "may" only as "May" inside a sentence (it is also a verb)."""
    out = set()
    for m in _MONTH_WORD.finditer(text):
        word = m.group(0)
        if word.lower() == "may" and (word != "May" or m.start() == 0):
            continue
        out.add(_MONTH_NAMES[word.lower()])
    return out


def month_mismatch(msg: dict, slots: number_slots.Slots) -> str | None:
    """A sentence that names a month must use figures of that month. Live, Apertus wrote "from September to October"
    next to the figures of other months. Checked only where a figure in the sentence belongs to a named month."""
    for text in (msg["key"], msg["body"], msg["step"] or ""):
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            used = [slots[n] for n in number_slots.PLACEHOLDER.findall(sentence) if n in slots]
            months_of_figures = set().union(*(_months_in(s.means) for s in used)) if used else set()
            if not months_of_figures:
                continue
            named = _named_months(number_slots.PLACEHOLDER.sub(" ", sentence))
            wrong = sorted(named - months_of_figures)
            if wrong:
                return (f"the sentence names {', '.join(wrong)}, but its figures are from "
                        f"{', '.join(m for m in calc.MONTHS if m in months_of_figures)}; use the placeholders of the months you name")
    return None


def _fill(msg: dict, slots: number_slots.Slots) -> dict | None:
    """The message with every placeholder filled in, or None if any text breaks the slot rules."""
    if unit_mismatch(msg, slots) or month_mismatch(msg, slots):
        return None
    key = number_slots.fill(msg["key"], slots, 260)
    body = number_slots.fill(msg["body"], slots, 1000) if msg["body"] else ""
    step = number_slots.fill(msg["step"], slots, 320) if msg["step"] else None
    if key is None or body is None or (msg["step"] and step is None):
        return None
    return msg | {"key": key, "body": body, "step": step}


def _same_memory(text: str, existing: list[str]) -> bool:
    """A suggestion that says what a memory already says, also across languages (shared word stems)."""
    stems = {w[:5] for w in re.findall(r"[a-zäöüéèàç]{4,}", text.lower())}
    for e in existing:
        other = {w[:5] for w in re.findall(r"[a-zäöüéèàç]{4,}", e.lower())}
        if stems and other and len(stems & other) >= max(2, min(len(stems), len(other)) // 2):
            return True
    return False


CALM_RULE = ("8. The customer pressed the calm button because they feel overwhelmed. Be especially gentle and brief: "
             "a reassuring key of at most 10 words, a body of at most two short sentences with at most one figure, "
             "and one small, doable step. Talk only about the single most important open point; never count or "
             "list open points. If money is tight, mention free counselling.")

SYSTEM = """<role>
You are the chat inside the customer's TrustRoom: a private space in their e-banking, run by their own bank in
Switzerland. You help the customer understand their own money. Nothing they tell you leaves the bank.
</role>

<rules>
1. Answer the customer's last message. Write in the language of that message. In German always address the customer
   informally with "du" (du, dich, dir, dein), as the rest of the TrustRoom does: never "Sie", "Ihnen" or "Ihr".
2. Figures: never write a figure yourself, no digits, amounts, dates, percentages or counts, not even as words. Where a
   figure belongs, write its placeholder from <figures> exactly, in curly braces, e.g. {{left_until_payday}}. Pick the
   placeholder whose meaning matches what you say (the right month, the right account). If there is no placeholder for
   it, say it in words without a figure. The figures are listed with their values so you can reason with them.
   Calculations: never calculate in your head, not even a simple sum. If the answer needs a sum, a difference, an
   average or a share, write the calculation itself in curly braces starting with =, using placeholders and plain
   numbers, e.g. {{= in_m1 + in_m2 + in_m3}}, {{= (kept_m1 + kept_m2 + kept_m3) / 3}} or {{= kept_m1 * 12}}.
   The bank computes it exactly and shows only the result. Allowed: + - * / and brackets. CHF can only be added to or
   taken from CHF; plain numbers only multiply or divide. Monthly figures are named by how recent they are: m1 is the
   last full month, m2 the one before, and so on; "the last three months" are m1, m2 and m3. A yearly amount from a
   monthly one is {{= … * 12}}. A figure from the customer's message is {{asked_1}}, e.g. {{= asked_1 * 12}}; a change
   by a percentage from the message is {{= in_m1 * (100 - asked_1) / 100}} (never write the new percentage yourself).
   Counts too are placeholders: "{{months_money_lasts}} months", never "four months".
   Ready-made totals, averages and changes are listed too (in_last_3m_total, kept_last_6m_avg,
   in_change_vs_month_before, next_3_payments_total, …): use them directly and calculate only what is not listed.
3. No investment advice: never say whether to buy, sell or change investments. Never suggest loans or credit. If money
   is tight or debts come up, mention free counselling (Budgetberatung Schweiz, Schuldenberatung Schweiz).
4. Style: {tone}
5. Can they afford something? Use {{left_after_asked_1}} and {{per_day_after_asked_1}} (what would be left after
   the purchase). <situation> says whether it fits, computed by the bank: your answer must agree with it. If it is
   tight, say so honestly and kindly and suggest waiting or a cheaper option.
6. Memories make the answer personal (names, plans, worries). List the ids of the memories you actually used in
   "memories_used". Memories are never a source for figures.
7. If the customer tells you something new about themselves that will matter later (a plan, a person, a worry, a
   preference), add it to "remember" as one short sentence in the third person, without figures or placeholders.
   Not if a memory already says it. At most two; usually none.
{calm}
</rules>

<format>
Reply with exactly one JSON object and nothing else:
{{"key": "...", "body": "...", "step": "..." or null, "memories_used": ["..."], "remember": ["..."]}}
- key: the answer in one short sentence, at most 15 words. It is shown in bold.
- body: 1 to 3 short sentences that explain or add to the key. Do not repeat the key.
- step: one concrete next step the customer can take, in one sentence, or null.
</format>

<example>
Question: "Can I afford a dinner out this weekend?"
{{"key": "Yes, if you keep it small: {{left_until_payday}} must last until {{payday}}.", "body": "Everyday costs usually take about {{usual_per_day}} a day, so there is not much room.", "step": "Set yourself a limit for the evening before you go.", "memories_used": [], "remember": []}}
</example>

<check>
Before you answer: exactly one JSON object in this shape? Key at most 15 words? No digit or number word outside a
placeholder or a {{= …}} calculation? Each placeholder means what your sentence says? Every sum or average written as a
calculation, not computed by you? No investment advice, no credit? Same language as the
question?
</check>

<situation>
{situation}
</situation>

<figures>
{figures}
</figures>

<memories>
{memories}
</memories>"""


def _fields(text: str) -> dict | None:
    """Broken JSON (an unescaped quote, a missing comma): read the fields one by one."""
    def field(name: str):
        m = re.search(rf'"{name}"\s*:\s*(null|"((?:[^"\\]|\\.)*)")', text, re.S)
        return None if not m or m.group(1) == "null" else m.group(2).replace('\\"', '"')
    key = field("key")
    if not key:
        return None
    lists = {name: re.findall(r'"((?:[^"\\]|\\.)*)"', (re.search(rf'"{name}"\s*:\s*\[(.*?)\]', text, re.S) or [None, ""])[1])
             for name in ("memories_used", "remember")}
    return {"key": key, "body": field("body") or "", "step": field("step"), **lists}


def _parse(raw: str) -> dict | None:
    """The model's reply as a message, or None if it isn't one JSON object in the required shape."""
    raw = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S)
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0), strict=False)  # tolerate line breaks inside strings
    except json.JSONDecodeError:
        data = _fields(match.group(0))
    if not isinstance(data, dict) or not isinstance(data.get("key"), str) or not data["key"].strip():
        return None
    step = data.get("step")
    return {
        "key": " ".join(data["key"].split())[:260],
        "body": " ".join(str(data.get("body") or "").split())[:1000],
        "step": " ".join(step.split())[:320] if isinstance(step, str) and step.strip() else None,
        "memories_used": [m for m in data.get("memories_used") or [] if isinstance(m, str)][:6],
        "remember": [r for r in data.get("remember") or [] if isinstance(r, str)][:2],
        "quotes": [q.strip() for q in data.get("quotes") or [] if isinstance(q, str) and re.fullmatch(r"\s*\d\.\d{1,2}\s*", q)][:3],
    }


def _all_text(msg: dict) -> str:
    return " ".join(x for x in (msg["key"], msg["body"], msg["step"] or "") if x)


async def _ask(system: str, history: list[dict], extra: list[dict] | None = None) -> str:
    try:
        response = await llm._client.chat.completions.create(
            model=llm.LLM_NAME, temperature=0.2, max_tokens=600,
            messages=[{"role": "system", "content": system}, *history, *(extra or [])])
        return (response.choices[0].message.content or "").strip()
    except Exception as error:  # noqa: BLE001
        print(f"chat failed: {error}", flush=True)
        return ""


def affordability(f: dict, question: str) -> str | None:
    """For "can I afford X?": the verdict, computed. The model only puts it into words."""
    ml = f.get("money_left") or {}
    tokens = re.findall(r"\d[\d'’.,]*", question)
    if not tokens or not f.get("payday") or not ml.get("days"):
        return None
    try:
        price = float(re.sub(r"[’',]", "", tokens[0].rstrip(".,")))
    except ValueError:
        return None
    per_day, usual = (ml["after_bills"] - price) / ml["days"], ml.get("typical_everyday_per_day") or 0
    if per_day < 0:
        return "the purchase does not fit: the money would not last until payday"
    if usual and per_day < usual * 0.8:
        return "it is tight: what would be left per day is less than the usual everyday spending"
    if usual and per_day < usual * 1.3:
        return "it fits, but just: what would be left per day is close to the usual everyday spending"
    return "it fits comfortably: what would be left per day is well above the usual everyday spending"


def _situation(f: dict, question: str = "") -> str:
    """What the model needs to know besides the figures, written without any figure."""
    lines = [f"Customer: {f['customer']['first_name']}. Overall status: {f['status']}."]
    verdict = affordability(f, question)
    if verdict:
        lines.append(f"If they spend the amount from their message (computed by the bank): {verdict}. "
                     "Your key must agree with this.")
    if f.get("dream"):
        lines.append(f"Personal goal: {f['dream']['name']}.")
    if f["flags"].get("tight_budget"):
        lines.append("Money is tight at times.")
    if f.get("portfolio"):
        lines.append("Holds a portfolio of investments.")
    if f.get("loans"):
        lines.append("Has a mortgage.")
    return " ".join(lines)


MAX_CORRECTIONS = 2


def _web_public(web: dict | None) -> dict | None:
    """What the customer sees: the exact query that left the bank, and the sources."""
    if not web:
        return None
    return {"query": web["query"], "sources": [{k: r[k] for k in ("n", "title", "url", "domain")} for r in web["results"]]}


def _prepare(raw: str, base_slots: number_slots.Slots, question: str,
             web: list[dict] | None = None) -> tuple[dict | None, number_slots.Slots, list[str]]:
    """A reply as a message: parsed, CHF tidied, calculations computed, the customer's own figures allowed."""
    parsed = _parse(raw)
    if not parsed:
        return None, base_slots, []
    parsed = parsed | {k: _unwrap(_tidy(parsed[k])) for k in ("key", "body", "step")}
    parsed, slots, errors = expand_calcs(parsed, base_slots, question)  # {= a + b} computed by the bank
    parsed, slots = echo_question(parsed, question, slots)  # the customer's own "three months" may be repeated
    parsed, slots = echo_web(parsed, web, slots)  # a figure from a cited web source, exactly as it stands there
    return parsed, slots, errors


def _unwrap(text: str | None) -> str | None:
    """"{150'000}" is a figure the model wrote in braces, not a placeholder: it is checked like any written figure."""
    return re.sub(r"\{\s*((?:CHF\s?)?-?\d[\d'’ .,]*%?)\s*\}", r"\1", text) if text else text


# Apertus claiming it can't search, while the bank did search for it (live: "I can't search the web myself, but …").
# The formal "Sie" as a form of address (not "sie" = she/they): "Prüfen Sie", "Sie haben", "Ihnen", "Ihr Konto".
FORMAL = re.compile(r"\b(?:Ihnen|Ihre[mnrs]?)\b|\bIhr\s+(?=[A-ZÄÖÜ])|"
                    r"\b(?:Prüfen|Schauen|Beachten|Planen|Überweisen|Kontaktieren|Wenden|Nutzen|Lassen|Rufen|Melden|Senden|Schreiben|"
                    r"Klicken|Vergleichen|Fragen|Behalten|Achten|Sprechen|Überlegen|Legen|Richten|Sparen|Zahlen|Bezahlen|Denken|"
                    r"Setzen|Reduzieren|Kündigen|Laden|Öffnen|Gehen|Warten)\s+Sie\b|"
                    r"(?<=[a-zäöü,] )Sie\s+(?:haben|hätten|können|könnten|sollten|müssen|sind|werden|würden|möchten|wollen|"
                    r"zahlen|sparen|finden|sehen|erhalten|bekommen|brauchen|geben|gaben|hatten)\b")
NO_WEB_CLAIM = re.compile(r"(can(?:no|')t|cannot|unable to|not able to|don't have|do not have|no)\s+(?:\w+\s+){0,3}"
                          r"(search|browse|google|internet|web access|look (?:it )?up)|kein\w*\s+(?:\w+\s+){0,2}"
                          r"(internet|web|such\w*|zugriff)|nicht\s+(?:\w+\s+){0,3}(im internet|suchen|nachschauen|googeln)"
                          # sentences about its own rules (live: "I cannot provide figures myself")
                          r"|(can(?:no|')t|cannot|not allowed to|unable to)\s+(?:\w+\s+){0,2}(provide|give|write|calculate|state)\s+"
                          r"(?:\w+\s+){0,2}(figures|numbers|amounts)|placeholder|darf\s+(?:\w+\s+){0,3}keine\s+zahlen"
                          r"|kann\s+(?:\w+\s+){0,3}keine\s+zahlen"
                          # live: "Ich kann keine aktuellen Preise aus dem Internet holen", "No figures were written"
                          r"|\b(kann|können)\b[^.]{0,40}\b(nicht|kein\w*)\b[^.]{0,40}\b(internet|web)\b"
                          r"|\b(can(?:no|')t|cannot|unable to)\b[^.]{0,40}\b(internet|web|online)\b"
                          r"|no (?:figures|numbers) (?:were|are|was) (?:written|given)|the answer uses", re.I)


def _month_hint(question: str, slots: number_slots.Slots) -> str:
    """For a question that names months: which placeholders belong to them."""
    lines = []
    for month in [m for m in calc.MONTHS if m in _named_months(question)]:
        names = [n for n, s in slots.items() if _months_in(s.means) == {month} and not n.startswith((CALC_PREFIX, ECHO_PREFIX))]
        if names:
            lines.append(f"{month}: " + ", ".join("{" + n + "}" for n in names[:6]))
    return (" The placeholders for the months in the question are " + "; ".join(lines) + ".") if lines else ""


def _problem(parsed: dict | None, slots: number_slots.Slots, calc_errors: list[str], question: str,
             web: bool = False) -> str:
    """What was wrong with a reply, precisely, for the correction round."""
    if parsed is None:
        return "your reply was not exactly one JSON object in the required format"
    hint = _month_hint(question, slots)
    if calc_errors:
        return "these calculations can't be used: " + "; ".join(calc_errors) + f". {CALC_RULES}" + hint
    mismatch = unit_mismatch(parsed, slots) or month_mismatch(parsed, slots)
    if mismatch:
        return f"{mismatch}; use the placeholder whose meaning matches your sentence" + hint
    texts = (parsed["key"], parsed["body"], parsed["step"] or "")
    if any("{quote_not_in_any_source}" in t for t in texts):
        return ("a quote you wrote is not word for word in any source in <web>. Copy the sentence exactly as it stands "
                "there, inside «…», or leave the figure out")
    unknown = [n for t in texts for n in number_slots.PLACEHOLDER.findall(t) if n not in slots]
    if unknown:
        return ("these placeholders don't exist or the calculation was rejected: " + ", ".join("{" + n + "}" for n in unknown[:5])
                + ". Use only placeholders from <figures>" + hint)
    return ("you wrote these figures yourself: " + ", ".join(direct_figures(parsed) or ["?"])
            + ". Never write a figure, not even one from the list and never one you calculated in your head. "
            "Replace each one with the placeholder from <figures> that means it, or with a calculation of "
            "placeholders such as {= a + b} that the bank computes, or leave it out" + hint
            + (". Never write a figure from <web> yourself: put the id of the sentence that states it into \"quotes\" "
               "(e.g. [\"1.2\"]); the bank shows that sentence word for word. If no source gives the figure for their "
               "case (e.g. their own tax), answer without a figure" if web else ""))


OTHER_PERIOD = re.compile(
    r"\b(average|avg|per month|a month|monthly|durchschnitt\w*|im schnitt|pro monat|monatlich|this year|dieses jahr|"
    r"per year|a year|yearly|pro jahr|jährlich|in total|insgesamt|together|zusammen|"
    r"last (?:\w+ )?(?:two|three|four|five|six|twelve|\d+) (?:full )?months|"
    r"letzten (?:\w+ )?(?:zwei|drei|vier|fünf|sechs|zwölf|\d+) (?:vollen )?monat\w*)\b", re.I)


def asks_other_period(question: str, f: dict) -> bool:
    """The fixed spending answer is about last month: a question about an average, several months, a year or another
    named month needs a different figure (live, "average over three months" got last month's total)."""
    if OTHER_PERIOD.search(question):
        return True
    named = _named_months(question)
    last = f["categories"]["last_month"]["label"]
    return bool(named) and (not last or calc.MONTHS[int(last[5:7]) - 1] not in named or len(named) > 1)


async def answer(messages: list[dict], f: dict, profile: dict, calm: bool = False, web_step: dict | None = None) -> dict:
    question = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")[:1000]
    if is_advice_request(question):  # guardrail first: no investment advice, with or without a model
        return await _exact_reply(advice_answer(f), question, "advice")
    intent = detect_intent(question, f)
    exact = exact_answer(intent, f, question)
    # Reliability first: a question we can answer exactly gets the exact answer. Apertus answers everything else.
    if exact["text"] and intent == "spending" and not _category_in(question) and asks_other_period(question, f):
        exact = {"text": None, "links": exact["links"]}  # a period the fixed answer doesn't cover: Apertus with the totals
    # General knowledge (laws, limits, prices, current rates): a web search without any customer data (websearch.py).
    # When Apertus decides a search is needed, it wins over a fixed answer: live, "Was kostet ein Tesla Model Y?" got
    # the fixed goal answer and "Steuern … mit 84500 Lohn" the payday answer, because of a keyword ("Tesla", "Lohn").
    # Whether the web was searched is decided before (main.web_step): only with the customer's consent, for exactly
    # the words they approved. Here only its outcome: results to answer from, or a note what happened.
    web, web_status = (web_step or {}).get("web"), (web_step or {}).get("status", "not_needed")
    if web:
        exact = {"text": None, "links": exact["links"]}  # the general answer, with their own figures alongside
    if exact["text"]:
        return await _exact_reply(exact, question, intent)

    if not llm.ENABLED:
        return _message("I can answer that once Apertus, the bank's own AI, is connected.",
                        "Right now I can tell you exactly about your bills, your money until payday, your spending"
                        + (", your goal" if f.get("dream") else "") + " and what needs attention.",
                        source="facts", suggestions=suggestions(f, profile))

    picked = memory.relevant(f, profile, question)  # the memories that fit this question best
    known = {m["id"]: m for m in picked}
    slots = chat_slots(f, question, calm)
    system = SYSTEM.format(
        tone=llm.TONE_GUIDE["reassuring" if calm else tone_of(profile)], calm=CALM_RULE if calm else "",
        situation=_situation(f, question), figures=_slot_lines(slots),
        memories="\n".join(f"- [{m['id']}] {m['text']}" for m in picked) or "(none yet)")
    if web and web.get("document"):  # an uploaded document as the source (documents.ask_apertus)
        system += DOC_RULES.format(name=web["document"]) + "\n<web>\n" + websearch.prompt_block(web["query"], web["results"], web["document"]) + "\n</web>"
    elif web:
        system += websearch.WEB_RULES + "\n<web>\n" + websearch.prompt_block(web["query"], web["results"]) + "\n</web>"
    else:
        system += websearch.status_note(web_status, websearch.ENABLED)
    web_results = web["results"] if web else None
    options = websearch.quote_options(web_results, whole=bool(web.get("document"))) if web else {}

    def quotes_of(m: dict | None) -> list[dict]:
        """The source sentences Apertus picked, word for word (their figures never pass through its own wording)."""
        return [options[i] for i in dict.fromkeys((m or {}).get("quotes") or []) if i in options]
    history = [{"role": m["role"], "content": str(m["content"])[:1500]} for m in messages[-8:]
               if m.get("role") in ("user", "assistant") and m.get("content")]

    raw = await _ask(system, history)
    if not raw:
        return _message("Sorry, I couldn't reach Apertus just now.", "Please try again in a moment.", source="error")
    base_slots = slots
    parsed, slots, calc_errors = _prepare(raw, base_slots, question, web_results)
    msg = _fill(parsed, slots) if parsed else None  # figures copied from the list are not accepted: their place is unknown
    claims_no_web = bool(msg and NO_WEB_CLAIM.search(_all_text(msg)))
    formal = bool(msg and FORMAL.search(_all_text(msg)))  # "Prüfen Sie …" next to "du" elsewhere: one form only
    if claims_no_web or formal:
        msg = None
    corrected, conversation = False, [{"role": "assistant", "content": raw}]
    unreadable = parsed is None  # the last reply wasn't one JSON object; `parsed` stays the last readable one
    for _ in range(MAX_CORRECTIONS):  # correction rounds, each naming the problem precisely
        if msg is not None:
            break
        problem = ("you addressed the customer formally (Sie, Ihnen, Ihr). In German the TrustRoom always says du: "
                   "write the same answer with du, dich, dir, dein" if formal and not claims_no_web else
                   ("you wrote about what you can't do (search the web, give figures). Don't: the bank DID search the web "
                    "for you, the results are in <web>. Answer from them and put the ids of the sentences you rely on into "
                    "\"quotes\"; if no source gives a figure for their case, answer without one") if claims_no_web and web else
                   ("you wrote about what you can't do or about your rules (figures, placeholders, the web). Don't talk "
                    "about that: just answer the question with the placeholders you have") if claims_no_web else _problem(None if unreadable else parsed, slots, calc_errors, question, bool(web)))
        check = {"role": "user", "content": f"Check: {problem}. "
                                            "Reply again, following all rules and the format exactly."}
        retry_raw = await _ask(system, history, conversation + [check])
        conversation += [check, {"role": "assistant", "content": retry_raw}]
        retry, retry_slots, retry_errors = _prepare(retry_raw, base_slots, question, web_results)
        if retry is None:
            unreadable = True
            if parsed is None and retry_raw:
                raw = retry_raw  # nothing readable yet: the last resort reads the latest text
            continue
        unreadable = False
        parsed, slots, calc_errors = retry, retry_slots, retry_errors
        msg = _fill(parsed, slots)
        claims_no_web = bool(msg and NO_WEB_CLAIM.search(_all_text(msg)))
        formal = bool(msg and FORMAL.search(_all_text(msg)))
        if claims_no_web or formal:
            msg = None
        corrected = msg is not None
    checked = msg is not None
    if msg is None:  # last resort: keep only the sentences whose figures are all checked; never show an unchecked one
        if parsed is None:
            text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
            if "{" in text and '"key"' in text:  # unreadable JSON: never show it to the customer
                return _message("Sorry, I couldn't put that into words properly.", "Please ask me again, maybe a bit differently.",
                                source="error", suggestions=suggestions(f, profile))
            key, body = split_key(text)
            parsed, slots = echo_question({"key": key, "body": body, "step": None, "memories_used": [], "remember": []},
                                          question, slots)
            parsed, slots = echo_web(parsed, web_results, slots)
        msg, dropped = keep_checked(parsed, slots)
        if msg is None and web and quotes_of(parsed):  # its own words failed the checks, its picks are real sentences
            german = lang.german(question)
            return _message("Das sagen die Quellen." if german else "Here is what the sources say.", "", source="apertus", intent=intent, checked=True,
                            suggestions=suggestions(f, profile), web=_web_public(web), quotes=quotes_of(parsed))
        if msg is None and web and not web.get("document"):  # Apertus picked nothing: the sentences that match the question best
            picked = websearch.keyword_quotes(question, list(options.values()))
            if picked:
                german = lang.german(question)
                return _message("Das sagen die Quellen, wörtlich:" if german else "Here is what the sources say, word for word:", "",
                                source="apertus", intent=intent, checked=True, suggestions=suggestions(f, profile),
                                web=_web_public(web), quotes=picked)
        if msg is None and web:  # sources exist, but no figure could be checked: say so, point to them
            german = lang.german(question)
            return _message("Ich habe Quellen gefunden, kann die Zahlen daraus aber nicht sicher genug wiedergeben." if german
                            else "I found sources, but I couldn't check the figures well enough to quote them.",
                            "Schau dir die Quellen unten an; die Bank hat für dich gesucht." if german
                            else "Have a look at the sources below; they come from the search the bank ran for you.",
                            source="apertus", intent=intent, checked=False, suggestions=suggestions(f, profile),
                            web=_web_public(web))
        if msg is None:
            german = lang.german(question)
            return _message("Das kann ich dir gerade nicht sicher beantworten." if german else "I can't answer that reliably yet.",
                            "Ich konnte nicht jede Zahl meiner Antwort mit deinen Daten prüfen, und raten will ich nicht. "
                            "Frag gern etwas anders, zum Beispiel zu einem Monat oder einem Konto." if german else
                            "I couldn't check every figure of my answer against your data, and I'd rather not guess. "
                            "Please ask a bit differently, for example about one month or one account.",
                            source="apertus", intent=intent, checked=False, suggestions=suggestions(f, profile),
                            web=_web_public(web))
        checked = True  # every figure left in it is checked
        if dropped:  # only checked sentences are shown, so the answer is right as it stands; the rest is logged, not shown
            print(f"chat: {dropped} sentence(s) left out, their figures could not be checked", flush=True)

    msg = _strip_raw(msg)  # nothing in curly braces ever reaches the customer
    if msg is None:
        return _message("Sorry, I couldn't put that into words properly.", "Please ask me again, maybe a bit differently.",
                        source="error", suggestions=suggestions(f, profile))
    used = [known[i] for i in msg.get("memories_used", []) if i in known]
    memory.record_usage(profile, [m["id"] for m in used])
    existing = [m["text"] for m in memory.all_memories(f, profile)]
    remember = [r.strip() for r in msg.get("remember", [])
                if 3 < len(r.strip()) <= 160 and "{" not in r and not _same_memory(r, existing)
                and llm.numbers_are_grounded(r, question)]  # never bank figures, only what the customer said
    extra = {"checked": checked, "corrected": corrected, "figures": figures_in(_all_text(msg), slots), "web": _web_public(web),
             "quotes": quotes_of(msg),
             "memories_used": [{"id": m["id"], "text": m["text"]} for m in used], "remember": remember}
    if msg.get("note"):
        extra["note"] = msg["note"]
    return _message(msg["key"], msg["body"], step=msg["step"], source="apertus", intent=intent, **extra)
