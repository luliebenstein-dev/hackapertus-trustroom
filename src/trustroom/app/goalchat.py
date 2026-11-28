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

import asyncio
import re
import time
from datetime import date

from . import amounts, profile as profiles
from .insights import _fmt_chf, plan_goal
from .purchase import _NOT_FOR_GOALS, _goal_account, _kind, _month, _span, given_price, look_up

_GOAL = r"(?:spar)?(?:ziel|goal|sparziel|savings goal)"
_PATTERNS = [
    # verb at the end: "Ich will mein Ziel auf X ändern", "Kannst du mein Sparziel zu X machen?"
    re.compile(r"\b" + _GOAL + r"\s+(?:auf|zu|in|zum|zur|to|into)\s+(?P<name>.+?)\s+(?:ab)?(?:ändern|aendern|umändern|setzen|"
               r"wechseln|umstellen|stellen|machen|anpassen|change|set|switch)\b", re.I),
    # "Mach den Porsche zu meinem Ziel", "Porsche Panamera als neues Ziel", "Make the Rolex my goal"
    re.compile(r"^(?:\s*(?:bitte|please)\s+)?(?:mach\w*|nimm|nehm\w*|setz\w*|make|take|use|set)\s+(?P<name>(?:(?!\b(?:ziel|goal)\b).)+?)\s+"
               r"(?:als|zu|zum|as|to)\s+(?:meinem|meinen|mein|my)?\s*(?:neuen?|neues|new)?\s*" + _GOAL + r"\b", re.I),
    re.compile(r"^\s*(?P<name>(?:(?!\b(?:ziel|goal|wie|was|wann|how|what|when)\b).)+?)\s+(?:als|as)\s+(?:mein\w*\s+|my\s+)?(?:neues?\s+|new\s+)?"
               + _GOAL + r"\s*[.!]?\s*$", re.I),
    # "Ziel: X", "Neues Sparziel = X", "Ziel wechseln: X"
    re.compile(r"^\s*(?:neues?\s+|new\s+)?" + _GOAL + r"(?:\s+(?:wechseln|ändern|setzen|change|set))?\s*[:=]\s*(?P<name>.+)", re.I),
    # "Ich will jetzt/lieber/stattdessen auf X sparen (statt …)", "I want to save for X instead"
    re.compile(r"\bich\s+(?:will|möchte|moechte|würde|wuerde)\b.{0,15}?\b(?:jetzt|nun|lieber|stattdessen|ab jetzt|ab sofort|neu)\b"
               r".{0,10}?\b(?:auf|für)\s+(?P<name>.+?)\s+sparen\b", re.I),
    re.compile(r"\bi\s+(?:want|would like|'d like)\s+to\s+save\s+(?:up\s+)?for\s+(?P<name>.+?)\s+(?:instead|now|from now on)\b", re.I),
    # "Ändere mein Ziel auf X", "Setz mein Sparziel zu X", "Change my goal to X"
    re.compile(r"\b(?:änder\w*|aender\w*|wechsl\w*|setz\w*|stell\w*|mach\w*|change|set|switch|update|make)\b.{0,25}?\b"
               + _GOAL + r"\b\s*(?:auf|zu|in|zum|zur|to|into|:|=)?\s*(?P<name>.+)", re.I),
    # "Mein (neues) Ziel ist (jetzt) X", "My new goal is X"
    re.compile(r"\b(?:mein|meine|my)\s+(?:neues?\s+|new\s+)?" + _GOAL + r"\s+(?:ist|sind|wäre|wären|is|are|soll|sollen|wird|werden|should be|will be)\s+"
               r"(?:ab jetzt\s+|jetzt\s+|nun\s+|now\s+|from now on\s+)?(?:sein\s+)?(?P<name>.+)", re.I),
    # "Neues Ziel: X", "New goal: X"
    re.compile(r"\b(?:neues?|new)\s+" + _GOAL + r"\s*[:=\-–]?\s*(?P<name>.+)", re.I),
    # "Ab jetzt spare ich auf X", "From now on I save for X", "Stattdessen will ich für X sparen"
    re.compile(r"\b(?:ab jetzt|von jetzt an|ab sofort|stattdessen|from now on|instead)\b.{0,30}?\b(?:auf|für|for)\s+(?P<name>.+)", re.I),
    re.compile(r"\b(?:spar\w*|save|saving)\b.{0,15}?\b(?:ab jetzt|ab sofort|stattdessen|from now on|instead)\b\s+(?:auf|für|for)\s+(?P<name>.+)", re.I),
    # no name yet: "Kannst du mein Ziel ändern?", "Ich will ein neues Ziel" -> asks what it should be
    re.compile(r"\b" + _GOAL + r"\s+(?:ändern|aendern|wechseln|anpassen|tauschen|change|switch)(?P<name>)\b"
               r"|\b(?:ein|einen|a)\s+(?:neues|anderes|new|different)\s+" + _GOAL + r"(?P<name2>)\b", re.I),
]
# Without the word "Ziel": "Ich spare auf eine Kreuzfahrt", "I'm saving for a cruise" …
_SAVING = [
    re.compile(r"\bich\s+spare\s+(?:jetzt\s+|ab jetzt\s+|gerade\s+|neu\s+|ab sofort\s+)?(?:auf|für)\s+(?P<name>.+)", re.I),
    re.compile(r"\b(?:i'?m|i\s+am)\s+(?:now\s+)?saving\s+(?:up\s+)?for\s+(?P<name>.+)", re.I),
]
# … and a wish with its price: "Ich will eine zwanzigtausend Euro Kreuzfahrt", "I want a 5000 dollar watch"
_WISH = [
    re.compile(r"\bich\s+(?:will|möchte|moechte|wünsche mir|wuensche mir|hätte gerne?|haette gerne?|träume von|traeume von|plane|"
               r"brauche)\s+(?:mir\s+)?(?:(?:jetzt|unbedingt|endlich|irgendwann|bald|gern|gerne)\s+)*"
               r"(?P<name>(?:ein|eine|einen|einem|einer)\s+.+)", re.I),
    re.compile(r"\bi\s+(?:want|would like|'d like|wish for|dream of|need|plan)\s+(?:to\s+(?:buy|get|have|go on|do|take)\s+)?"
               r"(?P<name>(?:a|an)\s+.+)", re.I),
]
_NOT_A_GOAL = re.compile(r"\b(überweis\w*|ueberweis\w*|transfer\w*|zahlung\w*|bezahl\w*|schick\w*|send\w*|kredit\w*|darlehen|loan|"
                         r"leasing|rechnung\w*|leisten|afford|kann ich|can i|could i)\b|\?\s*$", re.I)
