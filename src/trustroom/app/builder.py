"""Apertus builds the homeowner's TrustRoom from a short survey.

    survey (questions())   a few questions to tap, the suggestions taken from the customer's own situation
        │                  (a tranche that ends soon, a leasing contract, children's costs, a house reserve),
        │                  each with room for their own words
        ▼
    build()               Apertus gets the answers and a catalogue of building blocks (what each shows, how heavy
        │                  it is, which sizes fit) and returns the plan: the tabs, the blocks on each, their size and
        │                  order, one sentence per tab and a reason per block.
        ▼
    check()               the code only checks: known blocks, each once, allowed sizes, the open points from the
        │                  bank on the first tab, what the customer excluded left out, no figures in Apertus' words.
        │                  Mistakes go back to Apertus once (a correction round); what is still wrong is repaired.
        ▼
    the browser            renders each block from the bank's facts (homeowner.js, BLOCKS). Apertus never writes
                           an amount: it decides what is shown, not what the numbers are.

Without Apertus (not configured, not reachable, no usable plan twice) the same answers are turned into a room by
rules, and the page says so: "built by rules, Apertus was not reachable".
"""
from __future__ import annotations

import json
import re
import time

from . import llm

# --- the catalogue ----------------------------------------------------------------------------------------------

BLOCKS: dict[str, dict] = {
    "key_figures": {"title": "Key figures", "kind": "figures", "weight": 1, "sizes": [12], "topics": ["overview"],
                    "shows": "a row of headline tiles: liquidity, mortgage, interest a month, savings rate, house reserve, cushion"},
    "actions": {"title": "What needs attention", "kind": "list", "weight": 1, "sizes": [4, 5, 6, 12], "topics": ["overview"],
                "shows": "the open points the bank found, each with its next step and a button"},
    "decision": {"title": "Your renewal decision", "kind": "summary", "weight": 2, "sizes": [8, 12], "topics": ["renewal", "mortgage"],
                 "shows": "the tranche that ends next, the days left, the four steps to renew; at size 12 also the advisor and a summary to copy, at size 8 a compact version"},
    "money_left": {"title": "Until payday", "kind": "figures", "weight": 1, "sizes": [4, 5, 6], "topics": ["budget", "bills"],
                   "shows": "what is left until payday after the scheduled bills, per day"},
    "upcoming": {"title": "Upcoming payments", "kind": "list", "weight": 1, "sizes": [6, 7, 8, 12], "topics": ["bills"],
                 "shows": "the bills and standing orders of the coming month"},
    "cashflow": {"title": "Money in and out", "kind": "chart", "weight": 2, "sizes": [7, 8, 12], "topics": ["budget"],
                 "shows": "a bar chart of income and spending for the last year, month by month, with what was kept"},
    "month_apart": {"title": "A month taken apart", "kind": "chart", "weight": 2, "sizes": [6, 7, 12], "topics": ["budget", "categories"],
                    "shows": "a waterfall from income to what was kept, category by category, for one month"},
    "where_it_goes": {"title": "Where it goes", "kind": "chart", "weight": 2, "sizes": [5, 6, 12], "topics": ["categories", "kids"],
                      "shows": "the spending categories per month as bars, against the year before"},
    "heatmap": {"title": "The year at a glance", "kind": "chart", "weight": 3, "sizes": [12], "topics": ["categories"],
                "shows": "a heatmap: categories by month, to spot expensive months"},
    "budget_figures": {"title": "Family budget figures", "kind": "figures", "weight": 1, "sizes": [12], "topics": ["budget", "kids", "leasing"],
                       "shows": "tiles: in and out a month, kept over the year, fixed costs, when the leasing ends, what the kids cost"},
    "mortgage_figures": {"title": "Mortgage figures", "kind": "figures", "weight": 1, "sizes": [12], "topics": ["mortgage"],
                         "shows": "tiles: the whole mortgage, interest a year, average rate, loan-to-value"},
    "rate_calculator": {"title": "What if the rate changes", "kind": "tool", "weight": 2, "sizes": [5, 6, 7, 12], "topics": ["renewal", "mortgage"],
                        "shows": "a slider: the renewed tranche at another rate, cost a month and a year"},
    "paydown": {"title": "Pay some of it down", "kind": "tool", "weight": 2, "sizes": [5, 6, 7, 12], "topics": ["renewal", "reserves"],
                "shows": "a slider: paying part of the tranche from savings, interest saved and reserve left"},
    "offers": {"title": "Compare your offers", "kind": "tool", "weight": 2, "sizes": [6, 7, 12], "topics": ["renewal"],
               "shows": "the renewal offers side by side for the same amount; filled from an uploaded offer"},
    "stress_test": {"title": "Stress test", "kind": "chart", "weight": 2, "sizes": [5, 6, 12], "topics": ["mortgage", "worst_case"],
                    "shows": "the whole mortgage at higher rates, up to the rate banks test affordability with"},
    "tranches": {"title": "Your tranches over time", "kind": "chart", "weight": 2, "sizes": [8, 12], "topics": ["mortgage", "renewal"],
                 "shows": "a timeline of the tranches and when each ends, with a sortable table on request"},
    "reserve_figures": {"title": "Reserve figures", "kind": "figures", "weight": 1, "sizes": [12], "topics": ["reserves", "pension"],
                        "shows": "tiles: liquidity, each savings account, the pillar 3a account, cushion in months of fixed costs"},
    "savings_chart": {"title": "Savings over two years", "kind": "chart", "weight": 2, "sizes": [7, 8, 12], "topics": ["reserves", "pension"],
                      "shows": "a stacked area chart of cash, savings and pillar 3a over two years"},
    "goals": {"title": "Savings goals", "kind": "list", "weight": 1, "sizes": [4, 5, 6], "topics": ["reserves"],
              "shows": "each savings goal with its progress bar"},
    "accounts": {"title": "Accounts", "kind": "table", "weight": 1, "sizes": [6, 12], "topics": ["reserves", "pension"],
                 "shows": "all accounts with purpose, balance and share, sortable"},
}
ICONS = ("home", "house", "receipt", "shield", "trend", "calendar", "chart", "sun")
MAX_TABS, MAX_PER_TAB = 5, 8
EXCLUDE_KIND = {"no_tools": {"tool"}, "no_tables": {"table"}}
STYLE_KIND = {"charts": "chart", "tables": "table", "figures": "figures", "tools": "tool"}
AMOUNT_RANGE = {"essentials": (4, 9), "overview": (8, 14), "lots": (13, 20)}  # blocks in the whole room
EXCLUDE_BLOCK = {"no_stress": {"stress_test"}, "no_heatmap": {"heatmap"}}
_DIGIT = re.compile(r"\d")


