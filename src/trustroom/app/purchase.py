""""What does a Porsche Panamera cost, can I afford it, and if not, how do I best save for it?"

Apertus alone couldn't answer this: the snippets of the top search results hold no price ("finden zum besten Preis
mit Comparis"), so it filled the gap with a figure of the customer's own (their Tesla goal as the Panamera's "list
price", "zwischen 17 und über 17" for an iPhone 17). Here every step that needs a figure is done by the bank:

    plan_query()   Apertus writes the search query (and fixes typos: "orsche panamera" -> "Porsche Panamera");
                   websearch.sanitize() removes everything personal. Only the product leaves the bank.
    _prices()      three targeted searches ("… Preis Schweiz", "… ab CHF", "… Neupreis"); the CHF prices are read
                   from ALL results by rules: only results that name the product (and its model number), no leasing
                   rates, new and used told apart by the source and the words around them. Each price keeps the
                   sentence it stands in, shown to the customer as a quote with its source.
    afford()       liquid money (accounts without pillar 3a) against the price plus a reserve of three months of
                   spending: yes / only without a reserve / no, and what is missing.
    plan_goal()    the same plan as the goal module, for what is missing: today's pace, the plan with the levers
                   from the customer's own spending, and a used one as the cheaper way.

No price found: an honest answer with the sources, never a guess. The customer can make it their goal with a click.
"""

from __future__ import annotations

import asyncio
import math
import re
import statistics
import time

import httpx

from . import amounts, lang, llm, websearch
from .insights import _d, _fmt_chf, plan_goal

CACHE_SECONDS = 24 * 3600
_cache: dict[str, tuple[float, list[dict]]] = {}
# Time budget: an answer within 10 seconds. The searches run in parallel (about 1 s each); what isn't back after
# SEARCH_SECONDS is left out. Apertus only names the product if the rules can't, and gets ROUTER_SECONDS for it.
SEARCH_SECONDS = 5.0
ROUTER_SECONDS = 3.5

_THOUSANDS = r"\d{1,3}(?:[’'.,\s]\d{3})+"
_PRICE = re.compile(
    r"(?:CHF|SFr\.?|Fr\.)\s?(" + _THOUSANDS + r"|\d{1,7})(?:[.,](\d{2})(?!\d)|\.[-–]+)?"              # CHF 151'200.00, CHF 6.90
    r"|(" + _THOUSANDS + r"|\d{1,7})(?:[.,](\d{2})(?!\d)|\.[-–]+)?\s?(?:CHF|Franken|SFr\.?|Fr\.)"      # 17.000 CHF
    r"|(?<![\d'’.,])(\d{1,3}(?:[’']\d{3})+|\d{1,6})\.[-–]{1,2}(?!\d)", re.I)                            # 1'249.– (Swiss shops)


def _price_of(m: re.Match) -> float | None:
    whole = _value(m.group(1) or m.group(3) or m.group(5) or "")
    cents = m.group(2) or m.group(4)
    return None if whole is None else whole + (int(cents) / 100 if cents else 0)
_NOT_PRICE_BEFORE = re.compile(r"(rabatt|discount|eintausch|trade.?in|gutschrift|cashback|prämie|bonus|sparen|spare|save|"
                               r"günstiger|reduziert|off|minus|abzug|erhalte|get up to|bis zu|up to|anzahlung|deposit|"
                               r"versand|shipping|lieferung)\W*(?:\w+\W+){0,3}$", re.I)
_NOT_PRICE_AFTER = re.compile(r"^\W{0,3}(rabatt|discount|off\b|günstiger|cheaper|gutschrift|cashback|eintausch|trade.?in|"
                              r"prämie|bonus|anzahlung|deposit|versand|shipping)", re.I)
_MONTHLY = re.compile(r"^\s*(?:[.,]\d{2})?\s*(?:CHF\s*)?(?:/|pro|per|im|a|monatl|mtl)\s*(?:monat|month|mt\b|mo\b|m\b)|"
                      r"^\s*(?:monatlich|mtl\.?|p\.\s?m\.)", re.I)
_USED = re.compile(r"occasion\w*|gebraucht\w*|used|second.?hand|refurbished|\bkm\b|kilometer|jahrgang|inverkehrsetzung|"
                   r"autouncle|rolicar|autoscout|tutti|ricardo|mobile\.de|marktplatz|inserat\w*", re.I)
_NEW = re.compile(r"neupreis|neuwagen|listenpreis|konfigurator|configurator|ab werk|grundpreis|basispreis|"
                  r"new price|list price|base price|\bneu\b|\bnew\b", re.I)
_QUERY_NOISE = re.compile(r"\b(preis\w*|price\w*|kosten|kostet|cost\w*|schweiz|switzerland|swiss|ch|chf|neu\w*|new|"
                          r"kaufen|buy|aktuell\w*|current|occasion|gebraucht|used|in|der|die|das|the|a|an|ein\w*|20\d\d)\b", re.I)
_GENERIC = {"model", "modell", "serie", "series", "edition", "version", "auto", "car"}
AFFORD = re.compile(r"\b(leisten|afford\w*|kaufen|buy|anschaff\w*|purchase)\b", re.I)
_ASKED_CHF = re.compile(r"(?:CHF|Fr\.?|SFr\.?)\s?\d|\d[\d'’.,]*\s?(?:CHF|Franken|Fr\b)", re.I)