# "10000 Bigmacs" (a name that starts with a count): the count times the price of one
_QUANTITY = re.compile(r"^(\d{1,3}(?:[’'.,]\d{3})+|\d{2,7})\s+(?:x\s+|mal\s+|stück\s+)?(?P<item>[^\d].*)$", re.I)
_REMOVE = re.compile(r"\b(?:lösch\w*|loesch\w*|entfern\w*|remove|delete|clear)\b.{0,20}\b" + _GOAL + r"\b|\b"
                     + _GOAL + r"\b.{0,15}\b(?:löschen|entfernen|remove|delete)\b|\bkein (?:spar)?ziel mehr\b|\bno goal\b", re.I)
_AMOUNT = re.compile(r"\s*(?:für|for|um|zu|at|à|mit|with|von|of)?\s*(?:CHF|SFr\.?|Fr\.)\s?\d[\d’'.,]*(?:\.[-–]+)?"
                     r"|\s*(?:für|for|um|zu|at|mit|with|von|of)?\s*\d[\d’'.,]*(?:\.[-–]+)?\s?(?:CHF|Franken|Fr\b\.?)"
                     # without "CHF": "für 150000", "um 150'000", "Preis: 20000", "150k", "1.5 Mio"
                     r"|\s*\b(?:für|um|zu|for|at|kostet|kosten|costs?|preis|price|betrag|amount|budget)\s*[:=]?\s*"
                     r"(?:ca\.?|circa|etwa|ungefähr|rund|about|around)?\s*\d[\d’'.,]*\s*(?:k|tsd\.?|tausend|thousand|mio\.?|millionen|million)?\b"
                     r"|\s*(?<![\w.,'’])\d{1,4}(?:[.,]\d{1,2})?\s*(?:k|tsd\.?|tausend|thousand|mio\.?|millionen|million)(?!\w)", re.I)
_DATE = re.compile(r"\s*\b(?:bis|by|until|till|in)\s+(?:(?P<month>[A-Za-zäÄ]+|\d{1,2})[\s./]+)?(?P<year>20\d\d)\b", re.I)
_ARTICLE = re.compile(r"^(?:ein|eine|einen|einem|einer|a|an|the|den|die|das|der|dem|mein|meine|meinen|my|neue[nrs]?|new)\s+", re.I)
_TAIL = re.compile(r"\s*(?:\b(?:sparen|spare|zu sparen|ändern|setzen|haben|kaufen|machen|unternehmen|buchen|leisten|save|saving|"
                   r"buy|get|have|do|bitte|please|jetzt|now|ab jetzt|sein|werden)\b|[.!?,;:\"“”«»])+\s*$", re.I)