def available(facts: dict) -> list[str]:
    loans, goals = bool((facts.get("loans") or {}).get("tranches")), bool(facts.get("goals"))
    out = []
    for bid in BLOCKS:
        if bid in ("decision", "rate_calculator", "paydown", "offers", "stress_test", "tranches", "mortgage_figures") and not loans:
            continue
        if bid == "goals" and not goals:
            continue
        if bid == "money_left" and not facts.get("payday"):
            continue
        out.append(bid)
    return out


# --- the survey -------------------------------------------------------------------------------------------------

_EN_M = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _situation(facts: dict) -> dict:
    """What the survey can suggest, from the data (no amounts needed)."""
    loans = facts.get("loans") or {}
    tranches = sorted((t for t in loans.get("tranches") or [] if t.get("maturity_date")), key=lambda t: t["maturity_date"])
    nxt = tranches[0] if tranches else None
    months = [m for m in facts.get("months") or [] if not m["partial"]][-12:]
    kids = sum(m["by_cat"].get("Kids & family", 0) for m in months) > 0
    leasing = any(str(a.get("id", "")).startswith("instalment-") for a in facts.get("alerts") or [])
    open_points = [a for a in facts.get("alerts") or [] if a["severity"] in ("urgent", "attention")]
    return {"next_tranche": nxt, "tranches": len(loans.get("tranches") or []), "kids": kids, "leasing": leasing,
            "goals": [g.get("label") or g.get("account_name") for g in facts.get("goals") or []],
            "pillar3a": bool((facts.get("kpis") or {}).get("pillar3a")), "open": len(open_points),
            "urgent": sum(1 for a in open_points if a["severity"] == "urgent")}


