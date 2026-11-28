"""Exact answers for everyday questions Apertus could not back with figures (found in a 42-question live check):

- incoming: "Hat Patrick schon bezahlt?", "Did Anna send the money?": the incoming bookings from that name.
- subscriptions: "Welche Abos habe ich?": recurring payments for phone, internet and subscriptions (account and cards).
- positions: "What is my biggest position?": the securities account's positions with value and weight.
- housing: "Wie viel kostet mich das Haus im Monat?": housing and energy, plus mortgage interest where there is one.

Each one returns None when it can't answer for sure; the chat then goes on as before.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta

import httpx

from . import bank, cards
from .insights import _fmt_chf, categorise

DE_D = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
EN_M = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _day(iso: str, de: bool) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{DE_D[d.weekday()]} {d.day}.{d.month}." if de else f"{d.day} {EN_M[d.month - 1]}"


def _exact(v: float) -> str:
    whole, cents = f"{abs(v):.2f}".split(".")
    return f"CHF {int(whole):,}".replace(",", "'") + (f".{cents}" if cents != "00" else "")


async def _bookings(token: str, start: str, end: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=15) as http:
        r = await http.get(f"{bank.BANKING_API_URL}/bookings", headers={"Authorization": f"Bearer {token}"},
                           params={"from": start, "to": end, "limit": 1000})
        r.raise_for_status()
        return r.json().get("items", [])


# --- incoming: has someone paid? ----------------------------------------------------------------------

INCOMING_Q = re.compile(r"\b(?:(?:hat|haben|ist)\s+(?:\w+\s+){1,4}(?:bezahlt|überwiesen|ueberwiesen|gezahlt|geschickt|eingegangen|gekommen|zurückgezahlt)|"
                        r"(?:zahlung|geld|überweisung)\s+(?:von|vo)\s+\w+|"
                        r"(?:did|has|have)\s+(?:\w+\s+){1,4}(?:pay|paid|send|sent|transfer|transferred)|(?:payment|money)\s+from\s+\w+)\b", re.I)
_SKIP = {"hat", "haben", "ist", "schon", "bereits", "noch", "mir", "mich", "uns", "das", "die", "der", "den", "geld", "zahlung", "lohn",
         "miete", "von", "vo", "did", "has", "have", "the", "money", "payment", "from", "yet", "already", "me", "us", "this", "month",
         "diesen", "monat", "bezahlt", "überwiesen", "gezahlt", "geschickt", "eingegangen", "gekommen", "pay", "paid", "send", "sent"}


def incoming_wanted(question: str) -> bool:
    return bool(INCOMING_Q.search(question))


async def incoming(token: str, question: str, facts: dict, de: bool) -> dict | None:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    words = [w for w in re.findall(r"[A-Za-zÀ-ÿ'-]{3,}", question) if w.lower() not in _SKIP]
    if not words:
        return None
    today = date.fromisoformat(facts["today"])
    try:
        items = await _bookings(token, (today - timedelta(days=120)).isoformat(), today.isoformat())
    except (httpx.HTTPError, ValueError):
        return None
    own = {a.get("account_id") for a in facts.get("accounts") or []}
    got = [b for b in items if b.get("amount", 0) > 0 and b.get("counterparty_name")
           and any(re.search(rf"\b{re.escape(w)}\b", b["counterparty_name"], re.I) for w in words)
           and b.get("transaction_type") != "internal_transfer"]
    if not got:
        return None
    got.sort(key=lambda b: b["booking_date"])
    who = got[-1]["counterparty_name"]
    got = [b for b in got if b["counterparty_name"] == who]
    last = got[-1]
    this_month = [b for b in got if b["booking_date"][:7] == facts["today"][:7]]
    figures = [{"value": _exact(last["amount"]), "means": T(f"Zahlung von {who}", f"Payment from {who}"), "path": f"/movements?ids={last['booking_id']}"}]
    links = [{"label": T("Zahlungen ansehen", "See the payments"), "path": f"/movements?ids={','.join(b['booking_id'] for b in got[-6:])}"}]
    if this_month:
        b = this_month[-1]
        key = T(f"Ja: {who} hat am {_day(b['booking_date'], True)} {_exact(b['amount'])} überwiesen.",
                f"Yes: {who} sent {_exact(b['amount'])} on {_day(b['booking_date'], False)}.")
        text = ""
    else:
        key = T(f"Diesen Monat noch nicht: Von {who} ist noch nichts eingegangen.", f"Not yet this month: nothing has come in from {who}.")
        text = T(f"Zuletzt kamen am {_day(last['booking_date'], True)} {_exact(last['amount'])}" + (f" («{last['booking_text']}»)." if last.get("booking_text") else "."),
                 f"The last payment was {_exact(last['amount'])} on {_day(last['booking_date'], False)}" + (f" (“{last['booking_text']}”)." if last.get("booking_text") else "."))
    return {"key": key, "text": text, "step": None, "links": links, "source": "facts", "intent": "incoming", "checked": True, "figures": figures}


# --- subscriptions -----------------------------------------------------------------------------------

SUBS_Q = re.compile(r"\b(?:welche|meine|alle|wie ?viele|liste|zeig\w*|which|what|my|all|list|show)\b.{0,30}\b(?:abos?|abonnement\w*|subscriptions?|streaming\w*)\b|"
                    r"\b(?:abos?|abonnement\w*|subscriptions?)\b.{0,20}\b(?:habe ich|hab ich|do i have|have i got)\b", re.I)
_SUB_BRANDS = re.compile(r"\b(netflix|spotify|disney|apple\.com|icloud|youtube|dazn|sky|teleclub|zattoo|audible|amazon prime|prime video|"
                         r"dropbox|google one|microsoft|adobe|chatgpt|openai|nzz|tages-anzeiger|tamedia|blick|swisscom|sunrise|salt|wingo|yallo|"
                         r"m-budget mobile|quickline|init7|fitness|gym|activ fitness|fitnesspark)\b", re.I)


def subs_wanted(question: str) -> bool:
    return bool(SUBS_Q.search(question))


async def subscriptions(token: str, question: str, facts: dict, de: bool) -> dict | None:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    full = [m["month"] for m in facts["months"] if not m["partial"]][-3:]
    if not full:
        return None
    start, end = f"{full[0]}-01", facts["today"]
    try:
        items = await _bookings(token, start, end)
        card_items = await cards._transactions(token, start, end)
    except (httpx.HTTPError, ValueError):
        return None
    seen: dict[str, dict] = defaultdict(lambda: {"months": set(), "last": 0.0, "date": ""})
    for b in items:
        name = b.get("counterparty_name") or ""
        if b.get("amount", 0) < 0 and name and (categorise(b) == "Phone, internet & subscriptions" or _SUB_BRANDS.search(f"{name} {b.get('booking_text') or ''}")):
            s = seen[name]; s["months"].add(b["booking_date"][:7])
            if b["booking_date"] >= s["date"]:
                s["last"], s["date"] = -b["amount"], b["booking_date"]
    for t in card_items:
        name = t.get("merchant_name") or ""
        if t.get("amount_chf", 0) > 0 and _SUB_BRANDS.search(f"{name} {t.get('merchant_text') or ''}"):
            d = (t.get("transaction_date") or t.get("booking_date") or t.get("date") or "")[:10]
            s = seen[name]; s["months"].add(d[:7])
            if d >= s["date"]:
                s["last"], s["date"] = t["amount_chf"], d
    regular = sorted(((n, s) for n, s in seen.items() if len(s["months"]) >= 2), key=lambda x: -x[1]["last"])
    if not regular:
        return {"key": T("In den letzten drei Monaten finde ich keine regelmässigen Abos.", "I find no regular subscriptions in the last three months."),
                "text": T("Gesucht habe ich nach Zahlungen für Handy, Internet, Streaming und ähnliches, die jeden Monat kommen.",
                          "I looked for payments for phone, internet, streaming and similar that come every month."),
                "step": None, "links": [], "source": "facts", "intent": "subscriptions", "checked": True}
    total = sum(s["last"] for _, s in regular)
    listing = ", ".join(f"{n} {_exact(s['last'])}" for n, s in regular[:10])
    key = T(f"{len(regular)} regelmässige Abos und Verträge, zusammen etwa {_fmt_chf(total)} im Monat.",
            f"{len(regular)} regular subscriptions and contracts, about {_fmt_chf(total)} a month together.")
    text = T(f"{listing}. Gezählt habe ich, was in mindestens zwei der letzten drei Monate abgebucht wurde (Konto und Karten).",
             f"{listing}. Counted: what was charged in at least two of the last three months (account and cards).")
    figures = [{"value": _exact(s["last"]), "means": T(f"Letzte Zahlung an {n}", f"Last payment to {n}"), "path": "/movements"} for n, s in regular[:10]]
    return {"key": key, "text": text, "step": None, "links": [], "source": "facts", "intent": "subscriptions", "checked": True, "figures": figures}


# --- portfolio positions ------------------------------------------------------------------------------

POS_Q = re.compile(r"\b(?:positionen?|positions?|holdings?|grösste\w* anlage|groesste\w* anlage|biggest (?:investment|holding|position)|"
                   r"largest (?:investment|holding|position)|welche (?:fonds|etfs?|aktien|titel)|which (?:funds|etfs?|stocks|shares)|"
                   r"was (?:ist|habe ich) in meinem depot|what(?:'s| is| do i have) in my (?:portfolio|depot|securities account))\b", re.I)


def positions_wanted(question: str, facts: dict) -> bool:
    return bool(POS_Q.search(question) and (facts.get("portfolio") or {}).get("positions"))


def positions(question: str, facts: dict, de: bool) -> dict:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    p = facts["portfolio"]
    ps = sorted(p["positions"], key=lambda x: -x["value"])
    top = ps[0]
    key = T(f"Deine grösste Position: {top['name']} mit {_fmt_chf(top['value'])}, {top['weight_pct']:.0f}% deines Depots.",
            f"Your biggest position: {top['name']} at {_fmt_chf(top['value'])}, {top['weight_pct']:.0f}% of your portfolio.")
    text = T(f"Alle {len(ps)} Positionen: ", f"All {len(ps)} positions: ") + "; ".join(
        f"{x['name']} {_fmt_chf(x['value'])} ({x['weight_pct']:.0f}%)" for x in ps) + T(
        f". Zusammen {_fmt_chf(p['value'])}. Das ist eine Übersicht, keine Anlageberatung.", f". Together {_fmt_chf(p['value'])}. This is an overview, not investment advice.")
    path = p.get("path") or "/accounts"
    figures = [{"value": _fmt_chf(x["value"]), "means": x["name"], "path": path} for x in ps] + [
        {"value": _fmt_chf(p["value"]), "means": T("Wert des Depots", "Portfolio value"), "path": path}]
    return {"key": key, "text": text, "step": None, "links": [{"label": T("Depot öffnen", "Open portfolio"), "path": path}],
            "source": "facts", "intent": "positions", "checked": True, "figures": figures}


# --- housing costs ------------------------------------------------------------------------------------

HOUSING_Q = re.compile(r"\b(?:(?:was|wie ?viel) kostet (?:mich|uns) (?:das|unser|mein|meine|die) (?:haus|eigenheim|wohnung|wohnen)|"
                       r"wohnkosten|kosten fürs wohnen|kosten für (?:das|unser|mein) (?:haus|wohnen|eigenheim)|"
                       r"what does (?:my|our|the) (?:house|home|flat|apartment) cost|housing costs?|cost of (?:my|our) (?:house|home))\b", re.I)


def housing_wanted(question: str) -> bool:
    return bool(HOUSING_Q.search(question))


def housing(question: str, facts: dict, de: bool) -> dict | None:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    full = [m for m in facts["months"] if not m["partial"]][-12:]
    if not full:
        return None
    energy = sum(m["by_cat"].get("Housing & energy", 0.0) for m in full) / len(full)
    loans = facts.get("loans")
    interest = loans["annual_interest"] / 12 if loans else 0.0
    total = energy + interest
    if loans:
        key = T(f"Dein Zuhause kostet dich etwa {_fmt_chf(total)} im Monat.", f"Your home costs you about {_fmt_chf(total)} a month.")
        text = T(f"Hypothekarzins etwa {_fmt_chf(interest)} im Monat (zu den heutigen Sätzen, {_fmt_chf(loans['annual_interest'])} im Jahr), "
                 f"dazu Wohnen & Energie laut deinen Buchungen (Nebenkosten, Strom, Heizung und ähnliches) im Schnitt {_fmt_chf(energy)} im Monat, letzte {len(full)} Monate.",
                 f"Mortgage interest about {_fmt_chf(interest)} a month (at today's rates, {_fmt_chf(loans['annual_interest'])} a year), "
                 f"plus housing & energy from your bookings (service charges, electricity, heating and the like) {_fmt_chf(energy)} a month on average, last {len(full)} months.")
    else:
        key = T(f"Fürs Wohnen gibst du im Schnitt {_fmt_chf(energy)} im Monat aus.", f"You spend {_fmt_chf(energy)} a month on housing on average.")
        text = T(f"Miete, Nebenkosten und Energie zusammen, Schnitt der letzten {len(full)} Monate.",
                 f"Rent, service charges and energy together, average of the last {len(full)} months.")
    return {"key": key, "text": text, "step": None, "links": [], "source": "facts", "intent": "housing", "checked": True,
            "figures": [{"value": _fmt_chf(energy), "means": T("Wohnen & Energie im Monat", "Housing & energy a month"), "path": "/movements"}]}
