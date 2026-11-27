"""General knowledge from the web, without any customer data leaving the bank.

    customer asks a general question ("What's the pillar 3a maximum for 2026?")
        │
        ▼
    plan_query()  Apertus writes one short search query, or NONE if the answer is in the customer's own data
        │
        ▼
    sanitize()    the code removes every amount, number (except years), IBAN, e-mail, URL and every name it knows
        │         from the customer's data (their name, accounts, payees, employer, payers). Too little left: no search.
        ▼
    search()      the bank's own search service (SearXNG, self-hosted, open source) asks the search engines.
                  Only the cleaned query leaves the bank; the customer sees it under the answer, with the sources.

Figures from the web are only shown when they appear exactly like that in a source the sentence cites (chat.py).
Without SEARCH_URL (or without Apertus) there is no web search and everything works as before.
"""

from __future__ import annotations

import os
import re
import time
from urllib.parse import urlparse

import httpx

from . import llm

SEARCH_URL = os.getenv("SEARCH_URL", "").rstrip("/")
ENABLED = bool(SEARCH_URL)
# DuckDuckGo and Google often answer a self-hosted instance with a CAPTCHA; these engines answer reliably.
ENGINES = os.getenv("SEARCH_ENGINES", "brave,bing,yahoo")
MAX_RESULTS = 5
CACHE_SECONDS = 3600
_cache: dict[tuple[str, str], tuple[float, list[dict]]] = {}

# Official and non-commercial Swiss sources come first.
TRUSTED = ("admin.ch", "ch.ch", "snb.ch", "ahv-iv.ch", "budgetberatung.ch", "schulden.ch", "konsum.ch", "zh.ch", "be.ch",
           "bs.ch", "ag.ch", "sg.ch", "lu.ch", "ge.ch", "vd.ch", "ti.ch", "bag.admin.ch", "estv.admin.ch")

# A question that may need general knowledge: only then is Apertus asked whether to search at all.
GENERAL = re.compile(
    r"\b(what is|what's|what are|how does|how do|how big|how much should|how long should|should i|is it (?:a )?good|"
    r"explain|difference|meaning|mean for|in switzerland|swiss|was ist|was sind|wie funktioniert|wie hoch|wie gross|"
    r"wie viel sollte|erklär\w*|unterschied|bedeutet|lohnt sich|in der schweiz|schweiz\w*|maximum|maximal\w*|"
    r"höchst\w*|limit|rule|regel\w*|law|gesetz\w*|snb|saron|leitzins|policy rate|pillar|säule|ahv|bvg|pension\w*|"
    r"tax\w*|steuer\w*|leasing|lease|etf|inflation|prämienverbilligung|premium reduction|franchise|krankenkass\w*|"
    r"health insurance|emergency fund|notgroschen|interest rate|zins\w*)\b", re.I)

# A price question ("What does a Porsche 911 GT3 RS cost?", "Ich will auf einen Tesla sparen"): the product's price is
# general knowledge. Only the product goes out, never who asks or what they have.
PRICE = re.compile(
    r"\b(price\w*|preis\w*|kostet|kosten|costs?|how expensive|wie teuer|wie viel kostet|"
    r"save (?:up )?for|saving (?:up )?for|sparen (?:auf|für)|spare (?:auf|für)|anspar\w*|"
    r"(?:auf|für) (?:einen|eine|ein|den|die|das)\b.{1,40}\bsparen|want to buy|möchte\b.{1,40}\bkaufen|will\b.{1,40}\bkaufen)\b",
    re.I)


def asks_price(question: str, facts: dict | None = None) -> bool:
    """A question about what something costs, or the wish to save for a thing that isn't the customer's goal yet."""
    if not question or not PRICE.search(question):
        return False
    dream = ((facts or {}).get("dream") or {}).get("name") or ""
    explicit = re.search(r"\b(price\w*|preis\w*|kostet|costs?|how expensive|wie teuer|wie viel kostet)\b", question, re.I)
    return bool(explicit) or not (dream and dream.lower() in question.lower())


ROUTER_PROMPT = """You decide whether a customer's question to their bank's assistant needs general, public knowledge
that is not in their own bank data: Swiss laws and limits, official rates, how a product or rule works.

If it does, reply with ONE web search query of at most 8 words that would find the answer on Swiss sources, written
in the same language as the question (an English question gets an English query, a German one a German query). The query must contain NO personal data: no amounts, no names of people, no names of their
accounts, employer or payees, nothing about their situation, only the general topic.
If they name a product or thing they want to buy or save for (a car model, a watch, a bike, a trip), the query is
only that product's current price in Switzerland, e.g. "Porsche 911 GT3 RS Preis Schweiz". Keep the model name and
its model number exactly; nothing about who wants it or why.
If the answer is only in their own data (their balance, their spending, their payments), reply NONE.

Reply with the query or NONE, nothing else."""