def questions(facts: dict) -> list[dict]:
    s = _situation(facts)
    t = s["next_tranche"]
    focus = []
    if t:
        ends = f"{_EN_M[int(t['maturity_date'][5:7]) - 1]} {t['maturity_date'][:4]}"
        focus.append({"id": "renewal", "label": f"Renewing the {t['product']} (ends {ends})"})
        focus.append({"id": "mortgage", "label": "Understanding the whole mortgage"})
    focus.append({"id": "budget", "label": "The family budget, in and out"})
    focus.append({"id": "categories", "label": "Where our money goes"})
    if s["kids"]:
        focus.append({"id": "kids", "label": "What the kids cost"})
    if s["leasing"]:
        focus.append({"id": "leasing", "label": "When the leasing ends"})
    if s["goals"]:
        focus.append({"id": "reserves", "label": f"Our reserves ({s['goals'][0]})"})
    if s["pillar3a"]:
        focus.append({"id": "pension", "label": "Pillar 3a"})
    focus.append({"id": "bills", "label": "Bills coming up"})
    return [
        {"id": "amount", "title": "How much do you want to see?", "multi": False,
         "options": [{"id": "essentials", "label": "Just the essentials", "hint": "one calm page, little to read"},
                     {"id": "overview", "label": "A clear overview", "hint": "the important things, some charts"},
                     {"id": "lots", "label": "Lots of charts and detail", "hint": "everything there is, tools included"}],
         "placeholder": "Or in your own words, e.g. 'only what I have to act on'"},
        {"id": "focus", "title": "What matters most to you right now?", "multi": True, "options": focus,
         "placeholder": "Something else? e.g. 'whether we can afford a new car next year'"},
        {"id": "style", "title": "How do you like your numbers?", "multi": True,
         "options": [{"id": "charts", "label": "As charts"}, {"id": "tables", "label": "In tables I can sort"},
                     {"id": "figures", "label": "A few big key figures"}, {"id": "tools", "label": "Tools to try out 'what if'"}],
         "placeholder": "e.g. 'no pie charts, I prefer bars'"},
        {"id": "exclude", "title": "Anything you'd rather not see?", "multi": True,
         "options": [{"id": "no_stress", "label": "Worst-case scenarios"}, {"id": "no_tools", "label": "Calculators and sliders"},
                     {"id": "no_tables", "label": "Long tables"}, {"id": "no_heatmap", "label": "Heatmaps"}],
         "placeholder": "e.g. 'nothing about pillar 3a'"},
        {"id": "note", "title": "Anything else Apertus should know?", "multi": True, "free_only": True,
         "options": [o for o in ({"id": "s1", "label": "We want to decide the renewal before Christmas"} if t else None,
                                 {"id": "s2", "label": "Keep the first page short"},
                                 {"id": "s3", "label": "My partner looks at this too, keep it simple"},
                                 {"id": "s4", "label": "I check it once a week"}) if o],
         "placeholder": "Write what you'd like, in your own words"},
    ]


def clean_answers(raw: dict, facts: dict) -> dict:
    """Only known question ids and options; own words trimmed."""
    out = {}
    qs = {q["id"]: q for q in questions(facts)}
    for qid, q in qs.items():
        a = (raw or {}).get(qid) or {}
        ids = {o["id"] for o in q["options"] if o}
        picked = [p for p in (a.get("picked") or []) if isinstance(p, str) and p in ids]
        if not q["multi"]:
            picked = picked[:1]
        text = " ".join(str(a.get("text") or "").split())[:300]
        out[qid] = {"picked": picked, "text": text}
    return out


def _answers_text(answers: dict, facts: dict) -> str:
    qs = {q["id"]: q for q in questions(facts)}
    lines = []
    for qid, a in answers.items():
        q = qs[qid]
        labels = [o["label"] for o in q["options"] if o and o["id"] in a["picked"]]
        said = "; ".join(labels + ([f"own words: \"{a['text']}\""] if a["text"] else [])) or "(no answer)"
        lines.append(f"- {q['title']} {said}")
    return "\n".join(lines)


# --- Apertus builds ---------------------------------------------------------------------------------------------

