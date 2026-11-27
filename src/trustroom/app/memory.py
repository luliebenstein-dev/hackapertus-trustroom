"""Memories: what the TrustRoom knows about the customer, in plain sentences the customer can read and change.

Three kinds, all visible and editable in the Memory tab:
- "data":    derived from the customer's own accounts (salary, rent, regular income, goals, portfolio, …),
             each with a link to the bookings or page it comes from.
- "you" / "learned": from the profile (what the customer told us in the questions, what we learned from usage).
- "import":  memories the customer brought from another AI assistant (ChatGPT, Claude, Gemini, …).

Edits and deletions of derived memories are stored as overrides in the profile, so a correction survives the
next recalculation. Memories give the chat (Apertus) context; the numbers in the TrustRoom itself always come
from the accounts, never from a memory.
"""

from __future__ import annotations

import json
import re
import uuid

from .insights import _fmt_chf, _fmt_day, _d
from .layout import MODULES, engagement_norm
from .profile import TOPICS, mode_of, now, tone_of

ASSET_CLASS_EN = {"Aktien": "equities", "Obligationen": "bonds", "Immobilien": "real estate",
                  "Rohstoffe": "commodities", "Liquidität": "cash", "Edelmetalle": "precious metals"}
MAX_OWN = 300
MAX_TEXT = 500

FINANCE_WORDS = (
    "money", "salary", "income", "save", "saving", "budget", "invest", "stock", "etf", "bank", "loan", "mortgage",
    "rent", "car", "house", "home", "flat", "apartment", "child", "kid", "daughter", "son", "family", "partner",
    "wife", "husband", "married", "single", "job", "work", "employ", "spend", "debt", "credit", "goal", "retire",
    "pension", "insurance", "tax", "trip", "travel", "holiday", "vacation", "wedding", "study", "student", "chf",
    "franc", "euro", "price", "cost", "pay", "bill", "geld", "lohn", "gehalt", "sparen", "miete", "kinder", "kind",
    "tochter", "sohn", "familie", "hypothek", "steuer", "schulden", "kredit", "rente", "ferien", "reise", "auto",
    "wohnung", "versicherung", "arbeit", "beruf", "buy", "afford", "purchase", "kaufen", "leisten", "porsche",
    "bmw", "tesla", "mortgage", "lives in", "wohnt", "renovat", "kitchen", "move", "moving", "umzug", "wedding",
    "hochzeit", "baby", "pregnan",
)


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _months_label(ym: str | None) -> str:
    return _d(ym + "-01").strftime("%B %Y") if ym else ""


