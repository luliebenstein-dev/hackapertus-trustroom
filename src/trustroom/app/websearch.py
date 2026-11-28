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

import json
import os
import asyncio
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from . import llm

SEARCH_URL = os.getenv("SEARCH_URL", "").rstrip("/")
ENABLED = bool(SEARCH_URL)
MAX_RESULTS = 5
CACHE_SECONDS = 24 * 3600
# Results are kept on disk too: a question asked once is answered from the cache for a day, even if the search
# engines block in the meantime (live: Google and DuckDuckGo blocked after many test queries).
CACHE_FILE = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parent.parent / "data")) / "websearch-cache.json"
_cache: dict[tuple[str, str], tuple[float, list[dict]]] = {}


def _load_cache() -> None:
    try:
        raw = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        now = time.time()
        _cache.update({(e["q"], e["lang"]): (e["at"], e["results"]) for e in raw if now - e["at"] < CACHE_SECONDS})
    except (OSError, ValueError, KeyError, TypeError):
        pass


def _save_cache() -> None:
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()
        data = [{"q": q, "lang": lang, "at": at, "results": res} for (q, lang), (at, res) in _cache.items() if now - at < CACHE_SECONDS]
        fd, tmp = tempfile.mkstemp(dir=CACHE_FILE.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, CACHE_FILE)
    except OSError as error:
        print(f"web search cache not saved: {error}", flush=True)


_load_cache()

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
    r"health insurance|emergency fund|notgroschen|interest rate|zins\w*|"
    # prices, comparisons, current values: live, "Was kostet ein Tesla Model Y?" was never searched
    r"cost|costs|price\w*|was kostet|kostet|kosten|preis\w*|teuer|günstig|cheap\w*|"
    r"expensive|best(?!\s+(?:savings\s+)?month)|beste[mnrs]?\b(?!\s+monat)|compare|comparison|vergleich\w*|current|currently|aktuell\w*|today's|heutige\w*|"
    r"latest|news|neueste\w*|rate|rates|kurs\w*|typical|typisch\w*|üblich\w*|normal|in bern|in zürich|kanton\w*|canton\w*)\b",
    re.I)

# The customer asks for a web search in so many words: then a search is always tried.
EXPLICIT = re.compile(r"\b(search|google\w*|internet|web|look (?:it )?up|lookup|nachschau\w*|nachsehen|recherch\w*|"
                      r"im netz|such(?:e|en|st|t)|durchsuch\w*|find out|herausfinden)\b", re.I)  # not "such as", not "online shops"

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
Prices of products, current rates and comparisons are general knowledge too ("Tesla Model Y Preis Schweiz").
If the customer only asks whether you can search the web at all, reply NONE.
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


def worth_asking(question: str) -> bool:
    """Whether to ask Apertus at all if a search would help (a general question, or an explicit wish to search)."""
    return bool(GENERAL.search(question) or EXPLICIT.search(question) or PRICE.search(question))


async def plan_query(question: str, facts: dict) -> str | None:
    """Apertus decides whether to search and writes the query; the code then cleans it (sanitize)."""
    product = asks_price(question, facts)  # a price question: the product's model number may stay
    if not (ENABLED and llm.ENABLED):
        return None
    hint = ("\n\nThe customer explicitly asked for a web search: reply with a query for the general part of the "
            "question; reply NONE only if it is entirely about their own data.") if EXPLICIT.search(question) else ""
    try:
        response = await llm._client.chat.completions.create(
            model=llm.LLM_NAME, temperature=0, max_tokens=300,
            messages=[{"role": "system", "content": ROUTER_PROMPT + hint}, {"role": "user", "content": question[:600]}])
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


_MOJIBAKE = re.compile(r"Ã[\x80-\xbfÀ-ÿ]|Â[\x80-\xbf·°«»©®±´µ¶¹º¼½¾\xa0]|â€")


def fix_text(text: str) -> str:
    """Repair text some search engines decode wrongly: "MÃ¶glichkeit" -> "Möglichkeit", "Â·" -> "·". Live, such
    snippets were shown to the customer as quotes. Text that is fine is returned unchanged."""
    if not text or not _MOJIBAKE.search(text):
        return text
    for codec in ("cp1252", "latin-1"):
        try:
            fixed = text.encode(codec).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if not _MOJIBAKE.search(fixed):
            return fixed
    return text