DE_MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
             "November", "Dezember"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]
_DE_CATS = {"Eating out": "auswärts essen", "Shopping": "Shopping", "Leisure & travel": "Freizeit und Reisen",
            "Phone, internet & subscriptions": "Abos", "Groceries": "Lebensmittel"}


def _month(ym: str | None, de: bool) -> str:
    if not ym:
        return "–"
    return f"{(DE_MONTHS if de else EN_MONTHS)[int(ym[5:7]) - 1]} {ym[:4]}"


def _span(months: int, de: bool, after_in: bool = True) -> str:
    """"in 57 Jahren" (after "in") or "57 Jahre" (on its own)."""
    if months < 24:
        return f"{months} {('Monaten' if after_in else 'Monate') if de else 'months'}" if months != 1 else ("1 Monat" if de else "1 month")
    years = months / 12
    text = f"{years:.0f}" if years >= 10 else f"{years:.1f}".replace(".", "," if de else ".")
    return f"{text} {('Jahren' if after_in else 'Jahre') if de else 'years'}"


def given_price(question: str) -> float | None:
    """A price the customer names themselves, in CHF: "Can I afford a CHF 80 dinner?", "Ziel: Porsche für 150000", "150k",
    "zwanzigtausend Euro" (converted at the bank's rate). Counts ("zehntausend Bigmacs") and model numbers are not prices."""
    am = amounts.parse(question)
    return round(am.chf, 2) if am and (am.explicit or am.currency != "CHF") else None


def wanted(question: str, facts: dict) -> bool:
    """What a thing costs, or whether they can afford a thing (with or without naming its price)."""
    if AFFORD.search(question) and given_price(question):
        return True  # the bank works it out from their own figures, no search needed
    if not (websearch.ENABLED and llm.ENABLED):
        return False
    # "Ich will einen Kaffee", "I want a new bike": a wish for a thing is a price question too (live, Apertus said
    # "Ein Kaffee kostet etwa CHF 524 pro Besuch": her monthly eating-out average)
    return websearch.asks_price(question, facts) or bool(AFFORD.search(question)) or bool(_WISH_THING.search(question))


_WISH = r"^\s*(?:ich\s+(?:will|möchte|moechte|hätte gerne?|haette gerne?|wünsche mir|wuensche mir|brauche)|" \
        r"i\s+(?:want|would like|'d like|need))\s+(?:mir\s+)?(?:(?:jetzt|unbedingt|gern|gerne|endlich|so)\s+)*"
_WISH_THING = re.compile(_WISH + r"(?:ein|eine|einen|neue[nrs]?|a|an|new)\s+[^\W\d_]", re.I)


def product_of(query: str | None, question: str) -> str | None:
    """The product from Apertus' query ("Porsche Panamera Preis Schweiz" -> "Porsche Panamera"). It must be the one the
    customer means: at least one of its words (4+ letters) is in their question (typos aside)."""
    if not query:
        return None
    name = " ".join(_QUERY_NOISE.sub(" ", query).split()).strip(" -")
    words = re.findall(r"[^\W\d_]{3,}|\b[^\W\d_]+\d+\w*\b", name)  # "BMW", "X5", "Q7" count too
    q = question.lower()
    if not words or not any(w.lower() in q or w.lower()[1:] in q for w in words):  # "orsche" for "Porsche"
        return None
    return name[:60]


# The product, straight from the question (no model needed): "Was kostet ein BMW X5?", "wie viel ein Porsche Panamera
# kostet", "Kann ich mir einen Porsche Macan leisten?", "How much is a Rolex Submariner?", "auf eine Vespa sparen".
_PRODUCT_PATTERNS = [
    r"\b(?:was|wie ?viel|wieviel)\s+kostet\s+(?:denn\s+|eigentlich\s+|so\s+)?(?:(?:einen|eine|ein|der|die|das|den|dem)\s+)?(?P<p>.+)",
    r"\bwie ?viel\s+(?:einen|eine|ein|der|die|das|den)\s+(?P<p>.+?)\s+kostet\b",
    r"\b(?:preis|neupreis|price)\s+(?:(?:von|für|eines|einer|of|for)\s+)?(?:(?:einen|eine|ein|der|die|das|dem|den|an|a|the)\s+)?(?P<p>.+)",
    r"\b(?:kann ich mir|leisten kann ich mir)\s+(?:einen|eine|ein|den|die|das)\s+(?P<p>.+?)\s+leisten\b",
    r"\b(?:can i afford|could i afford|afford)\s+(?:(?:an|a|the)\s+)?(?P<p>.+)",
    r"\bhow much (?:is|are|does|do|would)\s+(?:(?:an|a|the)\s+)?(?P<p>.+?)(?:\s+cost)?\b(?=[?.!,]|$|\s+and\b)",
    r"\b(?:auf|für)\s+(?:einen|eine|ein|den|die|das)\s+(?P<p>.+?)\s+(?:zu\s+)?spar\w*",
    r"\bsave (?:up )?for\s+(?:a|an|the)\s+(?P<p>.+)",
    r"\b(?:ich will|ich möchte|i want)\s+(?:mir\s+)?(?:einen|eine|ein|an|a)\s+(?P<p>.+?)\s+(?:kaufen|buy|haben)\b",
    r"^\s*(?:ich\s+(?:will|möchte|moechte|hätte gerne?|haette gerne?|wünsche mir|wuensche mir|brauche)|i\s+(?:want|would like|'d like|need))"
    r"\s+(?:mir\s+)?(?:(?:jetzt|unbedingt|gern|gerne|endlich|so)\s+)*(?:einen|eine|ein|an|a)\s+(?P<p>.+)",
]
_PRODUCT_END = re.compile(r"\s*(?:[?!.,;]|\b(?:und|oder|ob|wenn|kostet|kosten|leisten|in der schweiz|neu|gebraucht|ungefähr|"
                          r"etwa|aktuell|heute|jetzt|cost|costs|and|or|if|in switzerland|new|used|today|now|für mich|for me|bitte|please)\b).*$", re.I)