def derived(facts: dict, profile: dict) -> list[dict]:
    """Memories computed from the accounts and the profile (recomputed on every request)."""
    out: list[dict] = []
    today = _d(facts["today"])

    def add(mid: str, source: str, topic: str, text: str, path: str | None = None) -> None:
        out.append({"id": mid, "source": source, "topic": topic, "text": text, "path": path})

    p = facts.get("payday")
    if p:
        add("data:salary", "data", "Income",
            f"Your salary of about {_fmt_chf(p['last_amount'])} from {p['employer']} arrives around the "
            f"{_ordinal(_d(p['last_date']).day)} of each month.", f"/movements?ids={p['last_booking_id']}")
    for m in facts.get("missing_income", []):
        add(f"data:income:{m['payer']}", "data", "Income",
            f"You usually receive {_fmt_chf(m['usual_amount'])} a month from {m['payer']}.",
            f"/movements?ids={m['last_booking_id']}")
    rent = next((u for u in facts["upcoming_30"] if re.search(r"miete|rent", u.get("description") or "", re.I)), None)
    if rent:
        add("data:rent", "data", "Home",
            f"Your rent of {_fmt_chf(rent['amount'])} goes to {rent['payee']} by standing order.", "/standing-orders")
    everyday = [r for r in facts["categories"]["last_3_months"]["rows"]
                if r["category"] in ("Groceries", "Eating out", "Shopping", "Leisure & travel")][:2]
    if everyday:
        parts = " and ".join(f"{r['category'].lower()} (about {_fmt_chf(r['monthly_avg'])} a month)" for r in everyday)
        add("data:everyday", "data", "Spending", f"Your biggest everyday costs are {parts}.", everyday[0]["path"])
    k = facts["kpis"]
    if k.get("savings_rate_12m") is not None:
        rate = k["savings_rate_12m"]
        add("data:savings-rate", "data", "Spending",
            f"Over the last 12 months you kept {round(rate * 100)}% of your income."
            if rate >= 0 else "Over the last 12 months you spent a little more than you earned.")
    for g in facts["goals"]:
        add(f"data:goal:{g['account_id']}", "data", "Saving",
            f"You're saving towards “{g['label']}” on {g['account_name']} ({_fmt_chf(g['current'])} so far).", g["path"])
    inst = next((a for a in facts["alerts"] if a["id"].startswith("instalment")), None)
    if inst:
        add("data:instalment", "data", "Loans", inst["title"] + ".", "/payments?tab=pending")
    pf = facts.get("portfolio")
    if pf:
        top = max(pf["allocation"].get("asset_class") or [{"label": "", "weight_pct": 0}], key=lambda r: r["weight_pct"])
        add("data:portfolio", "data", "Investing",
            f"You invest through a portfolio worth {_fmt_chf(pf['value'])}"
            + (f", mostly {ASSET_CLASS_EN.get(top['label'], top['label'])} ({round(top['weight_pct'])}%)."
               if top["label"] else "."), pf["path"])
    loans = facts.get("loans")
    if loans:
        t = loans["tranches"][0]
        add("data:mortgage", "data", "Home",
            f"Your mortgage totals {_fmt_chf(loans['total'])}; the next tranche renews on "
            f"{_fmt_day(t['maturity_date'], today)}.", t["path"])
    kids = facts["customer"].get("children")
    if kids:
        add("data:family", "data", "Family", f"From your bank profile: {kids}.")

    # From the profile: what the customer told us, and what the TrustRoom learned.
    answers = profile.get("answers") or {}
    if profile.get("onboarded"):
        view = {"simple": "a calm, simple view", "balanced": "a clear overview with key numbers",
                "detailed": "all the details and charts"}[mode_of(profile.get("detail", 0.5))]
        tone = {"reassuring": "calm and simple", "factual": "short and factual", "expert": "precise"}.get(tone_of(profile), "")
        add("you:view", "you", "Preferences", f"You prefer {view}, and words that are {tone}.")
        if profile.get("focus"):
            add("you:topics", "you", "Preferences",
                "What's on your mind: " + ", ".join(TOPICS[t].lower() for t in profile["focus"] if t in TOPICS) + ".")
    goal = profile.get("goal")
    if goal:
        add("you:goal", "you", "Saving",
            f"You're saving for: {goal['name']}, {_fmt_chf(goal['target'])}"
            + (f" by {_months_label(goal['target_date'])}." if goal.get("target_date") else "."))
    if answers.get("free_text"):
        add("you:note", "you", "About you", f"You told us: “{answers['free_text'][:300]}”")
    for module_id, entry in (profile.get("engagement") or {}).items():
        if module_id in MODULES and engagement_norm(profile, module_id) > 0.4:
            add(f"learned:{module_id}", "learned", "Habits", f"You often look at “{MODULES[module_id].title}”.")
    return out


def all_memories(facts: dict, profile: dict) -> list[dict]:
    """Derived memories with the customer's edits applied, plus their own and imported ones."""
    edits = profile.get("memory_edits") or {}
    items = []
    for m in derived(facts, profile):
        e = edits.get(m["id"]) or {}
        if e.get("deleted"):
            continue
        items.append(m | {"edited": "text" in e, "text": e.get("text", m["text"]), "editable": True})
    for m in profile.get("memories") or []:
        items.append({"id": m["id"], "source": m["source"], "topic": m.get("topic") or "Other", "text": m["text"],
                      "origin": m.get("origin"), "created": m.get("created"), "path": None, "edited": False,
                      "editable": True})
    usage = profile.get("memory_usage") or {}
    for m in items:  # how often the chat (Apertus) used each memory: visible in the Memory tab
        u = usage.get(m["id"]) or {}
        m["used"], m["last_used"] = u.get("count", 0), u.get("last")
    return items


_WORD = re.compile(r"[a-zäöüéèàç]{4,}")


def relevant(facts: dict, profile: dict, question: str, k: int = 10) -> list[dict]:
    """The memories that fit a question best: shared words (by stem), the customer's own words first."""
    items = all_memories(facts, profile)
    if len(items) <= k:
        return items
    asked = {w[:5] for w in _WORD.findall(question.lower())}
    bonus = {"chat": 1.5, "you": 1.0, "import": 1.0, "learned": 0.3, "data": 0.0}

    def score(m: dict) -> float:
        words = {w[:5] for w in _WORD.findall(m["text"].lower())}
        return 3 * len(asked & words) + bonus.get(m["source"], 0) + 0.1 * min(m.get("used", 0), 10)
    return sorted(items, key=score, reverse=True)[:k]