async def search(query: str, language: str = "en") -> list[dict]:
    """Up to MAX_RESULTS results [{n, title, url, domain, snippet}], official sources first. [] on any problem."""
    if not ENABLED or not query:
        return []
    key = (query.lower(), language)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return [{**p, "title": fix_text(p.get("title", "")), "snippet": fix_text(p.get("snippet", ""))} for p in hit[1]]
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get(f"{SEARCH_URL}/search", params={"q": query, "format": "json", "language": language,
                                                                  "safesearch": 1})
            r.raise_for_status()
            items = r.json().get("results") or []
    except Exception as error:  # noqa: BLE001
        print(f"web search failed: {error}", flush=True)
        return []
    seen, picked = set(), []
    for item in sorted(items, key=lambda x: not _trusted(x.get("url", ""))):  # stable: engine order otherwise
        url, snippet = item.get("url") or "", fix_text(" ".join((item.get("content") or "").split()))
        domain = _domain(url)
        if not url.startswith("https://") or not snippet or domain in seen:
            continue
        seen.add(domain)
        picked.append({"title": fix_text(" ".join((item.get("title") or domain).split()))[:120], "url": url, "domain": domain,
                       "snippet": snippet[:420]})
        if len(picked) == MAX_RESULTS:
            break
    for i, p in enumerate(picked, start=1):
        p["n"] = i
    if picked:  # an empty result (e.g. all engines blocked) is not kept: the next try may find something
        _cache[key] = (time.time(), picked)
        _save_cache()
    return picked


_DATE_PREFIX = re.compile(r"^(?:[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}|\d{1,2}\.\d{1,2}\.\d{2,4}|\d{1,2}\. [A-Za-zä]+ \d{4})\s*(?:\.\.\.|…|—|-)?\s*")


def quote_options(results: list[dict], whole: bool = False) -> dict[str, dict]:
    """Each search result split into sentences with ids ("1.1", "1.2", …): Apertus picks ids, the customer sees the
    sentences word for word. A figure from the web never passes through the model's own wording."""
    out: dict[str, dict] = {}
    if whole:  # a document: each line (table row) is one option, short ones too ("Auszahlung: 8'742.35")
        for r in results:
            out[f"{r['n']}.1"] = {"id": f"{r['n']}.1", "n": r["n"], "text": r["snippet"][:300], "domain": r["domain"], "title": r["title"], "url": r["url"]}
        return out
    for r in results:
        text = _DATE_PREFIX.sub("", r["snippet"]).strip(" .…")
        parts = [p.strip(" …") for p in re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ0-9«\"„])|\s*(?:\.\.\.|…)\s*", text)]
        k = 0
        for part in parts:
            if len(part) < 25:
                continue
            k += 1
            out[f"{r['n']}.{k}"] = {"id": f"{r['n']}.{k}", "n": r["n"], "text": part.rstrip(" ,;:"), "domain": r["domain"],
                                    "title": r["title"], "url": r["url"]}
            if k == 4:
                break
    return out


def prompt_block(query: str, results: list[dict], document: str | None = None) -> str:
    lines = [f'Document: "{document}" (uploaded by the customer, read inside the bank)' if document else
             f'Search: "{query}" (general knowledge from public websites, NOT the customer\'s data)']
    options = quote_options(results, whole=bool(document))
    if document:
        return "\n".join(lines + [f"[{o['id']}] {o['text']}" for o in options.values()])
    for r in results:
        lines.append(f"[{r['n']}] {r['title']} ({r['domain']})")
        lines += [f"    [{o['id']}] {o['text']}" for o in options.values() if o["n"] == r["n"]]
    return "\n".join(lines)


WEB_RULES = """
<web_rules>
- The bank has searched the web for you for this question; the results are in <web>, split into numbered sentences.
  Never say that you can't search the web or have no internet access: you have the results.
- Your JSON gets one more field, "quotes": the ids of the sentences from <web> that answer the question, at most
  three, e.g. "quotes": ["1.2", "3.1"]. The bank shows them word for word, with their source, under your answer.
- In key, body and step never write a figure, limit, rate, price or date from <web>, not even as a word: the quoted
  sentences carry them. Say in your own words what they mean for the question, e.g. "The limit for 2026 did not
  change; the official figure is quoted below." Never combine or restate figures from different sentences.
- Pick only sentences that really answer the question, official sources (admin.ch, cantons, SNB) first. If none
  does, say so honestly and leave "quotes" empty.
- Never apply <web> to the customer's own accounts, rates or contracts: say nothing about their interest rate, fees
  or conditions unless <figures> shows it.
- This is general information, not advice for their personal situation.
</web_rules>"""


