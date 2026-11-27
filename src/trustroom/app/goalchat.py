"""Change the savings goal in the chat, to anything: "Ändere mein Ziel auf einen Porsche Panamera", "Neues Ziel:
Weltreise für CHF 20'000", "Ab jetzt spare ich auf eine Rolex", "Mein Ziel ist jetzt ein E-Bike", "Lösch mein Ziel".

    name     from the customer's own words (no model needed: rules)
    amount   the one they name; else the price from the web (app/purchase.py: only the product leaves the bank);
             else the amount of the old goal stays until they name one
    replace  the old goal goes; the new one keeps its icon (kind) and its account, as the customer asked:
             "das Icon nicht verändern, nur das alte Ziel rausnehmen"

The answer says what changed and when it's reached with the plan; the room updates right away.
"""

from __future__ import annotations

import re
from datetime import date

from . import profile as profiles
from .insights import _fmt_chf, plan_goal
from .purchase import _goal_account, _kind, _month, _span, given_price, look_up

_GOAL = r"(?:spar)?(?:ziel|goal|sparziel|savings goal)"
_PATTERNS = [
    # "Ändere mein Ziel auf X", "Setz mein Sparziel zu X", "Change my goal to X"
    re.compile(r"\b(?:änder\w*|aender\w*|wechsl\w*|setz\w*|stell\w*|mach\w*|change|set|switch|update|make)\b.{0,25}?\b"
               + _GOAL + r"\b\s*(?:auf|zu|in|zum|zur|to|into|:|=)?\s*(?P<name>.+)", re.I),
    # "Mein (neues) Ziel ist (jetzt) X", "My new goal is X"
    re.compile(r"\b(?:mein|meine|my)\s+(?:neues?\s+|new\s+)?" + _GOAL + r"\s+(?:ist|is|soll|wird|should be|will be)\s+"
               r"(?:ab jetzt\s+|jetzt\s+|nun\s+|now\s+|from now on\s+)?(?:sein\s+)?(?P<name>.+)", re.I),
    # "Neues Ziel: X", "New goal: X"
    re.compile(r"\b(?:neues?|new)\s+" + _GOAL + r"\s*[:=\-–]?\s*(?P<name>.+)", re.I),
    # "Ab jetzt spare ich auf X", "From now on I save for X", "Stattdessen will ich für X sparen"
    re.compile(r"\b(?:ab jetzt|von jetzt an|ab sofort|stattdessen|from now on|instead)\b.{0,30}?\b(?:auf|für|for)\s+(?P<name>.+)", re.I),
    re.compile(r"\b(?:spar\w*|save|saving)\b.{0,15}?\b(?:ab jetzt|ab sofort|stattdessen|from now on|instead)\b\s+(?:auf|für|for)\s+(?P<name>.+)", re.I),
]
_REMOVE = re.compile(r"\b(?:lösch\w*|loesch\w*|entfern\w*|remove|delete|clear)\b.{0,20}\b" + _GOAL + r"\b|\b"
                     + _GOAL + r"\b.{0,15}\b(?:löschen|entfernen|remove|delete)\b|\bkein (?:spar)?ziel mehr\b|\bno goal\b", re.I)
_AMOUNT = re.compile(r"\s*(?:für|for|um|zu|at|à|mit|with|von|of)?\s*(?:CHF|SFr\.?|Fr\.)\s?\d[\d’'.,]*(?:\.[-–]+)?"
                     r"|\s*(?:für|for|um|zu|at|mit|with|von|of)?\s*\d[\d’'.,]*(?:\.[-–]+)?\s?(?:CHF|Franken|Fr\b\.?)", re.I)
_DATE = re.compile(r"\s*\b(?:bis|by|until|till|in)\s+(?:(?P<month>[A-Za-zäÄ]+|\d{1,2})[\s./]+)?(?P<year>20\d\d)\b", re.I)
_ARTICLE = re.compile(r"^(?:ein|eine|einen|einem|einer|a|an|the|den|die|das|der|dem|mein|meine|meinen|my|neue[nrs]?|new)\s+", re.I)
_TAIL = re.compile(r"\s*(?:\b(?:sparen|spare|zu sparen|ändern|setzen|haben|kaufen|save|saving|bitte|please|jetzt|now|"
                   r"ab jetzt|sein|werden)\b|[.!?,;:\"“”«»])+\s*$", re.I)