def product_from_question(question: str) -> str | None:
    for pattern in _PRODUCT_PATTERNS:
        m = re.search(pattern, question, re.I)
        if not m:
            continue
        name = _PRODUCT_END.sub("", m.group("p")).strip(" -\"'«»“”")
        name = re.sub(r"\s+(?:mit|with|von|from|aus|out of|über|ueber|on)\s+(?:meine\w*|my|unsere\w*|our|den|dem|der|the)\b.*$", "", name, flags=re.I).strip()
        name = re.sub(r"^(?:ein|eine|einen|der|die|das|den|a|an|the|neue[nrs]?|new)\s+", "", name, flags=re.I)
        words = name.split()
        if 1 <= len(words) <= 5 and re.search(r"[^\W\d_]{2,}", name) and not re.match(r"(?:mich|mir|mein\w*|my|me|it|es|das)\b", name, re.I):
            return " ".join(w if any(c.isupper() for c in w) or any(c.isdigit() for c in w) else w.capitalize() for w in words)
    return None


def canonical(product: str, results: list[dict]) -> str:
    """The product's name as the sources write it: "Orsche Panamera" (a typo) -> "Porsche Panamera", "Bmw X5" -> "BMW X5"."""
    titles = " ".join(r["title"] for r in results[:12])
    out = []
    for word in product.split():
        key = word.lower()
        hits = re.findall(r"\b(\w*" + re.escape(key) + r")\b", titles, re.I)
        hits = [h for h in hits if len(h) - len(key) <= 1]  # the word itself, or with one letter missing in front
        out.append(max(set(hits), key=hits.count) if hits else word)
    return " ".join(out)


def _tokens(product: str) -> list[str]:
    """What a result must contain to be about this product: its specific words and its model number."""
    words = [w.lower() for w in re.findall(r"[^\W\d_]{3,}", product) if w.lower() not in _GENERIC]
    models = [w.lower() for w in re.findall(r"\b[^\W\d_]+\d+\w*\b", product)]  # "X5", "Q7", "GT3"
    return words + models + re.findall(r"\b\d{1,4}\b", product)


async def _search_all(query: str) -> list[dict]:
    """All results of one search (not only the top five), cached for a day."""
    hit = _cache.get(query)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        async with httpx.AsyncClient(timeout=SEARCH_SECONDS) as client:
            r = await client.get(f"{websearch.SEARCH_URL}/search",
                                 params={"q": query, "format": "json", "language": "de-CH", "safesearch": 1})
            r.raise_for_status()
            items = r.json().get("results") or []
    except Exception as error:  # noqa: BLE001 - no prices is a safe answer
        print(f"price search failed: {error}", flush=True)
        return []
    out = [{"url": i.get("url") or "", "title": websearch.fix_text(" ".join((i.get("title") or "").split())),
            "text": websearch.fix_text(" ".join((i.get("content") or "").split()))}
           for i in items if (i.get("url") or "").startswith("https://")]
    if out:
        _cache[query] = (time.time(), out)
    return out


def _value(raw: str) -> float | None:
    try:
        return float(re.sub(r"[’'.,\s]", "", raw))
    except ValueError:
        return None


def _sentence(text: str, start: int, end: int) -> str:
    """The sentence (or listing line) around a price, for the quote."""
    cuts = [text.rfind(sep, 0, start) for sep in (". ", "! ", " | ", " … ", " - ")]
    left = max(cuts)
    rights = [i for i in (text.find(sep, end) for sep in (". ", " | ", " … ")) if i != -1]
    s = text[left + 1 if left >= 0 else 0: min(rights) + 1 if rights else len(text)].strip(" .|…-")
    if len(s) > 220:
        s = ("… " if start > 100 else "") + text[max(start - 100, 0): min(end + 100, len(text))].strip() + (" …" if end + 100 < len(text) else "")
    return s