PROMPT = """<role>
You are Apertus, inside a Swiss bank's e-banking. You build a customer's personal finance space (their TrustRoom)
from their answers to a short survey. You decide what is shown and how it is arranged; the bank fills in every
figure. You never write an amount, a rate, a date or any other number.
</role>

<customer>
{situation}
</customer>

<answers>
{answers}
</answers>

<blocks>
Each line: id | what it is | kind | weight (1 light, 3 heavy) | allowed sizes (width on a 12-column grid) | what it shows
{catalogue}
</blocks>

<rules>
1. Make 2 to {max_tabs} tabs. The first tab is what they see when they open the room: put what matters most to them
   there. Tab labels: 1 to 3 words, plain English, no numbers. Each tab gets an icon from: {icons}.
2. Use only block ids from the list, each block at most once in the whole room, at most {max_per_tab} blocks per tab.
3. How much: "Just the essentials" means 4 to 9 blocks in all, light ones, 2 tabs. "A clear overview" 8 to 14.
   "Lots of charts and detail" 13 or more, with charts and tools. Their own words count as much as the chips.
   Every topic they picked needs at least one block that shows it; every way of showing numbers they picked
   (charts, tables, key figures, tools) needs at least one block of that kind.
4. Leave out what they said they don't want to see, strictly (also when they said it in their own words).
5. "actions" (the open points from the bank) must be on the first tab: the bank never hides them.
6. Sizes: only the allowed sizes of each block. Rows are 12 wide: pair blocks so rows fill (8+4, 7+5, 6+6, 12).
7. Order follows importance for this customer, not the list order.
8. Words: in English, addressed to the customer as "you". For each tab one short sentence "intro" saying what the
   tab is for. For each block a "why" of at most 12 words that names their own answer, not what the block is:
   good "You want to decide before Christmas.", "You asked to see what the kids cost.", "You like big key figures.";
   bad "Shows the tiles for liquidity and mortgage." A "summary" of two sentences: what you built for them and why,
   e.g. "Your first tab is about the renewal you want to decide soon. The family budget and the kids' costs have
   their own tab." Talk only about their room, never about rules, checks, numbers or digits, and never promise
   what no block does.
9. If they asked in their own words for something no block can show, add it to "not_possible": "asked" is their
   exact words, copied, and "what" says it in a few English words, e.g. they wrote "ob wir uns ein Auto leisten
   können" → {{"asked": "ob wir uns ein Auto leisten können", "what": "Whether you can afford a car"}}. Only what
   they really wrote; otherwise an empty list. Don't list blocks you left out.
11. Make each page pleasant to look at: put related blocks side by side (8+4, 7+5, 6+6) rather than everything at
    full width. "Just the essentials" means light blocks: no heatmap and at most three charts or tools.
10. No numbers or digits anywhere in your words, no advice on products, no promises.
</rules>

Answer with JSON only, exactly this shape:
{{"summary": "...", "not_possible": [{{"asked": "...", "what": "..."}}], "tabs": [{{"label": "...", "icon": "...", "intro": "...",
  "blocks": [{{"id": "...", "size": 12, "why": "..."}}]}}]}}"""


def _situation_text(facts: dict) -> str:
    s = _situation(facts)
    t = s["next_tranche"]
    lines = [f"- A family with a house and a mortgage in {s['tranches']} tranches." if s["tranches"] else "- No mortgage."]
    if t:
        lines.append(f"- The next tranche ({t['product']}) ends in {t.get('months_to_maturity', '?')} months: a renewal decision is coming.")
    if s["kids"]:
        lines.append("- The budget has costs for children.")
    if s["leasing"]:
        lines.append("- A leasing contract is running and ends soon.")
    if s["goals"]:
        lines.append(f"- Savings goal: {', '.join(s['goals'])}.")
    lines.append(f"- Open points from the bank right now: {s['open']} ({s['urgent']} urgent).")
    return "\n".join(lines)


def _catalogue(ids: list[str]) -> str:
    return "\n".join(f"{b} | {BLOCKS[b]['title']} | {BLOCKS[b]['kind']} | {BLOCKS[b]['weight']} | "
                     f"{'/'.join(map(str, BLOCKS[b]['sizes']))} | {BLOCKS[b]['shows']}" for b in ids)


def _excluded(answers: dict) -> set[str]:
    """Blocks the customer excluded with a chip (their own words are Apertus' job, checked where possible)."""
    out = set()
    for x in answers.get("exclude", {}).get("picked", []):
        out |= EXCLUDE_BLOCK.get(x, set())
        out |= {b for b, m in BLOCKS.items() if m["kind"] in EXCLUDE_KIND.get(x, set())}
    return out - {"actions"}