MONTHS = {m: i for i, ms in enumerate([("jan", "januar", "january"), ("feb", "februar", "february"), ("mär", "märz", "mar", "march", "maerz"),
                                       ("apr", "april"), ("mai", "may"), ("jun", "juni", "june"), ("jul", "juli", "july"),
                                       ("aug", "august"), ("sep", "sept", "september"), ("okt", "oktober", "oct", "october"),
                                       ("nov", "november"), ("dez", "dezember", "dec", "december")], start=1) for m in ms}


def wants_change(text: str) -> bool:
    return bool(_REMOVE.search(text) or any(p.search(text) for p in _PATTERNS))


def _target_date(text: str) -> str | None:
    m = _DATE.search(text)
    if not m:
        return None
    month = m.group("month")
    num = int(month) if month and month.isdigit() else MONTHS.get((month or "").lower()[:4], MONTHS.get((month or "").lower()[:3], 12))
    return f"{m.group('year')}-{min(max(num, 1), 12):02d}"


def parse(text: str) -> dict:
    """{"remove": True} or {"name": "Porsche Panamera" | None, "amount": 20000.0 | None, "target_date": "2028-06" | None}."""
    if _REMOVE.search(text):
        return {"remove": True}
    m = next((p.search(text) for p in _PATTERNS if p.search(text)), None)
    rest = m.group("name") if m else ""
    amount = given_price(rest) or given_price(text)
    when = _target_date(rest)
    name = _DATE.sub(" ", _AMOUNT.sub(" ", rest))
    for _ in range(3):
        name = _TAIL.sub("", _ARTICLE.sub("", name.strip())).strip()
    name = re.sub(r"\s+", " ", name).strip(" -–")
    if len(name) < 2 or re.fullmatch(r"[\d\s'’.,]+", name):
        name = None
    elif name[0].islower():
        name = name[0].upper() + name[1:]
    return {"name": name[:60] if name else None, "amount": amount, "target_date": when}