MONTHS = {m: i for i, ms in enumerate([("jan", "januar", "january"), ("feb", "februar", "february"), ("mär", "märz", "mar", "march", "maerz"),
                                       ("apr", "april"), ("mai", "may"), ("jun", "juni", "june"), ("jul", "juli", "july"),
                                       ("aug", "august"), ("sep", "sept", "september"), ("okt", "oktober", "oct", "october"),
                                       ("nov", "november"), ("dez", "dezember", "dec", "december")], start=1) for m in ms}


_QUESTION = re.compile(r"^\s*(?:wie|was|wann|wo|warum|wieviel|how|what|when|where|why|ist|is|habe|have)\b.*\?\s*$", re.I)
_ASKING = re.compile(r"\b(wie lange|wann erreiche|how long|when will i|wie weit|how far|wie viel fehlt|how much is left)\b", re.I)


def wants_change(text: str) -> bool:
    """A wish to change (or remove) the goal, not a question about it ("Wie lange bis zu meinem Ziel?")."""
    if _ASKING.search(text) or (_QUESTION.search(text) and not re.search(r"\b(kannst du|könntest du|can you|could you)\b", text, re.I)):
        return False
    if _REMOVE.search(text) or any(p.search(text) for p in _PATTERNS):
        return True
    if _NOT_A_GOAL.search(text):
        return False  # a transfer, a loan or "Kann ich mir … leisten?" stays what it is
    if any(p.search(text) for p in _SAVING):
        return True
    priced = amounts.parse(text)
    return bool(priced and (priced.explicit or priced.currency != "CHF" or priced.value >= 100) and any(p.search(text) for p in _WISH))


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
    m = next((p.search(text) for p in _PATTERNS + _SAVING + _WISH if p.search(text)), None)
    rest = next((v for v in m.groupdict().values() if v), "") if m else ""
    rest = re.sub(r"(?:,(?!\d)|[;?!]|\s[-–]\s|\b(?:geht das|ist das möglich|ist das ok|okay|danke|thanks|is that ok)\b).*$", "", rest, flags=re.I)
    # The amount, wherever and however it is written ("eine zwanzigtausend Euro Kreuzfahrt", "für 150000", "20k"):
    # taken out of the name. A number word without currency right before a noun is a count ("zehntausend Bigmacs").
    am_rest, am_text = amounts.parse(rest), amounts.parse(text)
    amount = currency = original = None
    count_name = None
    if am_rest:
        pre, after = rest[:am_rest.start], rest[am_rest.end:].lstrip()
        is_count = (not am_rest.explicit and am_rest.currency == "CHF"
                    and not re.search(r"\b(?:ein|eine|einen|einem|einer|a|an)\s*$", pre, re.I) and re.match(r"[^\W\d_]", after))
        if is_count:
            count_name = (int(am_rest.value), amounts.strip(rest, am_rest))
        else:
            amount, currency, original = am_rest.chf, am_rest.currency, am_rest.value
            rest = amounts.strip(rest, am_rest)
    elif am_text and am_text.explicit:  # the amount stands outside the name ("Für 20'000 Euro: neues Ziel Kreuzfahrt")
        amount, currency, original = am_text.chf, am_text.currency, am_text.value
    when = _target_date(rest)
    name = _DATE.sub(" ", _AMOUNT.sub(" ", rest))
    name = re.split(r"\s+\b(?:statt|anstatt|anstelle|instead of|rather than)\b|\s+\b(?:zu|als|as|to)\s+(?:meinem|mein|my)\b", name, flags=re.I)[0]
    for _ in range(3):
        name = _TAIL.sub("", _ARTICLE.sub("", name.strip())).strip()
    name = re.sub(r"\s+", " ", name).strip(" -–")
    if len(name) < 2 or re.fullmatch(r"[\d\s'’.,]+", name):
        name = None
    elif name[0].islower():
        name = name[0].upper() + name[1:]
    qty = _QUANTITY.match(name) if name else None  # "10000 Bigmacs": 10'000 times the price of one
    quantity = int(re.sub(r"[’'.,]", "", qty.group(1))) if qty else None
    item = qty.group("item").strip() if qty else None
    if count_name and not qty:  # "zehntausend Bigmacs"
        quantity = count_name[0]
        item = _TAIL.sub("", _ARTICLE.sub("", _DATE.sub(" ", count_name[1]).strip())).strip() or None
    if quantity and item:
        name = f"{quantity:,}".replace(",", "'") + " " + item[0].upper() + item[1:]
    return {"name": name[:60] if name else None, "amount": amount, "target_date": when, "quantity": quantity,
            "item": item[0].upper() + item[1:] if item else None, "currency": currency, "original": original}