def record_usage(profile: dict, ids: list[str]) -> None:
    usage = profile.setdefault("memory_usage", {})
    for memory_id in ids:
        entry = usage.setdefault(memory_id, {"count": 0, "last": None})
        entry["count"] += 1
        entry["last"] = now()


def deleted_count(facts: dict, profile: dict) -> int:
    ids = {m["id"] for m in derived(facts, profile)}
    return sum(1 for k, v in (profile.get("memory_edits") or {}).items() if v.get("deleted") and k in ids)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:MAX_TEXT]


def add(profile: dict, text: str, source: str = "you", origin: str | None = None) -> dict | None:
    text = _clean(text)
    if not text:
        return None
    own = profile.setdefault("memories", [])
    if len(own) >= MAX_OWN:
        return None
    item = {"id": f"m-{uuid.uuid4().hex[:10]}", "source": source, "text": text, "created": now(),
            "topic": {"import": "Imported", "chat": "From our chats"}.get(source, "Your notes"),
            **({"origin": origin} if origin else {})}
    own.append(item)
    return item


def edit(profile: dict, memory_id: str, text: str, facts: dict) -> bool:
    text = _clean(text)
    if not text:
        return False
    for m in profile.get("memories") or []:
        if m["id"] == memory_id:
            m["text"] = text
            return True
    if memory_id in {m["id"] for m in derived(facts, profile)}:
        profile.setdefault("memory_edits", {})[memory_id] = {"text": text}
        return True
    return False


def delete(profile: dict, memory_id: str, facts: dict) -> bool:
    own = profile.get("memories") or []
    if any(m["id"] == memory_id for m in own):
        profile["memories"] = [m for m in own if m["id"] != memory_id]
        return True
    if memory_id in {m["id"] for m in derived(facts, profile)}:
        profile.setdefault("memory_edits", {})[memory_id] = {"deleted": True}
        return True
    return False


def restore(profile: dict) -> None:
    """Bring back derived memories the customer deleted, and undo their edits."""
    profile["memory_edits"] = {}


# --- Import from another AI assistant ------------------------------------------------------------

def guess_origin(text: str, filename: str = "") -> str:
    probe = f"{filename} {text[:2000]}".lower()
    for key, name in (("chatgpt", "ChatGPT"), ("openai", "ChatGPT"), ("claude", "Claude"), ("anthropic", "Claude"),
                      ("gemini", "Gemini"), ("copilot", "Copilot"), ("mistral", "Le Chat")):
        if key in probe:
            return name
    return "another AI assistant"


def _from_json(data) -> list[str]:
    if isinstance(data, dict):
        for key in ("memories", "memory", "items", "data", "entries", "facts"):
            if key in data:
                return _from_json(data[key])
        return [str(v) for v in data.values() if isinstance(v, str)]
    if isinstance(data, list):
        out = []
        for entry in data:
            if isinstance(entry, str):
                out.append(entry)
            elif isinstance(entry, dict):
                value = next((entry[k] for k in ("content", "text", "memory", "value", "fact") if isinstance(entry.get(k), str)), None)
                if value:
                    out.append(value)
        return out
    return []


def parse_import(text: str) -> list[str]:
    """Memories from an export: JSON (list / {memories: [...]}) or text with one memory per line or bullet."""
    text = (text or "")[:200_000]
    lines: list[str] = []
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        parsed = None
    if isinstance(parsed, (list, dict)):
        lines = _from_json(parsed)
    else:
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or set(line) <= set("-=*_|"):
                continue
            line = re.sub(r"^(?:[-*•·]|\d+[.)])\s+", "", line).strip()
            if line.endswith(":") and len(line) < 60:
                continue  # a heading such as "ChatGPT memory:"
            lines.append(line)
    seen, out = set(), []
    for line in lines:
        clean = _clean(line)
        if len(clean) >= 4 and clean.lower() not in seen:
            seen.add(clean.lower())
            out.append(clean)
    return out[:200]


def is_relevant(text: str) -> bool:
    t = text.lower()
    return any(re.search(rf"\b{re.escape(w)}", t) for w in FINANCE_WORDS)


def preview(text: str, filename: str = "") -> dict:
    items = [{"text": t, "relevant": is_relevant(t)} for t in parse_import(text)]
    return {"origin": guess_origin(text, filename), "items": items}


def for_chat(facts: dict, profile: dict) -> list[str]:
    """What the chat model may use as background (never as a source for numbers)."""
    return [f"[{m['source']}] {m['text']}" for m in all_memories(facts, profile)][:80]