async def change(text: str, facts: dict, profile: dict, account_ids: set[str]) -> dict:
    """Apply the change to the profile (the caller saves it) and say what happened."""
    de = bool(re.search(r"[äöü]|\b(ich|mein|meine|ziel|auf|für|spare\w*|ändere?|neues|ab jetzt|bitte)\b", text, re.I))
    T = (lambda d, e: d) if de else (lambda d, e: e)
    old = profile.get("goal") or None
    want = parse(text)

    def reply(key: str, body: str = "", step: str | None = None, **extra) -> dict:
        return {"key": key, "text": body, "step": step, "links": [], "source": "goal", "intent": "goal", **extra}

    if want.get("remove"):
        if not old:
            return reply(T("Du hast im Moment kein Sparziel.", "You don't have a savings goal right now."))
        profiles.log(profile, "you", f"You removed your goal “{old['name']}” in the chat.")
        profile["goal"] = None
        return reply(T(f"Erledigt: «{old['name']}» ist entfernt.", f"Done: “{old['name']}” is removed."),
                     T("Ein neues Ziel kannst du jederzeit hier im Chat setzen, z. B. «Neues Ziel: Weltreise für CHF 20'000».",
                       "You can set a new one here any time, e.g. “New goal: world trip for CHF 20,000”."), room_changed=True)

    name = want["name"] or (old or {}).get("name")
    if not name:
        return reply(T("Worauf möchtest du sparen?", "What would you like to save for?"),
                     T("Schreib z. B. «Neues Ziel: E-Bike für CHF 3'000».", "Write e.g. “New goal: e-bike for CHF 3,000”."))
    amount, source, web, quotes = want["amount"], "given", None, []
    if not amount and want["name"]:
        found = await look_up(want["name"], text, facts)
        if found:
            anchor, query = found
            amount, source = anchor["value"], "web"
            web = {"query": query, "sources": [{"n": 1, "title": anchor["title"][:120] or anchor["domain"], "url": anchor["url"], "domain": anchor["domain"]}]}
            quotes = [{"id": "1.1", "n": 1, "text": anchor["text"], "domain": anchor["domain"], "title": anchor["title"], "url": anchor["url"]}]
    if not amount and old:
        amount, source = old["target"], "old"
    if not amount:
        return reply(T(f"Wie viel kostet «{name}»?", f"How much is “{name}”?"),
                     T("Ich habe keinen Preis gefunden. Schreib mir den Betrag, z. B. «Neues Ziel: " + name + " für CHF 5'000».",
                       "I found no price. Tell me the amount, e.g. “New goal: " + name + " for CHF 5,000”."))

    goal = profiles.clean_goal({
        "name": name, "target": amount,
        "kind": (old or {}).get("kind") or _kind(name),                       # the icon stays as it was
        "account_id": (old or {}).get("account_id") or _goal_account(facts, profile),
        "target_date": want["target_date"] if want["name"] or want["target_date"] else (old or {}).get("target_date"),
    }, account_ids)
    if not goal:
        return reply(T("Das konnte ich nicht als Ziel speichern.", "I couldn't save that as a goal."))
    profile["goal"] = goal
    if "goal" not in profile.get("focus", []):
        profile.setdefault("focus", []).append("goal")
    profiles.log(profile, "you", f"You set your goal in the chat: {goal['name']} ({_fmt_chf(goal['target'])})"
                 + (f", instead of “{old['name']}”." if old and old["name"] != goal["name"] else "."))

    plan = plan_goal(goal, facts, date.fromisoformat(facts["today"])) or {}
    P = _fmt_chf(goal["target"])
    where = {"given": T("dein Betrag", "your amount"), "web": T(f"Preis laut {web['sources'][0]['domain']} [1]" if web else "", f"price from {web['sources'][0]['domain']} [1]" if web else ""),
             "old": T("Betrag vom bisherigen Ziel, nenn mir einen neuen, um ihn zu ändern", "amount kept from your old goal; tell me a new one to change it")}[source]
    key = T(f"Erledigt: Dein Ziel ist jetzt «{goal['name']}», {P}.", f"Done: your goal is now “{goal['name']}”, {P}.")
    lines = [T(f"Betrag: {P} ({where}).", f"Amount: {P} ({where}).")]
    if old and old["name"] != goal["name"]:
        lines.append(T(f"«{old['name']}» ist entfernt.", f"“{old['name']}” is removed."))
    if plan.get("account_name"):
        lines.append(T(f"Schon da: {_fmt_chf(plan['saved'])} auf {plan['account_name']}.", f"Already there: {_fmt_chf(plan['saved'])} on {plan['account_name']}."))
    if plan.get("remaining", 1) <= 0:
        lines.append(T("Das Geld dafür hast du schon zusammen.", "You already have the money for it."))
    elif plan.get("months_with_plan"):
        lines.append(T(f"Mit deinem Plan ({_fmt_chf(plan['plan_capacity'])} im Monat) erreichst du es im {_month(plan['eta_plan'], True)} "
                       f"(in {_span(plan['months_with_plan'], True)}).",
                       f"With your plan ({_fmt_chf(plan['plan_capacity'])} a month) you get there by {_month(plan['eta_plan'], False)} "
                       f"(in {_span(plan['months_with_plan'], False)})."))
    if goal.get("target_date") and plan.get("required_per_month"):
        lines.append(T(f"Bis {_month(goal['target_date'], True)} bräuchtest du {_fmt_chf(plan['required_per_month'])} im Monat.",
                       f"To make it by {_month(goal['target_date'], False)} you'd need {_fmt_chf(plan['required_per_month'])} a month."))
    return reply(key, "\n".join(lines),
                 T(f"Du findest es oben im Tab «{goal['name']}». Ändern kannst du es jederzeit hier im Chat.",
                   f"You'll find it in the “{goal['name']}” tab above. You can change it here in the chat any time."),
                 room_changed=True, web=web, quotes=quotes, checked=True)