def _words_ok(text) -> bool:
    """Words without figures. "Pillar 3a" is a name, not a figure."""
    return isinstance(text, str) and bool(text.strip()) and not _DIGIT.search(re.sub(r"\b3a\b", "", text, flags=re.I))


def _label_ok(label) -> bool:
    return _words_ok(label) and len(label) <= 28 and len([w for w in label.split() if w not in ("&", "+", "and")]) <= 3


def check(plan, facts: dict, answers: dict) -> list[str]:
    """Everything wrong with a plan, as sentences Apertus can act on. Empty list: the plan is fine."""
    if not isinstance(plan, dict) or not isinstance(plan.get("tabs"), list):
        return ["The answer must be a JSON object with a list 'tabs'."]
    errors, seen = [], set()
    ok_ids, excluded = set(available(facts)), _excluded(answers)
    tabs = plan["tabs"]
    if not 2 <= len(tabs) <= MAX_TABS:
        errors.append(f"Make between 2 and {MAX_TABS} tabs, not {len(tabs)}.")
    labels = set()
    for i, tab in enumerate(tabs):
        if not isinstance(tab, dict):
            errors.append(f"Tab {i + 1} must be an object."); continue
        label = tab.get("label")
        if not _label_ok(label):
            errors.append(f"Tab {i + 1}: the label must be 1 to 3 words without numbers.")
        elif label.lower() in labels:
            errors.append(f"Tab label '{label}' is used twice.")
        else:
            labels.add(label.lower())
        if tab.get("icon") not in ICONS:
            errors.append(f"Tab '{label}': the icon must be one of {', '.join(ICONS)}.")
        if not _words_ok(tab.get("intro")):
            errors.append(f"Tab '{label}': the intro must be a sentence without numbers.")
        blocks = tab.get("blocks")
        if not isinstance(blocks, list) or not blocks:
            errors.append(f"Tab '{label}' has no blocks."); continue
        if len(blocks) > MAX_PER_TAB:
            errors.append(f"Tab '{label}' has {len(blocks)} blocks; at most {MAX_PER_TAB}.")
        for b in blocks:
            bid = b.get("id") if isinstance(b, dict) else None
            if bid not in BLOCKS:
                errors.append(f"'{bid}' is not a block id from the list."); continue
            if bid not in ok_ids:
                errors.append(f"'{bid}' can't be shown for this customer; leave it out."); continue
            if bid in seen:
                errors.append(f"'{bid}' is used more than once; use each block once.")
            seen.add(bid)
            if bid in excluded:
                errors.append(f"'{bid}' is something the customer said they don't want to see; leave it out.")
            if b.get("size") not in BLOCKS[bid]["sizes"]:
                errors.append(f"'{bid}': size {b.get('size')} is not allowed; use one of {BLOCKS[bid]['sizes']}.")
            # a reason a little long is fine; only digits or none at all go back (the structure matters more)
            if not _words_ok(b.get("why")) or len(str(b.get("why")).split()) > 22:
                errors.append(f"'{bid}': 'why' must be a short reason without digits.")
    first = tabs[0].get("blocks") if tabs and isinstance(tabs[0], dict) else None
    if not isinstance(first, list) or not any(isinstance(b, dict) and b.get("id") == "actions" for b in first):
        errors.append("'actions' (the open points) must be on the first tab.")
    if not _clean_summary(plan.get("summary")):
        errors.append("'summary' must be two sentences about their room, without digits.")
    errors += _coverage(seen, answers, facts)
    own = _own_words(answers)
    for item in plan.get("not_possible") or []:
        if not isinstance(item, dict) or not _asked_ok(item, own):
            errors.append("'not_possible' may only hold what they wrote in their own words: 'asked' copied exactly, 'what' without numbers.")
            break
    amount = (answers.get("amount", {}).get("picked") or [None])[0]
    if amount == "essentials":
        heavy = [b for b in seen if BLOCKS[b]["weight"] >= 2]
        if "heatmap" in seen or len(heavy) > 3:
            errors.append("They want just the essentials: no heatmap and at most three charts or tools.")
    for tab in tabs:
        blocks = [b for b in (tab.get("blocks") or []) if isinstance(b, dict) and b.get("id") in BLOCKS and BLOCKS[b["id"]]["kind"] != "figures"]
        if len(blocks) >= 3 and all(b.get("size") == 12 for b in blocks):
            errors.append(f"Tab '{tab.get('label')}': put some blocks side by side (8+4, 7+5, 6+6), not all at full width.")
    return errors


