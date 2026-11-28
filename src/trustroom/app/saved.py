"""How much did I save? ("Wie hoch war meine Sparquote letztes Jahr?", "What was my savings rate last year?")

Apertus got these wrong or gave up ("I can't answer that reliably"), although the bank has the exact figures: per
month the money in, the money out (without transfers to the customer's own accounts) and what was kept. The code sums
them for the period the question names (spending.period: a month, the last N months, this year, last year; default
the last 12 full months) and says the rate, the amount kept, and the best and weakest month. Each figure is linked.
"""
from __future__ import annotations

import re
from datetime import date

from . import spending
from .insights import _fmt_chf

SAVED_Q = re.compile(r"\b(?:spar-?quote|sparrate|sparanteil|savings? rate|rate of saving|"
                     r"wie ?viel (?:habe|hab|konnte) ich (?:\w+ ){0,4}(?:gespart|zur seite gelegt|übrig(?: behalten)?)|"
                     r"(?:was|wie ?viel) (?:ist|bleibt|blieb) (?:mir )?(?:\w+ ){0,3}übrig geblieben|"
                     r"how much (?:did|have|could|would|will) i (?:\w+ ){0,3}(?:save|saved|put aside|keep|kept)|"
                     r"wie ?viel (?:würde|werde|könnte) ich (?:\w+ ){0,4}(?:sparen|behalten|übrig haben)|"
                     r"what did i (?:save|keep)|wie ?viel (?:prozent|%) (?:\w+ ){0,4}spare ich|wie ?viel spare ich|"
                     r"what (?:percent(?:age)?|share) of my (?:income|salary) do i save|how much (?:do|am) i sav(?:e|ing))\b", re.I)


def wanted(question: str, facts: dict) -> bool:
    return bool(SAVED_Q.search(question)) and any(not m["partial"] for m in facts.get("months") or [])


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%".replace(".0%", "%")


def answer(question: str, facts: dict, de: bool) -> dict | None:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    p = spending.period(question, facts["months"], date.fromisoformat(facts["today"]))
    if not p["explicit"]:  # no period named: the last 12 full months, as the room shows it
        p = {"months": [m for m in facts["months"] if not m["partial"]][-12:], "kind": "range", "explicit": False}
    ms = p["months"]
    if not ms:
        return None
    income, out = sum(m["income"] for m in ms), sum(m["spending"] for m in ms)
    kept = income - out
    when = spending._label(p, de)
    path = spending._path(p, facts)
    if income <= 0:
        return {"key": T(f"{when[0].upper() + when[1:]} ist kein Geld eingegangen, eine Sparquote gibt es dafür nicht.",
                         f"No money came in {when}, so there is no savings rate."),
                "text": "", "step": None, "links": [], "source": "facts", "intent": "saved", "checked": True}
    rate = kept / income
    key = (T(f"Deine Sparquote {when}: {_pct(rate)}. Du hast {_fmt_chf(kept)} behalten.",
             f"Your savings rate {when}: {_pct(rate)}. You kept {_fmt_chf(kept)}.") if kept >= 0 else
           T(f"{when[0].upper() + when[1:]} hast du {_fmt_chf(-kept)} mehr ausgegeben als eingenommen (Sparquote {_pct(rate)}).",
             f"{when[0].upper() + when[1:]} you spent {_fmt_chf(-kept)} more than came in (savings rate {_pct(rate)})."))
    lines = [T(f"Eingenommen {_fmt_chf(income)}, ausgegeben {_fmt_chf(out)} (ohne Überträge auf deine eigenen Konten).",
               f"Money in {_fmt_chf(income)}, money out {_fmt_chf(out)} (without transfers to your own accounts).")]
    figures = [{"value": _fmt_chf(income), "means": T(f"Eingenommen {when}", f"Money in {when}"), "path": path},
               {"value": _fmt_chf(out), "means": T(f"Ausgegeben {when}", f"Money out {when}"), "path": path}]
    if len(ms) > 1:
        best, worst = max(ms, key=lambda m: m["net"]), min(ms, key=lambda m: m["net"])
        plus = sum(1 for m in ms if m["net"] >= 0)
        lines.append(T(f"In {plus} von {len(ms)} Monaten blieb etwas übrig. Am meisten im {spending._mname(best['month'], True)} "
                       f"({_fmt_chf(best['net'])}), am wenigsten im {spending._mname(worst['month'], True)} ({_fmt_chf(worst['net'])}).",
                       f"Something was left in {plus} of {len(ms)} months. The most in {spending._mname(best['month'], False)} "
                       f"({_fmt_chf(best['net'])}), the least in {spending._mname(worst['month'], False)} ({_fmt_chf(worst['net'])})."))
        figures += [{"value": _fmt_chf(best["net"]), "means": T("Bester Monat", "Best month"), "path": best.get("movements_path")},
                    {"value": _fmt_chf(worst["net"]), "means": T("Schwächster Monat", "Weakest month"), "path": worst.get("movements_path")}]
    if re.search(r"\b(per year|a year|each year|yearly|pro jahr|im jahr|jährlich|aufs jahr)\b", question, re.I) and not p.get("year"):
        # "How much would I keep per year at the average of the last six months?": the monthly average times twelve
        per_month = kept / len(ms)
        key = T(f"Im Schnitt der {len(ms)} Monate behältst du {_fmt_chf(per_month)} im Monat, aufs Jahr gerechnet {_fmt_chf(per_month * 12)}.",
                f"At the average of these {len(ms)} months you keep {_fmt_chf(per_month)} a month, {_fmt_chf(per_month * 12)} a year.")
    if p.get("year") and len(ms) < 12 and not any(m["partial"] for m in ms):
        lines.append(T(f"Die Daten der Bank reichen für {p['year']} {len(ms)} Monate zurück.", f"The bank's data covers {len(ms)} months of {p['year']}."))
    return {"key": key, "text": " ".join(lines), "step": None, "links": [{"label": T("Buchungen ansehen", "See the bookings"), "path": path}] if path else [],
            "source": "facts", "intent": "saved", "checked": True, "figures": figures,
            "suggestions": [T("Wofür gebe ich am meisten aus?", "What do I spend the most on?"),
                            T("Wo kann ich sparen?", "Where can I save?")]}