# Words of generic banking products: an account called "Säule 3a" or "Notgroschen" says nothing about the person,
# and removing them would break general questions ("Säule 3a Maximalbetrag"). An account name with anything else
# in it ("Jugendsparkonto Lina", "Sparkonto Langfristig") is removed as a whole.
GENERIC = {"privatkonto", "sparkonto", "säule", "3a", "vorsorgekonto", "notgroschen", "depot", "konto", "lohnkonto",
           "private", "account", "savings", "pillar", "emergency", "fund", "reserve", "reserven", "rücklage", "sparen",
           "jugendsparkonto", "privat", "spar", "vorsorge"}


def _generic(name: str) -> bool:
    return all(w.lower() in GENERIC for w in re.split(r"[\s\-«»\"]+", name) if w)


def personal_terms(facts: dict) -> list[str]:
    """Every name from the customer's data that must never appear in a search query."""
    c = facts.get("customer") or {}
    terms = [c.get("first_name"), c.get("last_name")]
    terms += [a.get("name") for a in facts.get("accounts") or [] if a.get("name") and not _generic(a["name"])]
    terms += [u.get("payee") for u in facts.get("upcoming_30") or []]
    terms += [b.get("payee") for b in (facts.get("money_left") or {}).get("bills") or []]
    terms += [m.get("payer") for m in facts.get("missing_income") or []]
    terms += [g.get("account_name") for g in facts.get("goals") or [] if g.get("account_name") and not _generic(g["account_name"])]
    children = c.get("children")
    names = [k.get("name") if isinstance(k, dict) else k for k in children] if isinstance(children, list) else []
    terms += [n for n in names if isinstance(n, str)]
    if facts.get("payday"):
        terms.append(facts["payday"].get("employer"))
    adv = c.get("advisor") or {}
    terms.append(adv.get("name"))
    out = []
    for t in terms:
        if t and isinstance(t, str) and len(t.strip()) >= 3:
            out.append(t.strip())
    # Each part of a person's name on its own, too ("Widmer" from "Jana Widmer").
    for t in (c.get("first_name"), c.get("last_name"), adv.get("name"), *[n for n in names if isinstance(n, str)]):
        if t and isinstance(t, str):
            out += [w for w in re.split(r"[\s\-]+", t) if len(w) >= 3]
    return sorted(set(out), key=len, reverse=True)


_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[0-9A-Z]{2,4}){3,8}\b")
_EMAIL = re.compile(r"\S+@\S+")
_URL = re.compile(r"https?://\S+|www\.\S+")
_CURRENCY = r"(?:francs?|franken|chf|sfr\.?|fr\.|fr\b|eur\b|euros?|usd\b|€|\$)"  # longest first: "francs" is not "fr" + "ancs"
_AMOUNT = re.compile(_CURRENCY + r"\s*\d[\d'’.,]*|\d[\d'’.,]*\s*" + _CURRENCY, re.I)
_NUMBER = re.compile(r"\b\d[\d'’.,]*\b")
_YEAR = re.compile(r"^(19|20)\d\d$")


def _own_amounts(facts: dict) -> set[str]:
    """Whole francs of the customer's own figures (balances, goal, income): never kept as a "model number"."""
    values = [a.get("balance") for a in facts.get("accounts") or []]
    values += [(facts.get("dream") or {}).get(k) for k in ("target", "saved", "remaining")]
    values += [g.get(k) for g in facts.get("goals") or [] for k in ("current", "target")]
    values += [(facts.get("money_left") or {}).get(k) for k in ("after_bills", "balance")]
    return {str(int(abs(v))) for v in values if isinstance(v, (int, float))}