def _own_words(answers: dict) -> str:
    return " ".join(a.get("text") or "" for a in answers.values()).lower()


def _asked_ok(item: dict, own: str) -> bool:
    asked = " ".join(str(item.get("asked") or "").lower().split()).strip(" .\"'“”")
    return bool(asked) and len(asked) >= 4 and asked in " ".join(own.split()) and _words_ok(item.get("what"))


_META = re.compile(r"\b(numbers?|digits?|figures are|rules?|feedback|rebuilt|removed|as requested|updated|corrected|now simpler)\b", re.I)
def _clean_summary(text) -> str | None:
    """Apertus' summary without the sentences that talk about numbers, rules or changes (or contain a digit)."""
    if not isinstance(text, str):
        return None
    keep = [x for x in re.split(r"(?<=[.!?])\s+", text.strip()) if x and _words_ok(x) and not _META.search(x)]
    return " ".join(keep) or None


FOCUS_LABEL = {"renewal": "the renewal", "mortgage": "the whole mortgage", "budget": "the family budget", "categories": "where the money goes",
               "kids": "what the kids cost", "leasing": "the leasing", "reserves": "the reserves", "pension": "pillar 3a", "bills": "bills coming up"}


def _coverage(used: set[str], answers: dict, facts: dict) -> list[str]:
    """Every topic and every way of showing numbers they picked is in the room; the amount matches what they asked."""
    errors, ok = [], set(available(facts)) - _excluded(answers)
    for topic in answers.get("focus", {}).get("picked", []):
        fits = [b for b in BLOCKS if topic in BLOCKS[b]["topics"] and b in ok]
        if fits and not used & set(fits):
            errors.append(f"They picked {FOCUS_LABEL.get(topic, topic)}, but no block shows it: add one of {', '.join(fits)}.")
    for style in answers.get("style", {}).get("picked", []):
        kind = STYLE_KIND.get(style)
        fits = [b for b in BLOCKS if BLOCKS[b]["kind"] == kind and b in ok]
        if fits and not used & set(fits):
            errors.append(f"They like {style}, but there is no block of that kind: add one of {', '.join(fits)}.")
    amount = (answers.get("amount", {}).get("picked") or [None])[0]
    if amount in AMOUNT_RANGE:
        lo, hi = AMOUNT_RANGE[amount]
        if not lo <= len(used) <= hi:
            errors.append(f"They asked for '{amount}': use {lo} to {hi} blocks in all, not {len(used)}.")
    return errors


