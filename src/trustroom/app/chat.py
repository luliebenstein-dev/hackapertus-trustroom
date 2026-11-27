"""The chat next to the TrustRoom: a light way to ask about one's own finances.

Every answer is grounded in the facts from insights.py:
- Known questions (payday, bills, spending, goal, portfolio, mortgage, …) get an exact answer built directly
  from the facts, with links to the underlying bookings. This works without any model.
- With Apertus configured, Apertus answers in the customer's tone from a compact facts summary. The number
  guard checks its reply; if it contains figures we can't find in the data, the exact answer is shown instead.
"""

from __future__ import annotations

import json
import re

from . import llm, memory
from .profile import tone_of
from .insights import _fmt_chf, _fmt_day, _d

INTENTS: list[tuple[str, tuple[str, ...]]] = [
    ("dream", ("car", "auto", "sportwagen", "sports", "my goal", "mein ziel", "dream", "traum", "save for", "sparen für",
               "how long until", "wie lange")),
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


def exact_answer(intent: str | None, f: dict) -> dict:
    """Text + links, computed only from the facts."""
    today = _d(f["today"])
    ml = f["money_left"]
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
        t = L["tranches"][0]
        return {"text": (f"Your mortgage totals {_fmt_chf(L['total'])} in {len(L['tranches'])} tranches, about "
                         f"{_fmt_chf(L['annual_interest'])} interest a year. The next one to renew: {t['product']} "
                         f"({_fmt_chf(t['balance'])} at {t['rate']}%) on {_fmt_day(t['maturity_date'], today)}."),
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
                "exactly as written (also CHF and the ' separators), keep line breaks and bullet points. "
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


async def _exact_reply(exact: dict, question: str, intent: str | None) -> dict:
    """Known questions: the exact answer from the data; Apertus only translates it if the customer didn't write English."""
    reply = exact | {"source": "facts", "intent": intent}
    if llm.ENABLED and NON_ENGLISH.search(question):
        translated = await _translate(exact["text"], question)
        if translated:
            reply |= {"text": translated, "translated": True}
    return reply


async def answer(messages: list[dict], f: dict, profile: dict) -> dict:
    question = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")[:1000]
    if is_advice_request(question):  # guardrail first: no investment advice, with or without a model
        return await _exact_reply(advice_answer(f), question, "advice")
    intent = detect_intent(question, f)
    exact = exact_answer(intent, f)
    # Reliability first: a question we can answer exactly gets the exact answer (the model could pair the right
    # numbers wrongly, e.g. a monthly amount with the wrong date). Apertus answers everything else.
    if exact["text"]:
        return await _exact_reply(exact, question, intent)

    if not llm.ENABLED:
        if exact["text"]:
            return exact | {"source": "facts", "intent": intent}
        return {"text": ("I can answer that once Apertus, the bank's own AI, is connected. Right now I can tell you "
                         "exactly about your bills, your money until payday, your spending"
                         + (", your goal" if f.get("dream") else "") + " and what needs attention."),
                "links": [], "source": "facts", "intent": None, "suggestions": suggestions(f, profile)}

    context = json.dumps(_context(f), ensure_ascii=False)
    tone = llm.TONE_GUIDE[tone_of(profile)]
    system = (
        "You are the chat in the customer's TrustRoom, a private space inside their e-banking. "
        f"Style: {tone} Keep answers short (at most 4 sentences or a short list). "
        "Answer in the language of the customer's last message. "
        "Use ONLY the facts below; every amount you mention must come from them. If the facts don't cover the "
        "question, say so honestly. Never invent numbers. No investment advice: never say whether to buy, sell or "
        "change investments or their mix. Never suggest new loans or credit; "
        "for debt problems point to free counselling (Budgetberatung Schweiz, Schuldenberatung Schweiz).\n"
        f"Facts (JSON): {context}"
    )
    notes = memory.for_chat(f, profile)
    if notes:
        system += ("\nMemories about the customer (background only, written or approved by the customer; "
                   "never use them as a source for amounts):\n" + "\n".join(f"- {n}" for n in notes))
    history = [{"role": m["role"], "content": str(m["content"])[:1500]} for m in messages[-8:]
               if m.get("role") in ("user", "assistant") and m.get("content")]
    try:
        response = await llm._client.chat.completions.create(model=llm.LLM_NAME, temperature=0.2, max_tokens=350,
                                                              messages=[{"role": "system", "content": system}, *history])
        text = (response.choices[0].message.content or "").strip()
    except Exception as error:  # noqa: BLE001
        print(f"chat failed: {error}", flush=True)
        text = ""
    if not text:
        return (exact | {"source": "facts", "intent": intent}) if exact["text"] else {
            "text": "Sorry, I couldn't reach Apertus just now. Please try again.", "links": [], "source": "error"}
    # Numbers the customer mentioned themselves (e.g. "a jacket for 80 francs") are allowed too.
    source = context + " " + (exact["text"] or "") + " " + question
    missing = _ungrounded(text, source)
    corrected = False
    if missing:  # one correction round: tell Apertus exactly which figures it can't use
        shown = ", ".join(f"{n:g}" for n in missing[:6])
        try:
            response = await llm._client.chat.completions.create(
                model=llm.LLM_NAME, temperature=0.1, max_tokens=350,
                messages=[{"role": "system", "content": system}, *history, {"role": "assistant", "content": text},
                          {"role": "user", "content": (
                              f"Check: these figures in your answer are not in my data: {shown}. Answer again using only "
                              "figures that appear in the facts. If something would need a calculation, say it in "
                              "words without a number.")}])
            retry = (response.choices[0].message.content or "").strip()
        except Exception as error:  # noqa: BLE001
            print(f"chat retry failed: {error}", flush=True)
            retry = ""
        if retry and not _ungrounded(retry, source):
            text, missing, corrected = retry, [], True
    if not missing:
        return {"text": text, "links": exact["links"], "source": "apertus", "checked": True, "intent": intent,
                "corrected": corrected}
    if exact["text"]:
        return exact | {"source": "facts", "intent": intent,
                        "note": "Apertus' answer contained figures I couldn't verify, so here are the exact numbers."}
    return {"text": text, "links": [], "source": "apertus", "checked": False, "intent": intent,
            "note": "Some figures in this answer could not be checked against your data."}