def _keep_account(account_id: str | None, facts: dict) -> str | None:
    """The old goal's account, unless it is a child's account (never counted for a goal)."""
    acc = next((a for a in facts["accounts"] if a["account_id"] == account_id), None)
    return account_id if acc and not _NOT_FOR_GOALS.search(acc["name"]) else None


PENDING_SECONDS = 30 * 60
LOOKUP_SECONDS = 8.0  # the price lookup gets at most this long; the answer must be there within 10 seconds
# Only a price, as an answer to "Wie viel kostet es?": "CHF 5'000", "ca. 5000", "Er kostet 4'500 Franken", "about 300"
_ONLY_PRICE = re.compile(r"^\s*(?:(?:es|er|sie|das|der|die|it|that)\s+)?(?:(?:kostet|kosten|ist|sind|wäre|liegt bei|costs?|is|it'?s|"
                         r"ca\.?|circa|zirka|etwa|ungefähr|rund|um die|about|around|approx\.?|so)\s+)*"
                         r"(?:CHF|SFr\.?|Fr\.)?\s*(\d{1,3}(?:[’'.,]\d{3})+|\d{1,9})(?:[.,]\d{1,2}|\.[-–]+)?\s*"
                         r"(?:CHF|Franken|Fr\.?|francs|Stutz)?\s*[.!]?\s*$", re.I)


def ask_price(name: str, profile: dict, T, searched: bool = True, target_date: str | None = None) -> dict:
    """No price found: ask for it, and remember the goal, so the next message with only a price creates it."""
    profile["pending_goal"] = {"name": name, "target_date": target_date, "at": time.time(), "de": T(True, False)}
    old = (profile.get("goal") or {}).get("name")
    lines = [T(f"Nenn mir den Preis, z. B. «CHF 5'000», dann erstelle ich dir daraus dein neues Sparziel «{name}».",
               f"Tell me the price, e.g. “CHF 5,000”, and I'll make “{name}” your new savings goal.")]
    if old and old != name:
        lines.append(T(f"Bis dahin bleibt «{old}» dein Ziel.", f"Until then, “{old}” stays your goal."))
    return {"key": T(f"Für «{name}» habe ich im Netz keinen Preis gefunden." if searched else f"Wie viel kostet «{name}»?",
                     f"I couldn't find a price for “{name}” online." if searched else f"How much is “{name}”?"),
            "text": "\n".join(lines), "step": None, "links": [], "source": "goal", "intent": "goal_price",
            "profile_changed": True}


def pending_price(text: str, profile: dict) -> float | None:
    """The price the customer names for the goal we asked about (only a price, within 30 minutes)."""
    pending = profile.get("pending_goal")
    if not pending or time.time() - pending.get("at", 0) > PENDING_SECONDS:
        return None
    m = _ONLY_PRICE.match(text)
    if m:
        value = given_price(text) or float(re.sub(r"[’'.,]", "", m.group(1)))
        return value if value > 0 else None
    am = amounts.parse(text)  # "zwanzigtausend Euro", "20k", "ungefähr 1,5 Mio"
    if am:
        rest = re.sub(r"\b(?:es|er|sie|das|it|that|is|it's|kostet|kosten|ist|sind|costs?|ca|circa|etwa|ungefähr|rund|so|um die|"
                      r"liegt bei|about|around|approx|franken|chf)\b|[.!,]", " ", amounts.strip(text, am), flags=re.I)
        if not rest.strip():
            return am.chf
    return None


async def complete(text: str, facts: dict, profile: dict, account_ids: set[str]) -> dict:
    """The price for the pending goal arrived: create the goal, exactly as if they had written it in one sentence."""
    pending = profile.pop("pending_goal")
    amount = pending_price(text, {**profile, "pending_goal": pending}) or 0
    de = pending.get("de", True)
    shown = f"{amount:.0f}" if float(amount).is_integer() else f"{amount:.2f}"
    sentence = (f"Neues Ziel: {pending['name']} für CHF {shown}" if de else f"New goal: {pending['name']} for CHF {shown}")
    if pending.get("target_date"):
        sentence += f" {'bis' if de else 'by'} {pending['target_date'][5:7]}.{pending['target_date'][:4]}"
    return await change(sentence, facts, profile, account_ids)