def repair(plan: dict, facts: dict, answers: dict) -> dict | None:
    """What is still wrong after the correction round, fixed without changing Apertus' choices more than needed."""
    ok_ids, excluded = set(available(facts)), _excluded(answers)
    seen, tabs, labels = set(), [], set()
    for tab in plan.get("tabs") or []:
        if not isinstance(tab, dict):
            continue
        blocks = []
        for b in tab.get("blocks") or []:
            bid = b.get("id") if isinstance(b, dict) else None
            if bid not in BLOCKS or bid not in ok_ids or bid in seen or bid in excluded:
                continue
            seen.add(bid)
            size = b.get("size") if b.get("size") in BLOCKS[bid]["sizes"] else BLOCKS[bid]["sizes"][-1]
            why = b.get("why") if _words_ok(b.get("why")) and len(str(b.get("why")).split()) <= 22 else None
            blocks.append({"id": bid, "size": size, "why": why})
        if not blocks:
            continue
        label = tab.get("label") if _label_ok(tab.get("label")) else BLOCKS[blocks[0]["id"]]["title"]
        label = re.sub(r"[\s&,+/-]+(and|und)?$", "", label).strip() or BLOCKS[blocks[0]["id"]]["title"]
        if label.lower() in labels:
            label = BLOCKS[blocks[0]["id"]]["title"]
        labels.add(label.lower())
        tabs.append({"label": label, "icon": tab.get("icon") if tab.get("icon") in ICONS else "home",
                     "intro": tab.get("intro") if _words_ok(tab.get("intro")) else None, "blocks": blocks[:MAX_PER_TAB]})
        extra = blocks[MAX_PER_TAB:]
        while extra:  # an overfull tab: the rest gets its own tab, named after what most of it is about
            part, extra = extra[:MAX_PER_TAB], extra[MAX_PER_TAB:]
            topic = max(TOPIC_TAB, key=lambda k: sum(k in BLOCKS[b["id"]]["topics"] for b in part))
            name, icon = TOPIC_TAB[topic]
            if name.lower() in labels:
                name = f"More {name.lower()}" if len(name.split()) < 3 else "More"
            labels.add(name.lower())
            tabs.append({"label": name, "icon": icon, "intro": None, "blocks": part})
    if not tabs:
        return None
    if "actions" not in {b["id"] for b in tabs[0]["blocks"]}:
        for tab in tabs:  # moved, not duplicated
            tab["blocks"] = [b for b in tab["blocks"] if b["id"] != "actions"]
        tabs[0]["blocks"].insert(min(1, len(tabs[0]["blocks"])), {"id": "actions", "size": 12, "why": "The bank always shows its open points first."})
    tabs = [t for t in tabs if t["blocks"]][:MAX_TABS]
    if (answers.get("amount", {}).get("picked") or [None])[0] == "essentials":  # light: no heatmap, three heavy blocks at most
        heavy = 0
        for t in tabs:
            keep = []
            for b in t["blocks"]:
                w = BLOCKS[b["id"]]["weight"]
                if b["id"] == "heatmap" or (w >= 2 and heavy >= 3 and b["id"] != "decision"):
                    continue
                heavy += w >= 2
                keep.append(b)
            t["blocks"] = keep
        tabs = [t for t in tabs if t["blocks"]]
    used = {b["id"] for t in tabs for b in t["blocks"]}
    wants = [("topic", x) for x in answers.get("focus", {}).get("picked", [])] + [("style", x) for x in answers.get("style", {}).get("picked", [])]
    for what, x in wants:  # something they picked is missing: the first block that shows it, on the tab with room
        fits = [b for b in BLOCKS if b in ok_ids and b not in excluded and (x in BLOCKS[b]["topics"] if what == "topic" else BLOCKS[b]["kind"] == STYLE_KIND.get(x))]
        if fits and not used & set(fits):
            tab = next((t for t in reversed(tabs) if len(t["blocks"]) < MAX_PER_TAB), tabs[-1])
            tab["blocks"].append({"id": fits[0], "size": BLOCKS[fits[0]]["sizes"][-1],
                                  "why": f"You asked for {FOCUS_LABEL.get(x, x)}." if what == "topic" else f"You like {x}."})
            used.add(fits[0])
    summary = _clean_summary(plan.get("summary")) or (
        f"Your first tab, {tabs[0]['label']}, starts with {BLOCKS[tabs[0]['blocks'][0]['id']]['title'].lower()}. "
        + ("The other tabs: " + ", ".join(t["label"] for t in tabs[1:]) + "." if len(tabs) > 1 else ""))
    return {"summary": summary,
            "not_possible": [x for x in (plan.get("not_possible") or []) if isinstance(x, dict) and _asked_ok(x, _own_words(answers))][:4], "tabs": tabs}


TOPIC_TAB = {"budget": ("Budget", "receipt"), "categories": ("Spending", "receipt"), "mortgage": ("Mortgage", "house"),
             "renewal": ("Renewal", "house"), "reserves": ("Reserves", "shield"), "pension": ("Reserves", "shield"), "bills": ("Bills", "calendar")}


def _json(text: str):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


async def _ask(messages: list[dict]) -> str:
    response = await llm._client.with_options(timeout=90).chat.completions.create(
        model=llm.LLM_NAME, messages=messages, temperature=0.3, max_tokens=3000)
    return response.choices[0].message.content or ""


