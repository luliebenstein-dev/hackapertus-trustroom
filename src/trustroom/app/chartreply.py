"""A chart in the chat: "Can you show me my monthly spending over the last 6 months as a chart?" (a reference question).

The answer is a chart, not a sentence: the months the question names (spending.period), the series it asks for
(spending, income, both, or one category), each value from the bank's monthly figures. The browser draws it and can
pin it to the e-banking dashboard as a bar-chart widget (declarative format, starter/docs/custom-widgets.md).
"""
from __future__ import annotations

import re
from datetime import date

from . import spending
from .insights import _fmt_chf

CHART_Q = re.compile(r"\b(chart|diagramm\w*|grafik\w*|graphi\w*|graph|plot\w*|balken\w*|kurve|visuali\w*)\b", re.I)
_INCOME = re.compile(r"einnahm\w*|einkommen|income|lohn|gehalt|salary|in und out|rein und raus|ein und aus|money in|in and out", re.I)
_SPEND = re.compile(r"ausgab\w*|ausgegeben|spending|spent|out\b|raus|kosten|costs?", re.I)


def wanted(question: str) -> bool:
    return bool(CHART_Q.search(question)) and bool(_INCOME.search(question) or _SPEND.search(question) or spending._category(question))


def answer(question: str, facts: dict, de: bool) -> dict | None:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    p = spending.period(question, facts["months"], date.fromisoformat(facts["today"]))
    months = [m for m in p["months"] if not m["partial"]]
    if len(months) < 2:  # a chart over one month says little: the last six full months, as the reference question
        months = [m for m in facts["months"] if not m["partial"]][-6:]
    if not months:
        return None
    cat = spending._category(question)
    series = []
    if cat:
        series.append({"name": spending.DE_CAT.get(cat, cat) if de else cat, "values": [round(m["by_cat"].get(cat, 0.0), 2) for m in months]})
    else:
        if _INCOME.search(question):
            series.append({"name": T("Einnahmen", "Money in"), "values": [round(m["income"], 2) for m in months], "color": "#1F5C55"})
        if _SPEND.search(question) or not series:
            series.append({"name": T("Ausgaben", "Spending"), "values": [round(m["spending"], 2) for m in months], "color": "#D9A85C"})
    names = spending.DE_MONTHS if de else spending.EN_MONTHS
    labels = [f"{names[int(m['month'][5:7]) - 1][:3]} {m['month'][2:4]}" for m in months]
    span = T(f"{spending._mname(months[0]['month'], True)} bis {spending._mname(months[-1]['month'], True)}",
             f"{spending._mname(months[0]['month'], False)} to {spending._mname(months[-1]['month'], False)}")
    what = " & ".join(s["name"] for s in series)
    title = T(f"{what} pro Monat, {span}", f"{what} per month, {span}")
    lines = []
    for s in series:
        total, avg = sum(s["values"]), sum(s["values"]) / len(s["values"])
        hi = max(range(len(months)), key=lambda i: s["values"][i])
        lines.append(T(f"{s['name']}: zusammen {_fmt_chf(total)}, im Schnitt {_fmt_chf(avg)} pro Monat, am meisten im {spending._mname(months[hi]['month'], True)} ({_fmt_chf(s['values'][hi])}).",
                       f"{s['name']}: {_fmt_chf(total)} in total, {_fmt_chf(avg)} a month on average, the most in {spending._mname(months[hi]['month'], False)} ({_fmt_chf(s['values'][hi])})."))
    return {"key": T(f"Hier ist dein Diagramm: {title}.", f"Here is your chart: {title}."),
            "text": " ".join(lines) + T(" Transfers auf deine eigenen Konten zählen nicht als Ausgaben.", " Transfers to your own accounts don't count as spending."),
            "step": None, "links": [], "source": "facts", "intent": "chart", "checked": True,
            "chart": {"title": title, "labels": labels, "series": series, "unit": "CHF"},
            "suggestions": [T("Zeig die letzten 12 Monate als Diagramm", "Show the last 12 months as a chart"),
                            T("Einnahmen und Ausgaben als Diagramm", "Money in and out as a chart")]}
