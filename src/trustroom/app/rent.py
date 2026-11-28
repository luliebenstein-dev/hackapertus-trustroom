"""Rent: "Did I pay my rent in each of the last 3 months?" (a reference question), answered from the bookings.

Live, Apertus answered it with three placeholders of the wrong meaning (Jana's monthly income instead of her rent).
Here the code reads the bookings of the last full months from the bank (GET /bookings with the customer's token),
finds the rent payments (outgoing, "Miete"/"Mietzins"/"rent" in the booking text, a standing order usually), and
checks month by month. Each payment is linked; the rent month the text names ("Miete November") is shown too.
"""
from __future__ import annotations

import calendar
import re
from datetime import date

import httpx

from . import bank

RENT_Q = re.compile(r"\b(miete\w*|mietzins\w*|rent)\b", re.I)
PAID_Q = re.compile(r"\b(bezahlt|gezahlt|überwiesen|ueberwiesen|beglichen|paid|pay|zahle|zahlte|abgebucht|belastet)\b", re.I)
RENT = re.compile(r"\b(?:miete|mietzins|rent)\b(?!\s*&)", re.I)  # not "Anteil Miete & Haushalt" (a flatmate paying in)
_NUM = {"zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
DE_M = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
EN_M = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def wanted(question: str) -> bool:
    return bool(RENT_Q.search(question) and PAID_Q.search(question))


def _months_back(question: str) -> int:
    m = re.search(r"\b(\d{1,2}|" + "|".join(_NUM) + r")\s+(?:monat\w*|months?)\b", question, re.I)
    n = (int(m.group(1)) if m.group(1).isdigit() else _NUM[m.group(1).lower()]) if m else 3
    return max(1, min(n, 12))


def _chf(v: float) -> str:
    whole, cents = f"{abs(v):.2f}".split(".")
    return f"CHF {int(whole):,}".replace(",", "'") + (f".{cents}" if cents != "00" else "")


async def answer(token: str, question: str, facts: dict, de: bool) -> dict | None:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    today = date.fromisoformat(facts["today"])
    n = _months_back(question)
    full = [m["month"] for m in facts["months"] if not m["partial"]][-n:]  # the last n full months
    if not full:
        return None
    start = f"{full[0]}-01"
    end = f"{full[-1]}-{calendar.monthrange(int(full[-1][:4]), int(full[-1][5:7]))[1]:02d}"
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.get(f"{bank.BANKING_API_URL}/bookings", headers={"Authorization": f"Bearer {token}"},
                               params={"from": start, "to": end, "limit": 1000})
            r.raise_for_status()
            items = r.json().get("items", [])
    except (httpx.HTTPError, ValueError) as error:
        print(f"bookings failed: {error}", flush=True)
        return None
    rents = [b for b in items if b.get("amount", 0) < 0 and RENT.search(b.get("booking_text") or "")]
    names = DE_M if de else EN_M
    mname = lambda ym: f"{names[int(ym[5:7]) - 1]} {ym[:4]}"
    if not rents:
        if facts.get("loans"):
            return {"key": T("Du zahlst keine Miete: Du wohnst im eigenen Haus.", "You don't pay rent: you live in your own home."),
                    "text": T("Statt Miete zahlst du Hypothekarzinsen; frag mich zum Beispiel, wie viel Zins du letztes Jahr bezahlt hast.",
                              "Instead of rent you pay mortgage interest; ask me for example how much interest you paid last year."),
                    "step": None, "links": [], "source": "facts", "intent": "rent", "checked": True}
        return {"key": T(f"In den letzten {n} Monaten finde ich keine Mietzahlung.", f"I find no rent payment in the last {n} months."),
                "text": T("Keine Buchung mit «Miete» im Text. Zahlst du die Miete von einem anderen Konto?", "No booking with “rent” in its text. Do you pay it from another account?"),
                "step": None, "links": [], "source": "facts", "intent": "rent", "checked": True}
    by_month: dict[str, list[dict]] = {m: [] for m in full}
    for b in rents:
        by_month.setdefault(b["booking_date"][:7], []).append(b)
    missing = [m for m in full if not by_month.get(m)]
    lines = []
    for m in full:
        for b in by_month.get(m, []):
            named = re.search(r"miete\s+(" + "|".join(DE_M) + r")", b.get("booking_text") or "", re.I)  # "Miete November"
            i = [x.lower() for x in DE_M].index(named.group(1).lower()) if named else None
            label = T(f" (Miete {DE_M[i]})", f" (rent for {EN_M[i]})") if i is not None else ""
            day = f"{b['booking_date'][8:10]}.{b['booking_date'][5:7]}." if de else f"{int(b['booking_date'][8:10])} {EN_M[int(b['booking_date'][5:7]) - 1][:3]}"
            lines.append(f"{day} {_chf(-b['amount'])}{label}")
    payee = rents[-1].get("counterparty_name") or T("deine Vermietung", "your landlord")
    ids = [b["booking_id"] for b in rents if b["booking_date"][:7] in full]
    links = [{"label": T("Mietzahlungen ansehen", "See the rent payments"), "path": f"/movements?ids={','.join(ids)}"}] if ids else []
    upcoming = next((u for u in facts.get("upcoming_30") or [] if u.get("payee") == payee), None)
    nxt = T(f" Die nächste ist am {upcoming['due_date'][8:10]}.{upcoming['due_date'][5:7]}. fällig.", f" The next one is due on {int(upcoming['due_date'][8:10])} {EN_M[int(upcoming['due_date'][5:7]) - 1][:3]}.") if upcoming else ""
    if not missing:
        key = T(f"Ja, in jedem der letzten {n} Monate ist die Miete bezahlt worden.", f"Yes, your rent was paid in each of the last {n} months.")
    else:
        key = T(f"Nein: Im {', '.join(mname(m) for m in missing)} finde ich keine Mietzahlung.", f"No: I find no rent payment in {', '.join(mname(m) for m in missing)}.")
    text = T(f"An {payee}: ", f"To {payee}: ") + "; ".join(lines) + "." + nxt
    amounts = {_chf(-b["amount"]) for b in rents if b["booking_date"][:7] in full}
    figures = [{"value": v, "means": T(f"Mietzahlung an {payee}", f"Rent paid to {payee}"), "path": links[0]["path"]} for v in amounts] if links else []
    return {"key": key, "text": text, "step": None, "links": links, "source": "facts", "intent": "rent", "checked": True, "figures": figures}