def extract(product: str, results: list[dict], min_value: float = 20) -> list[dict]:
    """CHF prices of the product from search results, each with its sentence, source and kind (new / used / ?).
    min_value: 20 for a thing to buy; lower for the price of one when the goal is a count ("10000 Bigmacs")."""
    need = _tokens(product)
    if SERVICE.search(product):  # "Zweiwöchige Japanreise": pages name the trip, rarely its length; the trip word must be there
        need = [t for t in need if SERVICE.search(t)] or need[-1:]
    maker_words = [w for w in need if not w.isdigit()]
    found, seen = [], set()
    for r in results:
        hay = f"{r['title']} {r['text']} {r['url']}".lower()
        flat = re.sub(r"[\s\-]", "", hay)  # "Big Mac" for "Bigmac"
        if not all(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![0-9])", hay) or (not t.isdigit() and t in flat) for t in need):
            continue  # not about this product (an iPhone 16 page for an iPhone 17 question)
        domain = websearch._domain(r["url"])
        maker = any(w in domain for w in maker_words)  # porsche.com, apple.com, tesla.com: list prices
        for part in (r["title"], r["text"]):
            for m in _PRICE.finditer(part):
                if _MONTHLY.match(part[m.end(): m.end() + 25]):
                    continue  # a leasing or financing rate, not a price
                if _NOT_PRICE_BEFORE.search(part[max(m.start() - 45, 0): m.start()]) or _NOT_PRICE_AFTER.match(part[m.end(): m.end() + 30]):
                    continue  # a discount, trade-in credit or saving ("bis CHF 835.– Rabatt"), not the price
                value = _price_of(m)
                if value is None or not min_value <= value <= 20_000_000 or (value, r["url"]) in seen:
                    continue
                seen.add((value, r["url"]))
                around = f"{r['title']} {part[max(m.start() - 80, 0): m.end() + 80]} {r['url']}"
                kind = ("new" if maker or re.search(r"configurator|konfigurator", r["url"], re.I) else
                        "used" if _USED.search(around) else "new" if _NEW.search(around) else "?")
                found.append({"value": value, "kind": kind, "url": r["url"], "title": r["title"], "domain": domain,
                              "text": _sentence(part, m.start(), m.end()), "maker": maker})
    if len(found) >= 3:  # far below the rest (an accessory, a deposit, a case): not the product's price
        mid = statistics.median(p["value"] for p in found)
        found = [p for p in found if p["value"] >= 0.08 * mid]
    return found


SERVICE = re.compile(r"reise|trip|travel|ferien|urlaub|vacation|holiday|flug|flight|hotel|kreuzfahrt|cruise|kurs\b|course|"
                     r"ausbildung|studium|hochzeit|wedding|umzug|renovation|behandlung|operation|zahnspange|führerschein|"
                     r"fahrstunde|mitgliedschaft|membership|abo\b|konzert|ticket|festival|sprachaufenthalt|retreat", re.I)


def _queries(product: str) -> list[str]:
    if SERVICE.search(product):  # a trip, a course, a wedding: what it costs and what is offered, not a new price or a shop
        return [f"{product} Preis Schweiz", f"{product} Kosten", f"{product} ab CHF", f"{product} Angebot CHF",
                f"{product} Kosten pro Person"]
    return [f"{product} Preis Schweiz", f"{product} ab CHF", f"{product} Neupreis CHF", f"{product} Preis ab CHF neu",
            f"{product} kaufen CHF"]


async def _results(product: str) -> list[dict]:
    """All results of the searches that are back within SEARCH_SECONDS (a slow one doesn't hold up the answer)."""
    tasks = [asyncio.create_task(_search_all(q)) for q in _queries(product)]
    done, pending = await asyncio.wait(tasks, timeout=SEARCH_SECONDS + 0.5)
    for t in pending:
        t.cancel()
    results, urls = [], set()
    for batch in [t.result() for t in tasks if t in done and not t.exception()]:
        for r in batch:
            if r["url"] not in urls:
                urls.add(r["url"])
                results.append(r)
    return results


def pick_anchor(prices: list[dict]) -> dict:
    """The price that counts: the maker's list price, else the lowest new price, else the typical shop price (a real
    listed one), else the lowest used one."""
    new = sorted([p for p in prices if p["kind"] == "new"], key=lambda p: (not p["maker"], p["value"]))
    other = sorted([p for p in prices if p["kind"] == "?"], key=lambda p: p["value"])
    used = sorted([p for p in prices if p["kind"] == "used"], key=lambda p: p["value"])
    if new:
        return new[0]
    if other:
        mid = statistics.median(p["value"] for p in other)
        return min(other, key=lambda p: abs(p["value"] - mid))
    return used[0]


async def look_up(name: str, question: str, facts: dict, min_value: float = 20) -> tuple[dict, str] | None:
    """The price of a thing from the web: (the price with its sentence and source, the query that left the bank)."""
    if not (websearch.ENABLED and name):
        return None
    clean = websearch.sanitize(f"{name} Preis Schweiz", facts, product=True)
    product = product_of(clean, re.sub(r"[\s\-]", "", question) + " " + question) if clean else None
    if not product:
        return None
    prices = extract(product, await _results(product), min_value)
    return (pick_anchor(prices), clean) if prices else None


def afford(price: float, facts: dict) -> dict:
    """Small things (up to a month of spending) against what is left until payday after the bills and the usual
    everyday spending ("month"); big ones against their money without pillar 3a and a reserve of three months of
    spending ("assets"). Live, Apertus said "no" to a CHF 80 dinner with CHF 5'364 left until payday."""
    liquid = float(facts["kpis"].get("liquidity") or 0)  # all accounts except pillar 3a
    monthly = float(facts["kpis"].get("avg_monthly_spending_3m") or 0)
    reserve = round(3 * monthly, -2)
    ml = facts.get("money_left") or {}
    if facts.get("payday") and ml.get("until") and price <= monthly:
        budget = float(ml.get("after_bills") or 0)
        need = float(ml.get("typical_everyday_per_day") or 0) * float(ml.get("days") or 0)
        after = budget - price
        verdict = "yes" if after >= need else "tight" if after >= 0 else "no"
        return {"mode": "month", "verdict": verdict, "liquid": liquid, "reserve": reserve, "budget": budget, "need": need,
                "after": after, "until": ml["until"], "days": int(ml.get("days") or 0),
                "missing": max(price + need - budget, 0.0) if verdict != "yes" else 0.0}
    after = liquid - price
    verdict = "yes" if after >= reserve else "tight" if after >= 0 else "no"
    return {"mode": "assets", "verdict": verdict, "liquid": liquid, "reserve": reserve, "after": after,
            "missing": max(price + reserve - liquid, 0.0)}