def status_note(status: str, enabled: bool) -> str:
    """What Apertus is told when there is no <web> block, so it never claims it "cannot search the web"."""
    if not enabled:
        return ("\n<web_status>The bank's web search is not set up. If the customer asks for something from the web, say "
                "you can only answer from their own data and general knowledge right now.</web_status>")
    if status == "off":
        return ("\n<web_status>The customer switched web search off in the settings. If they want something looked up on "
                "the web, tell them they can switch it on in the settings (gear icon).</web_status>")
    if status.startswith("ask:"):
        return (f"\n<web_status>The web was NOT searched. Below your answer the customer is asked whether the bank may look "
                f"this up; only these words would leave the bank: \"{status[4:]}\". Answer what their own data and general "
                "knowledge give, without figures you cannot support. Never say you searched, and never say you cannot search: "
                "they can allow it below.</web_status>")
    if status.startswith("nothing:"):
        return (f"\n<web_status>The bank searched the web for \"{status[8:]}\" and found nothing usable. Say so honestly "
                "and answer only what their own data shows.</web_status>")
    return ("\n<web_status>With the customer's permission the bank can look general facts up on the web (prices, laws, "
            "limits); this question did not need it. Never say that you cannot search the web or have no internet "
            "access.</web_status>")


# Apertus talking about its own rules instead of answering ("ich darf keine konkreten Zahlen nennen", "Platzhalter")
META_TALK = re.compile(r"platzhalter|placeholder|darf keine|keine (?:konkreten|spezifischen|genauen|erlaubten) (?:zahlen|beträge|angaben|werte)|"
                       r"kann (?:dir )?keine (?:konkreten|spezifischen|genauen)|(?:cannot|can't|can not|unable to) (?:give|provide|share|state)|"
                       r"no (?:specific )?figures|keine zahlen|nicht nennen|can't answer that reliably", re.I)


def ask_message(german: bool) -> dict:
    """What the customer reads when a general question needs the web and they haven't allowed it yet."""
    return ({"key": "Dafür bräuchte ich aktuelle Angaben aus dem Internet.",
             "text": "Wenn du willst, schlage ich es nach. Unten siehst du genau, welche Wörter dafür die Bank verlassen würden; "
                     "ohne dein Ja wird nichts gesendet."} if german else
            {"key": "For that I'd need current facts from the internet.",
             "text": "If you like, I'll look it up. Below you can see exactly which words would leave the bank; nothing is sent without your yes."})


async def step(question: str, facts: dict, approved: str | None, offer: bool, german: bool) -> dict:
    """The only place that decides whether anything goes to the web (main.py calls it before Apertus answers).

    Without the customer's yes nothing is sent: a general question gets an offer ("consent") with the exact words that
    would leave the bank; Apertus, which writes those words, runs inside the bank, and sanitize() has removed amounts,
    names, IBANs and their own account names. With their yes (approved: the words they saw), exactly those words are
    searched, cleaned once more; nothing else. Returns {"status", "web"?, "consent"?}."""
    if not (ENABLED and llm.ENABLED):
        return {"status": "not_needed"}
    if approved:
        query = sanitize(approved, facts, product=bool(asks_price(question, facts)))
        if not query:
            return {"status": "not_needed"}
        lang = "de" if asks_price(question, facts) or german else "en"
        try:
            found = await asyncio.wait_for(search(query, lang), 6.0)
        except asyncio.TimeoutError:
            found = []
        print(f"web search with the customer's consent: {query!r} -> {len(found)} results", flush=True)
        return {"web": {"query": query, "results": found}, "status": "found"} if found else {"status": f"nothing:{query}"}
    if not offer:
        return {"status": "off" if EXPLICIT.search(question) else "not_needed"}
    if worth_asking(question):
        try:
            query = await asyncio.wait_for(plan_query(question, facts), 4.0)
        except asyncio.TimeoutError:
            query = None
        if query:
            return {"status": f"ask:{query}", "consent": {"query": query, "kind": "web"}}
    return {"status": "not_needed"}


_QSTOP = re.compile(r"\b(was|wie|wo|wann|warum|wer|welche\w*|ist|sind|der|die|das|den|dem|des|ein\w*|ich|mir|mich|mein\w*|du|"
                    r"kannst|bitte|und|oder|in|im|am|an|auf|für|fuer|zu|zum|zur|von|vom|mit|bei|hoch|viel|"
                    r"what|how|much|many|is|are|the|a|an|of|in|on|for|to|my|me|i|does|do|this|that|there|it|high)\b", re.I)


def keyword_quotes(question: str, options: list[dict], top: int = 2) -> list[dict]:
    """Sentences from the found sources that share the most meaningful words (and numbers) with the question."""
    words = {w.lower()[:6] for w in re.findall(r"[^\W_]{3,}", _QSTOP.sub(" ", question))}
    scored = sorted(((sum(w in o["text"].lower() for w in words), -o["n"], o) for o in options), key=lambda x: (-x[0], -x[1]))
    best = [o for score, _, o in scored if score >= max(2, len(words) // 2)]
    return best[:top]
