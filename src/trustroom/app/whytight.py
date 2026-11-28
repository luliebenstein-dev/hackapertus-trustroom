"""Why is money tight this month? ("Warum ist es diesen Monat so knapp?")

Apertus answered it with "spending went up by CHF 67" (true, but not the reason) and, on a slow day, not within the
time limit. The reason is in the data, and the code can say it exactly: the bills still due until payday (the biggest
named), an income that usually comes but hasn't yet, what everyday life usually costs until payday, and whether they
spent more than usual (often they spent less). Every figure links to the payments or bookings behind it.
"""
from __future__ import annotations

import re
from datetime import date

from .insights import _fmt_chf

WHY = re.compile(r"\b(?:warum|wieso|weshalb|weswegen|why|how come)\b.{0,50}\b(?:knapp|eng|wenig|kein geld|so wenig|tight|short|"
                 r"so little|little left|low|nothing left|broke)\b", re.I)
DE_D = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
EN_M = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def wanted(question: str, facts: dict) -> bool:
    return bool(WHY.search(question) and facts.get("money_left") and facts.get("payday"))


def _exact(v: float) -> str:
    whole, cents = f"{abs(v):.2f}".split(".")
    return f"{'−' if v < 0 else ''}CHF {int(whole):,}".replace(",", "'") + (f".{cents}" if cents != "00" else "")


def answer(question: str, facts: dict, de: bool) -> dict:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    ml, k = facts["money_left"], facts.get("kpis") or {}
    day = lambda iso: (f"{DE_D[date.fromisoformat(iso).weekday()]} {int(iso[8:10])}.{int(iso[5:7])}." if de
                       else f"{int(iso[8:10])} {EN_M[int(iso[5:7]) - 1]}")
    bills = sorted([b for b in ml.get("bills") or [] if not b.get("to_own_account")], key=lambda b: -b["amount"])
    pending = "/payments?tab=pending"
    own = next((a.get("path") for a in facts["accounts"] if a["account_id"] == ml.get("account_id")), "/accounts")
    figures = [{"value": _exact(ml["bills_total"]), "means": T("Rechnungen bis zum Zahltag", "Bills until payday"), "path": pending},
               {"value": _exact(ml["after_bills"]), "means": T(f"Bleibt danach auf dem {ml['account_name']}", f"Left on {ml['account_name']} after them"), "path": own}]
    key = T(f"Weil bis zum Zahltag noch {_exact(ml['bills_total'])} an Rechnungen anstehen: Danach bleiben nur {_exact(ml['after_bills'])}.",
            f"Because {_exact(ml['bills_total'])} of bills are still due until payday: after them only {_exact(ml['after_bills'])} remain.")
    parts = []
    if bills:
        top = bills[:3]
        parts.append(T("Die grössten: ", "The biggest: ") + ", ".join(f"{b['payee']} {_exact(b['amount'])} ({day(b['due_date'])})" for b in top) + ".")
        figures += [{"value": _exact(b["amount"]), "means": T(f"Zahlung an {b['payee']}", f"Payment to {b['payee']}"), "path": pending} for b in top]
    for m in facts.get("missing_income") or []:
        parts.append(T(f"Dazu fehlt diesen Monat noch die Zahlung von {m['payer']} (sonst {_exact(m['usual_amount'])}, zuletzt am {day(m['last_date'])}).",
                       f"And the payment from {m['payer']} hasn't come this month (usually {_exact(m['usual_amount'])}, last on {day(m['last_date'])})."))
        if m.get("last_booking_id"):
            figures.append({"value": _exact(m["usual_amount"]), "means": T(f"Die letzte Zahlung von {m['payer']}", f"The last payment from {m['payer']}"),
                            "path": f"/movements?ids={m['last_booking_id']}"})
    if ml.get("expected_everyday") and ml.get("typical_everyday_per_day"):
        everyday = ml["expected_everyday"]
        parts.append(T(f"Für den Alltag brauchst du sonst etwa {_exact(ml['typical_everyday_per_day'])} pro Tag, bis zum Zahltag also rund {_fmt_chf(everyday)}.",
                       f"Everyday life usually costs you about {_exact(ml['typical_everyday_per_day'])} a day, so about {_fmt_chf(everyday)} until payday."))
        if ml.get("projected_buffer") is not None and ml["projected_buffer"] < 0:
            parts.append(T(f"Damit fehlen auf dem {ml['account_name']} voraussichtlich rund {_fmt_chf(-ml['projected_buffer'])}.",
                           f"So about {_fmt_chf(-ml['projected_buffer'])} will probably be missing on your {ml['account_name']}."))
    mtd, base = k.get("spending_mtd"), k.get("spending_mtd_baseline")
    if mtd is not None and base:
        if mtd <= base:
            parts.append(T(f"An deinen Ausgaben liegt es nicht: Diesen Monat waren es bisher {_fmt_chf(mtd)}, sonst um diese Zeit etwa {_fmt_chf(base)}.",
                           f"It's not your spending: this month so far {_fmt_chf(mtd)}, usually about {_fmt_chf(base)} by now."))
        else:
            parts.append(T(f"Ausgegeben hast du diesen Monat bisher {_fmt_chf(mtd)}, sonst um diese Zeit etwa {_fmt_chf(base)}.",
                           f"You've spent {_fmt_chf(mtd)} so far this month, usually about {_fmt_chf(base)} by now."))
        if k.get("spending_mtd_path"):
            figures.append({"value": _fmt_chf(mtd), "means": T("Ausgaben diesen Monat bisher", "Spent this month so far"), "path": k["spending_mtd_path"]})
    urgent = next((a for a in facts.get("alerts") or [] if a["severity"] == "urgent" and a.get("step")), None)
    step = urgent["step"] if urgent else T("Die Budgetberatung Schweiz hilft kostenlos und vertraulich, wenn es öfter so knapp wird.",
                                           "Budgetberatung Schweiz helps for free and in confidence if money is often this tight.")
    return {"key": key, "text": " ".join(parts), "step": step,
            "links": [{"label": T("Anstehende Zahlungen", "Upcoming payments"), "path": pending}],
            "source": "facts", "intent": "why_tight", "checked": True, "figures": figures}