def _gap_plan(gap: float, facts: dict) -> dict | None:
    """The goal module's plan for what is missing (price + reserve − what they have)."""
    return plan_goal({"name": "gap", "target": gap, "account_id": None}, facts, _d(facts["today"])) if gap > 0 else None


def _kind(name: str) -> str:
    """The goal's kind from its name (car / trip / home / other). The page draws the picture from the name itself
    (web/js/goalart.js: a ship for a cruise, a balloon for a balloon ride, ...); the kind is the fallback."""
    if re.search(r"haus|häus|villa|loft|penthouse|bungalow|wohnung|eigenheim|\bheim\b|\bhome\b|house|apartment|chalet|immobilie", name, re.I) and not re.search(r"boot", name, re.I):
        return "home"
    if re.search(r"reise|ferien|urlaub|flug|\btrip\b|travel|holiday|vacation|kreuzfahrt|cruise|ballon|safari", name, re.I):
        return "trip"
    if re.search(r"\bauto|\bcar\b|porsche|tesla|\bbmw|audi|mercedes|\bvw\b|volkswagen|toyota|skoda|volvo|\bmini\b|panamera|macan|"
                 r"cayenne|\b911\b|model [3ysx]|lamborghini|aventador|ferrari|sportwagen|\bsuv\b|fahrzeug", name, re.I):
        return "car"
    return "other"


_NOT_FOR_GOALS = re.compile(r"jugend|kind|kinder|junior|kids|youth|child", re.I)  # a child's money is never counted
_RESERVE = re.compile(r"notgroschen|notreserve|reserve|notfall|emergency", re.I)    # the emergency fund only as a last resort


def _goal_account(facts: dict, profile: dict) -> str | None:
    """Where the goal would be saved: their biggest savings account that isn't a child's account or the emergency
    fund (live, Daniela's goal counted her daughter's "nicht antasten" account), unless their current goal uses it.
    None: the goal starts from zero."""
    own = (profile.get("goal") or {}).get("account_id")
    savings = [a for a in facts["accounts"] if a["type"] == "savings" and not _NOT_FOR_GOALS.search(a["name"])
               and not _RESERVE.search(a["name"])]
    savings.sort(key=lambda a: -a["balance"])
    return savings[0]["account_id"] if savings and savings[0]["account_id"] != own else None


def ask_search(product: str, clean: str, profile: dict, T) -> dict:
    """Nothing leaves the bank without the customer's yes: ask for the price, and offer to look it up, showing exactly
    the searches that would be sent (only the product's name with words like "Preis Schweiz"). The next message with
    only a price ("CHF 5'000") works as before (goalchat.complete)."""
    profile["pending_goal"] = {"name": product, "target_date": None, "at": time.time(), "de": T(True, False)}
    old = (profile.get("goal") or {}).get("name")
    return {"key": T(f"Was kostet «{product}»? Nenn mir den Preis, dann rechne ich es dir durch.",
                     f"How much is “{product}”? Tell me the price and I'll work it out for you."),
            "text": T(f"Schreib z. B. «CHF 5'000»; daraus mache ich auf Wunsch dein neues Sparziel «{product}»."
                      + (f" Bis dahin bleibt «{old}» dein Ziel." if old and old != product else "")
                      + "\nOder ich suche den Preis im Internet, wenn du es erlaubst. Dann gingen nur die Suchbegriffe unten hinaus, nichts über dich.",
                      f"Write e.g. “CHF 5,000”; if you like, I'll make “{product}” your new savings goal."
                      + (f" Until then, “{old}” stays your goal." if old and old != product else "")
                      + "\nOr I look the price up on the internet if you allow it. Only the search words below would leave the bank, nothing about you."),
            "step": None, "links": [], "source": "purchase", "intent": "price_consent", "checked": True, "profile_changed": True,
            "consent": {"query": clean, "kind": "price", "queries": _queries(product)}}