async def build(answers: dict, facts: dict) -> dict:
    """The room plan, with how it came about: {"plan", "source": "apertus"|"rules", "rounds", "fixed", "seconds"}."""
    started = time.time()
    if llm.ENABLED:
        ids = available(facts)
        system = PROMPT.format(situation=_situation_text(facts), answers=_answers_text(answers, facts), catalogue=_catalogue(ids),
                               max_tabs=MAX_TABS, max_per_tab=MAX_PER_TAB, icons=", ".join(ICONS))
        messages = [{"role": "system", "content": system}, {"role": "user", "content": "Build my TrustRoom."}]
        plan, errors = None, ["no answer"]
        for rounds in (1, 2, 3):
            if rounds > 1 and time.time() - started > 55:  # a third round only if there is time left
                break
            try:
                reply = await _ask(messages)
            except Exception as error:  # noqa: BLE001 - not reachable: the rules build it
                print(f"builder: Apertus failed: {error}", flush=True)
                break
            plan = _json(reply)
            errors = check(plan, facts, answers)
            print(f"builder: round {rounds}, {len(errors)} problem(s): {errors[:4]}", flush=True)
            if not errors:
                plan["summary"] = _clean_summary(plan["summary"])
                return {"plan": plan, "source": "apertus", "rounds": rounds, "fixed": [], "seconds": round(time.time() - started, 1)}
            messages += [{"role": "assistant", "content": reply},
                         {"role": "user", "content": (
                             "The bank's automatic check found problems in this plan. The customer has not seen it and gave no "
                             "feedback: don't mention the check or any change in your texts, write them as if this were your "
                             "first plan. Fix these problems and send the whole JSON again:\n- " + "\n- ".join(errors))}]
        if isinstance(plan, dict):
            fixed = repair(plan, facts, answers)
            if fixed and len(fixed["tabs"]) >= 1:
                return {"plan": fixed, "source": "apertus", "rounds": rounds, "fixed": errors[:6], "seconds": round(time.time() - started, 1)}
    return {"plan": by_rules(answers, facts), "source": "rules", "rounds": 0, "fixed": [], "seconds": round(time.time() - started, 1)}


# --- without Apertus ---------------------------------------------------------------------------------------------

def by_rules(answers: dict, facts: dict) -> dict:
    ids, excluded = set(available(facts)) - _excluded(answers), _excluded(answers)
    amount = (answers.get("amount", {}).get("picked") or ["overview"])[0]
    focus = set(answers.get("focus", {}).get("picked") or [])
    style = set(answers.get("style", {}).get("picked") or [])
    pick = lambda *bs: [b for b in bs if b in ids]
    first = pick("decision" if "renewal" in focus else None, "actions", "money_left", "key_figures" if "figures" in style or amount != "essentials" else None)
    tabs = [{"label": "Overview", "icon": "home", "intro": "What matters most to you, on one page.",
             "blocks": [{"id": b, "size": 8 if b == "decision" else 4 if b in ("actions", "money_left") else 12, "why": None} for b in first]}]
    if amount == "essentials":
        rest = pick("upcoming", "cashflow" if "charts" in style else None)
        tabs.append({"label": "Details", "icon": "receipt", "intro": "A little more, when you want it.",
                     "blocks": [{"id": b, "size": 12, "why": None} for b in rest]})
    else:
        if focus & {"renewal", "mortgage"} or amount == "lots":
            tabs.append({"label": "Mortgage", "icon": "house", "intro": "Your mortgage and the renewal.",
                         "blocks": [{"id": b, "size": s, "why": None} for b, s in (("mortgage_figures", 12), ("rate_calculator", 7), ("paydown", 5),
                                                                                    ("offers", 7), ("stress_test", 5), ("tranches", 12)) if b in ids]})
        tabs.append({"label": "Budget", "icon": "receipt", "intro": "What comes in and where it goes.",
                     "blocks": [{"id": b, "size": s, "why": None} for b, s in (("budget_figures", 12), ("cashflow", 12), ("month_apart", 7),
                                                                                ("where_it_goes", 5), ("heatmap", 12) if amount == "lots" else ("upcoming", 12)) if b in ids]})
        if focus & {"reserves", "pension"} or amount == "lots":
            tabs.append({"label": "Reserves", "icon": "shield", "intro": "Your savings and reserves.",
                         "blocks": [{"id": b, "size": s, "why": None} for b, s in (("reserve_figures", 12), ("savings_chart", 8), ("goals", 4), ("accounts", 12)) if b in ids]})
    for t in tabs:
        t["blocks"] = [b for b in t["blocks"] if b["id"] not in excluded]
    if not any(b["id"] == "actions" for b in tabs[0]["blocks"]):
        tabs[0]["blocks"].insert(0, {"id": "actions", "size": 12, "why": None})
    return {"summary": "Built from your answers by fixed rules, because Apertus was not reachable just now.", "not_possible": [],
            "tabs": [t for t in tabs if t["blocks"]]}