async def change(text: str, facts: dict, profile: dict, account_ids: set[str], allow_web: bool = False) -> dict:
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
    if not want["name"] and not want["amount"] and not want["target_date"]:  # "Kannst du mein Ziel ändern?"
        name = None
    if not name:
        return reply(T("Worauf möchtest du sparen?", "What would you like to save for?"),
                     T("Schreib z. B. «Neues Ziel: E-Bike für CHF 3'000».", "Write e.g. “New goal: e-bike for CHF 3,000”."))
    amount, source, web, quotes, unit = want["amount"], "given", None, [], None
    if not amount and want["name"] and allow_web:  # a price they name is taken as it is; a lookup only with their consent
        qty, item = want.get("quantity"), want.get("item")
        try:
            if qty and item:  # "10000 Bigmacs": the price of one, times the count
                single = re.sub(r"(?<=[a-zäöü]{3})(?:s|e|en)$", "", item) if not item.lower().endswith("ss") else item
                found = await asyncio.wait_for(look_up(single, text, facts, min_value=0.5), LOOKUP_SECONDS)
            else:
                found = await asyncio.wait_for(look_up(want["name"], text, facts), LOOKUP_SECONDS)
        except asyncio.TimeoutError:
            found = None  # too slow: ask for the price instead of waiting
        if found:
            anchor, query = found
            unit = anchor["value"] if qty and item else None
            amount, source = (unit * qty, "web") if unit else (anchor["value"], "web")
            web = {"query": query, "sources": [{"n": 1, "title": anchor["title"][:120] or anchor["domain"], "url": anchor["url"], "domain": anchor["domain"]}]}
            quotes = [{"id": "1.1", "n": 1, "text": anchor["text"], "domain": anchor["domain"], "title": anchor["title"], "url": anchor["url"]}]
    if not amount and old and not want["name"]:  # only the date changed: the amount stays
        amount, source = old["target"], "old"
    if not amount:  # no price on the web: ask for it; the goal is created as soon as they name one
        return ask_price(name, profile, T, searched=bool(want["name"]) and allow_web, target_date=want["target_date"])

    goal = profiles.clean_goal({
        "name": name, "target": amount,
        "kind": _kind(name),  # the picture follows the new goal (a cruise gets a ship, a house the house)
        "account_id": _keep_account((old or {}).get("account_id"), facts) or _goal_account(facts, profile),
        "target_date": want["target_date"] if want["name"] or want["target_date"] else (old or {}).get("target_date"),
    }, account_ids)
    if not goal:
        return reply(T("Das konnte ich nicht als Ziel speichern.", "I couldn't save that as a goal."))
    profile["goal"] = goal
    profile.pop("pending_goal", None)
    if "goal" not in profile.get("focus", []):
        profile.setdefault("focus", []).append("goal")
    profiles.log(profile, "you", f"You set your goal in the chat: {goal['name']} ({_fmt_chf(goal['target'])})"
                 + (f", instead of “{old['name']}”." if old and old["name"] != goal["name"] else "."))

    plan = plan_goal(goal, facts, date.fromisoformat(facts["today"])) or {}
    P = _fmt_chf(goal["target"])
    where = {"given": T("dein Betrag", "your amount"), "web": T(f"Preis laut {web['sources'][0]['domain']} [1]" if web else "", f"price from {web['sources'][0]['domain']} [1]" if web else ""),
             "old": T("Betrag vom bisherigen Ziel, nenn mir einen neuen, um ihn zu ändern", "amount kept from your old goal; tell me a new one to change it")}[source]
    if source == "given" and want.get("currency") and want["currency"] != "CHF":
        orig = f"{want['currency']} {want['original']:,.0f}".replace(",", "'")
        r, month = amounts.rate(want["currency"]), amounts.rate_source()
        where = T(f"dein Betrag: {orig}, umgerechnet zum Kurs der Bank, {r:.4f} CHF pro {want['currency']}" + (f" ({_month(month, True)})" if month else ""),
                  f"your amount: {orig}, converted at the bank's rate, {r:.4f} CHF per {want['currency']}" + (f" ({_month(month, False)})" if month else ""))
    if unit:
        n = f"{want['quantity']:,}".replace(",", "'")
        where = T(f"{n} × {_fmt_chf(unit)}, Preis für eines laut {web['sources'][0]['domain']} [1]",
                  f"{n} × {_fmt_chf(unit)}, price of one from {web['sources'][0]['domain']} [1]")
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