def sanitize(query: str | None, facts: dict, product: bool = False) -> str | None:
    """The query with everything personal removed, or None if nothing sensible is left."""
    if not query:
        return None
    q = re.sub(r"<think>.*?</think>", "", query, flags=re.S).strip()
    q = (q.splitlines() or [""])[0].strip().strip('"“”\'`').strip()
    if not q or q.upper().startswith("NONE"):
        return None
    for pattern in (_IBAN, _EMAIL, _URL, _AMOUNT):
        q = pattern.sub(" ", q)
    own = _own_amounts(facts) if product else set()

    def keep(m: re.Match) -> str:
        n = m.group(0)
        if _YEAR.match(n):
            return n  # years help, amounts don't
        # A product's model number ("Porsche 911", "iPhone 17"): short, without separators, not one of their figures.
        return n if product and re.fullmatch(r"\d{1,4}", n) and n not in own else " "
    q = _NUMBER.sub(keep, q)
    for term in personal_terms(facts):
        q = re.sub(r"(?<!\w)" + re.escape(term) + r"(?!\w)", " ", q, flags=re.I)
    q = re.sub(r"[^\w\s\-äöüÄÖÜàéèç.]", " ", q)
    q = " ".join(q.split())[:100]
    words = [w for w in q.split() if re.search(r"[A-Za-zÄÖÜäöü]", w)]
    return q if len(words) >= 2 else None


async def plan_query(question: str, facts: dict) -> str | None:
    """Apertus decides whether to search and writes the query; the code then cleans it (sanitize)."""
    product = asks_price(question, facts)
    if not (ENABLED and llm.ENABLED) or not (GENERAL.search(question) or product):
        return None
    try:
        response = await llm._client.chat.completions.create(
            model=llm.LLM_NAME, temperature=0, max_tokens=300,
            messages=[{"role": "system", "content": ROUTER_PROMPT}, {"role": "user", "content": question[:600]}])
        raw = response.choices[0].message.content or ""
    except Exception as error:  # noqa: BLE001 - no search is always a safe answer
        print(f"search planning failed: {error}", flush=True)
        return None
    return sanitize(raw, facts, product=product)


def _domain(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _trusted(url: str) -> bool:
    host = _domain(url)
    return any(host == t or host.endswith("." + t) for t in TRUSTED)


async def search(query: str, language: str = "en") -> list[dict]:
    """Up to MAX_RESULTS results [{n, title, url, domain, snippet}], official sources first. [] on any problem."""
    if not ENABLED or not query:
        return []
    key = (query.lower(), language)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get(f"{SEARCH_URL}/search", params={"q": query, "format": "json", "language": language,
                                                                  "safesearch": 1, **({"engines": ENGINES} if ENGINES else {})})
            r.raise_for_status()
            items = r.json().get("results") or []
    except Exception as error:  # noqa: BLE001
        print(f"web search failed: {error}", flush=True)
        return []
    seen, picked = set(), []
    for item in sorted(items, key=lambda x: not _trusted(x.get("url", ""))):  # stable: engine order otherwise
        url, snippet = item.get("url") or "", " ".join((item.get("content") or "").split())
        domain = _domain(url)
        if not url.startswith("https://") or not snippet or domain in seen:
            continue
        seen.add(domain)
        picked.append({"title": " ".join((item.get("title") or domain).split())[:120], "url": url, "domain": domain,
                       "snippet": snippet[:420]})
        if len(picked) == MAX_RESULTS:
            break
    for i, p in enumerate(picked, start=1):
        p["n"] = i
    _cache[key] = (time.time(), picked)
    return picked


def prompt_block(query: str, results: list[dict]) -> str:
    lines = [f'Search: "{query}" (general knowledge from public websites, NOT the customer\'s data)']
    for r in results:
        lines.append(f"[{r['n']}] {r['title']} ({r['domain']})\n    {r['snippet']}")
    return "\n".join(lines)


WEB_RULES = """
<web_rules>
- <web> holds general facts from public websites. Use it for laws, limits, rates and how things work in Switzerland,
  never as the customer's own data, and never in a calculation with their figures.
- Every sentence that uses <web> ends with the number of its source in brackets, e.g. "… is CHF 7'258 [1]."
- A figure from <web> may be written exactly as it appears in that source, in a sentence that cites it. No other
  figure from the web, no rounding, no figure you remember yourself.
- The price of a product: quote the prices exactly as a source writes them, with the currency, e.g. "from
  153.372 CHF to 340.980 CHF [4]". A model number ("911", "GT3", "Model 3") is never a price.
- Prefer official sources (admin.ch, cantons, SNB). If <web> doesn't answer the question, say so honestly.
- Never apply <web> to the customer's own accounts, rates or contracts: say nothing about their interest rate, fees
  or conditions unless <figures> shows it. Instead, say where they can check it (e.g. the account details).
- This is general information, not advice for their personal situation.
</web_rules>"""