async def answer(question: str, facts: dict, profile: dict, approved: str | None = None) -> dict | None:
    """The whole answer, or None if the question isn't about a product (the normal chat answers then).
    approved: the search words the customer allowed (the "query" of an earlier ask_search); without them nothing is searched."""
    de = lang.german(question)
    T = (lambda d, e: d) if de else (lambda d, e: e)
    given = given_price(question) if AFFORD.search(question) else None
    if given:
        return _answer(question, facts, profile, T, de, T("Dein Kauf", "Your purchase"),
                       {"value": given, "kind": "given", "n": None, "text": ""}, None, None, [], [], None)
    # The product from the question by rules (instant); Apertus only if the rules find none, and at most 4 seconds.
    product = product_from_question(question)
    if not product:
        try:
            query = await asyncio.wait_for(websearch.plan_query(question, facts), ROUTER_SECONDS)
        except asyncio.TimeoutError:
            query = None
        product = product_of(query, question)
    if not product:
        return None
    clean = websearch.sanitize(f"{product} Preis Schweiz", facts, product=True)
    if not clean:
        return None
    product = product_of(clean, question) or product
    if approved and " ".join(approved.split()) != clean:  # Apertus named it a little differently this time: their yes counts
        named = product_of(" ".join(approved.split()), question)
        if named:
            product, clean = named, " ".join(approved.split())
    if approved is None or " ".join(approved.split()) != clean:
        return ask_search(product, clean, profile, T)
    results = await _results(product)
    product = canonical(product, results)  # "orsche panamera" -> "Porsche Panamera", as the sources write it
    clean = websearch.sanitize(f"{product} Preis Schweiz", facts, product=True) or clean
    prices = extract(product, results)

    if not prices:  # honest: searched, no price in the results. Never a guess, never a figure of their own.
        top = [r for r in results if all(t in f"{r['title']} {r['text']} {r['url']}".lower() for t in _tokens(product))][:3] or results[:3]
        sources = [{"n": i, "title": r["title"][:120] or websearch._domain(r["url"]), "url": r["url"],
                    "domain": websearch._domain(r["url"])} for i, r in enumerate(top, start=1)]
        # The next message with only a price ("CHF 5'000") makes it the new savings goal (goalchat.complete).
        profile["pending_goal"] = {"name": product, "target_date": None, "at": time.time(), "de": de}
        old = (profile.get("goal") or {}).get("name")
        return {"key": T(f"Für «{product}» habe ich im Netz keinen Preis gefunden.", f"I couldn't find a price for “{product}” online."),
                "text": T(f"Nenn mir den Preis, z. B. «CHF 5'000», dann erstelle ich dir daraus dein neues Sparziel «{product}»."
                          + (f"\nBis dahin bleibt «{old}» dein Ziel." if old and old != product else ""),
                          f"Tell me the price, e.g. “CHF 5,000”, and I'll make “{product}” your new savings goal."
                          + (f"\nUntil then, “{old}” stays your goal." if old and old != product else "")),
                "step": None, "links": [], "source": "purchase", "intent": "goal_price", "checked": True, "profile_changed": True,
                "web": {"query": clean, "sources": sources} if sources else None}

    used = sorted([p for p in prices if p["kind"] == "used"], key=lambda p: p["value"])
    other = sorted([p for p in prices if p["kind"] == "?"], key=lambda p: p["value"])
    anchor = pick_anchor(prices)
    price = anchor["value"]
    label = {"new": T("neu ab", "new from"), "?": T("Angebote um", "offers around") if SERVICE.search(product) else T("im Handel um", "in shops around"),
             "used": T("gebraucht ab", "used from")}[anchor["kind"]]
    used_from = used[0] if used and anchor["kind"] == "new" else None
    # The cheaper way: a real listed second-hand price, the lowest that is still sensible (>= 25% of new).
    cheaper = [p for p in used + other if 0.25 * price <= p["value"] < 0.75 * price] if anchor["kind"] == "new" else []
    alt_price = cheaper[0] if cheaper else None

    sources, quotes = [], []
    for p in [x for x in (anchor, used_from, alt_price) if x]:
        n = next((s["n"] for s in sources if s["url"] == p["url"]), None)
        if n is None:
            n = len(sources) + 1
            sources.append({"n": n, "title": p["title"][:120] or p["domain"], "url": p["url"], "domain": p["domain"]})
        p["n"] = n
        if not any(q["text"] == p["text"] for q in quotes):
            quotes.append({"id": f"{n}.{len(quotes) + 1}", "n": n, "text": p["text"], "domain": p["domain"], "title": p["title"], "url": p["url"]})
    return _answer(question, facts, profile, T, de, product, anchor, used_from, alt_price, sources, quotes, clean, label)


