"""Online shops: "How much did I spend at online shops last month?" (a reference question).

The account only shows the credit card bill as one amount; the purchases are the card's transactions, each with a
channel (online / pos). Online shops are the online purchases from merchants that sell goods (Zalando, Amazon,
Digitec, IKEA online, ...); subscriptions (Netflix, Spotify, iCloud), transport tickets (SBB, ZVV) and event tickets
are paid online too, but they are not shops, so they are named separately. Refunds count against their shop.
Read with the customer's token from the bank (GET /cards, /cards/{id}/transactions), summed by the code.
"""
from __future__ import annotations

import calendar
import re
from datetime import date

import httpx

from . import bank, spending
from .insights import _fmt_chf


def _exact(v: float) -> str:
    whole, cents = f"{abs(v):.2f}".split(".")
    return f"{'−' if v < 0 else ''}CHF {int(whole):,}.{cents}".replace(",", "'")

ONLINE_Q = re.compile(r"online.?(?:shop\w*|händler|haendler|einkäuf\w*|einkaeuf\w*|käuf\w*|kaeuf\w*|bestell\w*|gekauft|eingekauft|ausgegeben)|"
                      r"im (?:internet|netz) (?:gekauft|bestellt|eingekauft|ausgegeben)|(?:bought|shopped|spent|spend|buy) online|"
                      r"online (?:purchases?|stores?|retailers?)|e-?commerce", re.I)
# Paid online, but not a shop: subscriptions, transport, travel and event tickets.
NOT_A_SHOP = re.compile(r"\b(?:sbb|cff|ffs|zvv|bls|postauto|mvg|uber|bolt|spotify|netflix|apple\.com|icloud|dropbox|google|"
                        r"microsoft|youtube|disney|tamedia|tages-anzeiger|nzz|abo|ticketcorner|eventim|starticket|ticketmaster|"
                        r"booking\.com|airbnb|swiss\.com|easyjet|twint)\b", re.I)


def wanted(question: str) -> bool:
    return bool(ONLINE_Q.search(question))


async def _transactions(token: str, start: str, end: str) -> list[dict]:
    auth = {"Authorization": f"Bearer {token}"}
    out = []
    async with httpx.AsyncClient(timeout=15) as http:
        cards = (await http.get(f"{bank.BANKING_API_URL}/cards", headers=auth)).json()
        for c in cards.get("items", cards) if isinstance(cards, dict) else cards:
            cid = c.get("card_id") or c.get("id")
            r = await http.get(f"{bank.BANKING_API_URL}/cards/{cid}/transactions", headers=auth,
                               params={"from": start, "to": end, "limit": 1000})
            if r.status_code < 300:
                out += r.json().get("items", [])
    return out


async def answer(token: str, question: str, facts: dict, de: bool) -> dict | None:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    today = date.fromisoformat(facts["today"])
    p = spending.period(question, facts["months"], today)
    if not p["months"]:
        return None
    first, last = p["months"][0]["month"], p["months"][-1]["month"]
    start = f"{first}-01"
    end = facts["today"] if p["months"][-1]["partial"] else f"{last}-{calendar.monthrange(int(last[:4]), int(last[5:7]))[1]:02d}"
    try:
        items = await _transactions(token, start, end)
    except (httpx.HTTPError, ValueError) as error:
        print(f"card transactions failed: {error}", flush=True)
        return None
    online = [t for t in items if t.get("channel") == "online"]
    shops = [t for t in online if not NOT_A_SHOP.search(f"{t.get('merchant_name', '')} {t.get('merchant_text', '')}")]
    other = [t for t in online if t not in shops]
    total = round(sum(t["amount_chf"] for t in shops), 2)
    when = spending._label(p, de)
    by_shop: dict[str, float] = {}
    for t in shops:
        by_shop[t["merchant_name"]] = round(by_shop.get(t["merchant_name"], 0) + t["amount_chf"], 2)
    top = sorted(by_shop.items(), key=lambda kv: -kv[1])
    buys = [t for t in shops if t["amount_chf"] > 0]
    refunds = [t for t in shops if t["amount_chf"] < 0]
    if not shops:
        return {"key": T(f"Bei Online-Shops hast du {when} nichts ausgegeben.", f"You spent nothing at online shops {when}."),
                "text": T("Auf deinen Karten finde ich in dieser Zeit keinen Online-Einkauf.", "I find no online purchase on your cards in that time."),
                "step": None, "links": [], "source": "facts", "intent": "online_shops", "checked": True}
    listing = ", ".join(f"{name} {_exact(v)}" for name, v in top[:7]) + (T(" und weitere", " and more") if len(top) > 7 else "")
    text = T(f"{len(buys)} Einkäufe mit deiner Karte" + (f", {len(refunds)} Gutschrift eingerechnet" if len(refunds) == 1 else
                                                         f", {len(refunds)} Gutschriften eingerechnet" if refunds else "") + f": {listing}.",
             f"{len(buys)} purchases with your card" + (f", {len(refunds)} refund included" if len(refunds) == 1 else
                                                       f", {len(refunds)} refunds included" if refunds else "") + f": {listing}.")
    if other:
        names = ", ".join(sorted({t["merchant_name"] for t in other})[:5])
        text += T(f" Nicht mitgezählt, weil es keine Shops sind: online bezahlte Abos und Tickets ({_fmt_chf(sum(t['amount_chf'] for t in other))}: {names}).",
                  f" Not counted, as they are not shops: subscriptions and tickets paid online ({_fmt_chf(sum(t['amount_chf'] for t in other))}: {names}).")
    figures = [{"value": _fmt_chf(total), "means": T(f"Online-Einkäufe bei Shops {when}, mit deiner Karte", f"Online purchases at shops {when}, with your card"), "path": "/cards"}]
    figures += [{"value": _exact(v), "means": T(f"{name}, online mit deiner Karte {when}", f"{name}, online with your card {when}"), "path": "/cards"} for name, v in top[:7]]
    return {"key": T(f"Bei Online-Shops hast du {when} {_fmt_chf(total)} ausgegeben.", f"You spent {_fmt_chf(total)} at online shops {when}."),
            "text": text, "step": None, "links": [{"label": T("Kartentransaktionen", "Card transactions"), "path": "/cards"}],
            "source": "facts", "intent": "online_shops", "checked": True, "figures": figures}