def _answer(question: str, facts: dict, profile: dict, T, de: bool, product: str, anchor: dict, used_from: dict | None,
            alt_price: dict | None, sources: list, quotes: list, clean: str | None, label: str | None = None) -> dict:
    price = anchor["value"]
    given = anchor["kind"] == "given"
    a = afford(price, facts)
    plan = _gap_plan(min(a["missing"], price), facts) if a["verdict"] != "yes" else None
    alt_a = afford(alt_price["value"], facts) if alt_price and a["verdict"] != "yes" else None
    alt_plan = _gap_plan(min(alt_a["missing"], alt_price["value"]), facts) if alt_a else None

    P, L = _fmt_chf(price), _fmt_chf(a["liquid"])
    key = f"{product}: {label} {P} [{anchor['n']}]." if not given else ""
    if used_from:
        key += T(f" Gebraucht ab {_fmt_chf(used_from['value'])} [{used_from['n']}].",
                 f" Used from {_fmt_chf(used_from['value'])} [{used_from['n']}].")
    if anchor["kind"] == "used":
        key += T(" Einen Neupreis habe ich nicht gefunden.", " I found no price for a new one.")
    day = _d(a["until"]).strftime("%d.%m." if de else "%d %b") if a["mode"] == "month" else ""
    month_lines = {
        "yes": T(f"Ja, das liegt drin: Bis zum Zahltag am {day} bleiben dir nach den Rechnungen {_fmt_chf(a.get('budget', 0))}; "
                 f"nach dem Kauf noch {_fmt_chf(a['after'])}, genug für deine üblichen Ausgaben ({_fmt_chf(a.get('need', 0))}).",
                 f"Yes, that works: until payday on {day} you have {_fmt_chf(a.get('budget', 0))} left after your bills; "
                 f"after buying it {_fmt_chf(a['after'])}, enough for your usual spending ({_fmt_chf(a.get('need', 0))})."),
        "tight": T(f"Knapp: Bis zum Zahltag am {day} bleiben dir nach den Rechnungen {_fmt_chf(a.get('budget', 0))}. Nach dem Kauf blieben "
                   f"{_fmt_chf(a['after'])} für {a.get('days', 0)} Tage, weniger als du sonst brauchst ({_fmt_chf(a.get('need', 0))}).",
                   f"Tight: until payday on {day} you have {_fmt_chf(a.get('budget', 0))} left after your bills. After buying it "
                   f"{_fmt_chf(a['after'])} would remain for {a.get('days', 0)} days, less than you usually need ({_fmt_chf(a.get('need', 0))})."),
        "no": T(f"Diesen Monat liegt das nicht drin: Bis zum Zahltag am {day} bleiben dir nach den Rechnungen nur {_fmt_chf(a.get('budget', 0))}.",
                f"Not this month: until payday on {day} you only have {_fmt_chf(a.get('budget', 0))} left after your bills."),
    }
    lines = [month_lines[a["verdict"]]] if a["mode"] == "month" else [{
        "yes": T(f"Ja, das kannst du dir leisten: Nach dem Kauf blieben {_fmt_chf(a['after'])}, mehr als deine Reserve von drei Monatsausgaben ({_fmt_chf(a['reserve'])}).",
                 f"Yes, you can afford it: {_fmt_chf(a['after'])} would remain, more than your reserve of three months of spending ({_fmt_chf(a['reserve'])})."),
        "tight": T(f"Bezahlen könntest du das, aber dann blieben nur {_fmt_chf(a['after'])}, weniger als eine Reserve von drei Monatsausgaben ({_fmt_chf(a['reserve'])}).",
                   f"You could pay for it, but only {_fmt_chf(a['after'])} would remain, less than a reserve of three months of spending ({_fmt_chf(a['reserve'])})."),
        "no": T(f"Leisten kannst du dir das heute nicht: Du hast {L} (ohne Säule 3a); mit einer Reserve von drei Monatsausgaben fehlen {_fmt_chf(a['missing'])}.",
                f"You can't afford it today: you have {L} (without pillar 3a); keeping a reserve of three months of spending, you're {_fmt_chf(a['missing'])} short."),
    }[a["verdict"]]]
    if given:
        key, lines = lines[0], lines[1:]

    routes = []
    if plan:
        if plan["capacity"] > 0 and plan["months_at_current_pace"]:
            routes.append({"label": T("So wie heute", "At today's pace"), "short": T("so wie heute", "at today's pace"),
                           "per_month": _fmt_chf(plan["capacity"]), "months": plan["months_at_current_pace"], "eta": plan["eta_current"]})
        if plan["levers"] and plan["months_with_plan"]:
            routes.append({"label": T("Mit deinem Plan", "With your plan"), "short": T("mit deinem Plan", "with your plan"),
                           "per_month": _fmt_chf(plan["plan_capacity"]), "months": plan["months_with_plan"], "eta": plan["eta_plan"]})
    if alt_a:
        alt_label = T("Occasion + Plan", "Used + plan") if alt_plan else T("Occasion", "Used")
        if alt_a["verdict"] in ("yes",):
            routes.append({"label": alt_label, "short": T(f"mit einer Occasion ab {_fmt_chf(alt_price['value'])}", f"with a used one from {_fmt_chf(alt_price['value'])}"),
                           "price": _fmt_chf(alt_price["value"]), "price_src": alt_price["n"], "per_month": None, "months": 0, "eta": None})
        elif alt_plan and alt_plan["months_with_plan"]:
            routes.append({"label": alt_label, "short": T(f"mit einer Occasion ab {_fmt_chf(alt_price['value'])} und deinem Plan",
                                                          f"with a used one from {_fmt_chf(alt_price['value'])} and your plan"),
                           "price": _fmt_chf(alt_price["value"]), "price_src": alt_price["n"],
                           "per_month": _fmt_chf(alt_plan["plan_capacity"]), "months": alt_plan["months_with_plan"], "eta": alt_plan["eta_plan"]})
    for r in routes:
        r["when"] = _month(r["eta"], de) if r["eta"] else T("heute", "today")
        r["span"] = _span(r["months"], de, False) if r["months"] else T("sofort", "now")
    small = a["mode"] == "month" and a.get("after", -1) >= 0  # a small buy they can pay this month: no savings plan for a cinema ticket
    if small:
        pass
    elif routes:
        best = min(routes, key=lambda r: r["months"])
        best["best"] = True
        lines.append(T(f"Am schnellsten {best['short']}: " + (f"{best['per_month']} im Monat, so hättest du das Geld dafür im {best['when']} zusammen (in {_span(best['months'], True)})."
                                                              if best["months"] else "das geht schon heute, mit Reserve."),
                       f"Fastest {best['short']}: " + (f"{best['per_month']} a month, and you'd have the money for it by {best['when']} (in {_span(best['months'], False)})."
                                                       if best["months"] else "that works today, reserve included.")))
    elif plan and plan["capacity"] <= 0 and not small:
        lines.append(T("Im Moment bleibt im Schnitt nichts übrig; zuerst braucht es Luft im Budget.",
                       "Right now nothing is left over on average each month; the budget needs room first."))
    if a["verdict"] != "yes" and not given and (profile.get("goal") or {}).get("name") and profile["goal"]["name"].lower() != product.lower():
        lines.append(T(f"Achtung: Dein Sparziel «{profile['goal']['name']}» braucht dieselbe Sparrate.",
                       f"Note: your goal “{profile['goal']['name']}” uses the same monthly savings."))
    step = (T(f"Übernimm «{product}» als Sparziel, dann siehst du jeden Monat, wo du stehst.",
              f"Make “{product}” your goal, and you'll see every month where you stand.")
            if a["verdict"] != "yes" and not given else
            T("Behalte die Tage bis zum Zahltag im Blick.", "Keep an eye on the days until payday.") if a["mode"] == "month" else
            T("Behalte auch nach dem Kauf eine Reserve von drei Monatsausgaben.", "Keep a reserve of three months of spending, also after buying it."))
    if given and a["verdict"] != "yes":
        step = T("Wenn es warten kann: Leg den Betrag in den nächsten Monaten zur Seite.", "If it can wait: put the amount aside over the next months.")

    account = _goal_account(facts, profile)
    offer = {"name": product, "kind": _kind(product), "target": round(price), "account_id": account}
    alt_offer = {**offer, "name": T(f"{product} (Occasion)", f"{product} (used)"), "target": round(alt_price["value"])} if alt_price else None
    levers = sorted((plan or {}).get("levers") or [], key=lambda l: -l["saving"])[:3]
    month = a["mode"] == "month"
    have = a["budget"] if month else a["liquid"]
    need_total = price + (a["need"] if month else a["reserve"])
    card = {
        "lang": "de" if de else "en", "product": product, "kind": _kind(product),
        "price": P, "price_src": anchor["n"],
        "price_label": label or T("dein Betrag", "your amount"),
        "used_from": _fmt_chf(used_from["value"]) if used_from else None, "used_src": used_from["n"] if used_from else None,
        "verdict": a["verdict"],
        "verdict_label": ({"yes": T("Liegt drin", "Fits this month"), "tight": T("Knapp", "Tight"),
                           "no": T("Diesen Monat nicht", "Not this month")} if month else
                          {"yes": T("Leistbar", "Affordable"), "tight": T("Nur ohne Reserve", "Only without a reserve"),
                           "no": T("Heute nicht leistbar", "Not affordable today")})[a["verdict"]],
        "have": _fmt_chf(a["budget"]) if month else L,
        "have_label": T(f"Bis zum Zahltag am {day}, nach Rechnungen", f"Until payday on {day}, after bills") if month
        else T("Auf deinen Konten (ohne Säule 3a)", "On your accounts (without pillar 3a)"),
        "progress": round(max(min(have / need_total, 1.0), 0.0), 3) if need_total else 0,
        "reserve": _fmt_chf(a["reserve"]),
        "reserve_label": T("Preis + übliche Ausgaben bis dahin", "Price + your usual spending until then") if month
        else T("Preis + Reserve von 3 Monatsausgaben", "Price + a reserve of 3 months of spending"),
        "need": _fmt_chf(need_total),
        "missing": _fmt_chf(a["missing"]) if a["missing"] > 0 else None, "missing_label": T("fehlen", "short"),
        "routes": [{k: r.get(k) for k in ("label", "price", "price_src", "per_month", "months", "when", "span", "best")} for r in routes],
        "routes_label": T("Wann du das Geld dafür zusammen hast", "When you'd have the money for it"),
        "levers": [{"label": T(f"{round(l['share'] * 100)}% weniger {_DE_CATS.get(l['category'], l['category'])}",
                               f"{round(l['share'] * 100)}% less {l['category'].lower()}"),
                    "saving": f"+{_fmt_chf(l['saving'])}", "path": l.get("path")} for l in levers],
        "levers_label": T("Deine Hebel, aus deinen Ausgaben", "Your levers, from your own spending"),
        "offer": offer if a["verdict"] != "yes" else None, "offer_label": T(f"Als Sparziel übernehmen ({P})", f"Make it my goal ({P})"),
        "alt_offer": alt_offer if a["verdict"] != "yes" else None,
        "alt_offer_label": T(f"Occasion als Ziel ({_fmt_chf(alt_price['value'])})", f"Used one as my goal ({_fmt_chf(alt_price['value'])})") if alt_price else None,
        "note": T("Berechnet aus deinen Konten; nichts wurde gesucht.", "Calculated from your accounts; nothing was searched.") if given else
        T("Preise aus öffentlichen Inseraten und vom Hersteller, kein Angebot. Gesucht wurde nur nach dem Produkt.",
          "Prices from public listings and the maker, not an offer. Only the product was searched."),
    }
    if given:
        card |= {"offer": None, "alt_offer": None, "product": T(f"{P} für deinen Kauf", f"{P} for your purchase"), "price": None}
    return {"key": key, "text": "\n".join(lines), "step": step, "links": [], "source": "purchase", "intent": "purchase",
            "checked": True, "web": {"query": clean, "sources": sources} if clean else None, "quotes": quotes, "purchase": card}
