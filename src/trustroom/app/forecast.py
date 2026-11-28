"""Scenarios: "Komme ich in den nächsten 3 Monaten in einen Engpass?", "Was wäre, wenn ich jeden Monat 500 mehr ausgebe?",
"…wenn mein Lohn wegfällt?", "…wenn ich im Januar CHF 2'000 für Ferien ausgebe?".

The answer "until payday" ignored the months asked for. Here the code projects the money on all accounts (without
pillar 3a) month by month: it starts from today, takes off what is still due this month, and for each coming month
expects what came in and went out in the same month last year (that carries the 13th salary, the tax instalments,
the yearly premiums), or the average of the last six months where there is no last year. A scenario changes that
projection: more or less spending every month, a one-off expense in a month, or no salary. Two figures per month:
the balance at the month's end and, more cautious, the lowest point before the salary arrives (everything spent
first). Every figure is the code's sum of the bank's own monthly figures; the assumptions are said in the answer.
"""
from __future__ import annotations

import calendar
import re
from datetime import date

from . import amounts
from .insights import _fmt_chf
from .purchase import _NOT_FOR_GOALS

_NUM = {"ein": 1, "einen": 1, "eine": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8,
        "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "one": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
        "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
_HORIZON = re.compile(r"\b(\d{1,2}|" + "|".join(_NUM) + r")\s+(?:kommenden\s+|nächsten\s+|next\s+)?(?:monat\w*|months?)\b", re.I)
_YEAR_END = re.compile(r"\b(?:bis (?:zum )?ende (?:des )?jahr\w*|bis jahresende|end of (?:the |this )?year|until december)\b", re.I)
_HALF = re.compile(r"\b(?:halbes jahr|half a year|six months)\b", re.I)
_WORRY = re.compile(r"engpass|knapp|eng\b|eng werden|reicht\w*|ausgeh\w*|minus|pleite|überzieh\w*|run(?:s)? (?:out|short|dry)|shortfall|"
                    r"tight|squeeze|enough|short of money|broke|overdra\w*|prognose|forecast|vorschau|projection|entwickl\w*|"
                    r"wie (?:viel|sieht).*(?:ende|in \d)|how much will i have|where will i (?:be|stand)", re.I)
_WHAT_IF = re.compile(r"\b(?:was wäre,? wenn|was waere,? wenn|was passiert,? wenn|wenn ich|wenn mein\w*|wenn der|und wenn|falls ich|falls mein\w*|"
                      r"what if|if i|if my|and if|suppose|angenommen|szenario|scenario)\b", re.I)
_PAST = re.compile(r"\b(?:letzten|vergangenen|vorigen|last|past|previous)\s+(?:\d{1,2}|" + "|".join(_NUM) + r")\s+(?:monat\w*|months?)\b", re.I)
_MONTHLY = re.compile(r"\b(?:jeden monat|pro monat|im monat|monatlich\w*|a month|per month|each month|every month|monthly)\b", re.I)
_LESS = re.compile(r"\b(?:weniger|spare|sparen|einsparen|less|save|cut)\b", re.I)
_SPEND = re.compile(r"\b(?:ausgeb\w*|ausgabe\w*|kauf\w*|zahl\w*|bezahl\w*|kostet|kosten|spend\w*|buy\w*|pay\w*|cost\w*|mehr|more|extra|zusätzlich)\b", re.I)
_NO_SALARY = re.compile(r"\b(?:lohn|gehalt|salär|einkommen|salary|income|paycheck|job)\b.{0,40}\b(?:fällt weg|wegfällt|weg\b|ausfällt|fällt aus|"
                        r"verlier\w*|stops?|lose|lost|gone|ends?)|\b(?:ohne (?:lohn|gehalt|einkommen|job)|arbeitslos|job ?verlust|"
                        r"kündigung|gekündigt|unemployed|lose my job|without (?:my )?(?:salary|income|job))\b", re.I)
DE_M = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
EN_M = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
_MONTH_WORD = re.compile(r"\b(?:im |in |for )?(" + "|".join(DE_M + EN_M) + r")\b", re.I)


def _horizon(q: str, today: date) -> int | None:
    m = _HORIZON.search(q)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _NUM[m.group(1).lower()]
        return max(1, min(n, 12))
    if _HALF.search(q):
        return 6
    if _YEAR_END.search(q):
        return max(1, 12 - today.month)
    return None


def _amount(q: str) -> float | None:
    a = amounts.parse(q)
    if a and a.chf:
        return float(a.chf)
    cleaned = _HORIZON.sub(" ", q)
    cleaned = re.sub(r"\b20\d\d\b", " ", cleaned)  # a year is not an amount
    m = re.search(r"(?<![\w.])(\d{1,3}(?:['’]\d{3})+|\d+)(?:[.,](\d{1,2}))?(?![\w%])", cleaned)
    return float(m.group(1).replace("'", "").replace("’", "") + (f".{m.group(2)}" if m.group(2) else "")) if m else None


def scenario(q: str) -> dict:
    """What the question changes: {"monthly": ±CHF, "once": CHF, "once_month": 1-12 | None, "no_salary": bool}."""
    out = {"monthly": 0.0, "once": 0.0, "once_month": None, "no_salary": bool(_NO_SALARY.search(q))}
    if not _WHAT_IF.search(q) and not _MONTHLY.search(q):
        return out
    amount = _amount(q)
    if amount and amount > 0:
        if _MONTHLY.search(q):
            out["monthly"] = -amount if _LESS.search(q) else amount
        elif _SPEND.search(q) and not _LESS.search(q):
            out["once"] = amount
            m = _MONTH_WORD.search(q)
            if m:
                name = m.group(1).capitalize()
                out["once_month"] = (DE_M.index(name) if name in DE_M else EN_M.index(name)) + 1
    return out


def wanted(question: str, facts: dict) -> bool:
    today = date.fromisoformat(facts["today"])
    s = scenario(question)
    changes = bool(s["monthly"] or s["once"] or s["no_salary"])
    if _PAST.search(question):  # "in den letzten 3 Monaten": the past, answered from the bookings, not projected
        return False
    return bool((_horizon(question, today) or 0) >= 2 and (_WORRY.search(question) or changes)) or bool(_WHAT_IF.search(question) and changes)


def _add(ym: str, k: int) -> str:
    y, m0 = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f"{y + m0 // 12}-{m0 % 12 + 1:02d}"


def project(facts: dict, months: int, s: dict) -> dict:
    """Month by month: the balance at the end, and the lowest point before the salary arrives."""
    today = date.fromisoformat(facts["today"])
    full = [m for m in facts["months"] if not m["partial"]]
    by_ym = {m["month"]: m for m in full}
    recent = full[-6:]
    avg_in = sum(m["income"] for m in recent) / len(recent)
    avg_out = sum(m["spending"] for m in recent) / len(recent)
    salary = float((facts.get("payday") or {}).get("last_amount") or 0)
    ml = facts.get("money_left") or {}
    this = today.strftime("%Y-%m")
    days_left = calendar.monthrange(today.year, today.month)[1] - today.day
    due_this_month = sum(u["amount"] for u in facts.get("upcoming_30") or [] if u["due_date"][:7] == this and not u.get("to_own_account"))
    everyday = float(ml.get("typical_everyday_per_day") or 0) * days_left
    # Their own money: all accounts except pillar 3a and a child's account (live, Daniela's daughter's savings made a
    # squeeze look like "no problem")
    kids = [a for a in facts["accounts"] if a["type"] != "pillar3a" and _NOT_FOR_GOALS.search(a["name"])]
    start = float(facts["kpis"]["liquidity"]) - sum(a["balance"] for a in kids)
    balance = start - due_this_month - everyday  # the rest of this month: what is still due, and the usual everyday spending
    usual_other = max(avg_in - salary, 0.0)  # income besides the salary in a usual month (not a 13th salary or a bonus)
    rows = []
    for k in range(1, months + 1):
        ym = _add(this, k)
        last_year = by_ym.get(f"{int(ym[:4]) - 1}{ym[4:]}")
        # Cautious, as the question is "will it get tight?": the higher spending and the lower income of the same month
        # last year (its season: tax instalments, yearly premiums) and the last six months (today's level).
        income = min(last_year["income"], avg_in) if last_year else avg_in
        spending = max(last_year["spending"], avg_out) if last_year else avg_out
        basis = "last_year" if last_year else "average"
        if s["no_salary"]:
            income = max(income - salary, 0.0)
        spending += s["monthly"]
        if s["once"] and (s["once_month"] == int(ym[5:7]) or (s["once_month"] is None and k == 1)):
            spending += s["once"]
        other = 0.0 if s["no_salary"] and not usual_other else min(max(income - (0 if s["no_salary"] else salary), 0.0), usual_other)
        low = balance + other - spending  # cautious: everything spent before the salary comes, only the usual other income
        if k == 1 and ml.get("until", "")[:7] == ym and ml.get("bills_total") is not None and ml.get("expected_everyday") is not None:
            # until the next payday: the same sum as the room's "until payday" (the bills due, the usual everyday costs)
            low = start - ml["bills_total"] - ml["expected_everyday"] - s["monthly"] - (
                s["once"] if s["once"] and s["once_month"] in (None, int(ym[5:7])) else 0.0)
        balance = balance + income - spending
        rows.append({"month": ym, "income": round(income, 2), "spending": round(spending, 2), "end": round(balance, 2),
                     "low": round(low, 2), "basis": basis})
    return {"start": round(start, 2), "this_month_rest": round(due_this_month + everyday, 2), "rows": rows,
            "buffer": float(facts.get("fixed_monthly") or 0), "left_out": [a["name"] for a in kids]}


def answer(question: str, facts: dict, de: bool) -> dict:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    today = date.fromisoformat(facts["today"])
    n = _horizon(question, today) or 3
    s = scenario(question)
    p = project(facts, n, s)
    rows = p["rows"]
    names = DE_M if de else EN_M
    mn = lambda ym: f"{names[int(ym[5:7]) - 1]} {ym[:4]}"
    short = lambda ym: f"{names[int(ym[5:7]) - 1][:3]} {ym[2:4]}"
    lowest = min(rows, key=lambda r: r["low"])
    worst_end = min(rows, key=lambda r: r["end"])
    buffer = p["buffer"]
    first = next((r for r in rows if r["low"] < 0), None)  # the first month that gets tight is what they need to know
    if first:
        later = (T(f"; bis {mn(lowest['month'])} wächst die Lücke auf {_fmt_chf(-lowest['low'])}", f"; by {mn(lowest['month'])} the gap grows to {_fmt_chf(-lowest['low'])}")
                 if lowest is not first and lowest["low"] < first["low"] - 1 else "")
        key = T(f"Ja, schon im {mn(first['month'])} wird es eng: Vor dem Lohn könnten rund {_fmt_chf(-first['low'])} fehlen{later}.",
                f"Yes, already in {mn(first['month'])} it gets tight: before the salary about {_fmt_chf(-first['low'])} could be missing{later}.")
    elif worst_end["end"] < buffer:
        key = T(f"Knapp, aber es reicht: Ende {mn(worst_end['month'])} blieben etwa {_fmt_chf(worst_end['end'])}, weniger als ein Monat Fixkosten.",
                f"Tight, but it works: at the end of {mn(worst_end['month'])} about {_fmt_chf(worst_end['end'])} would be left, less than a month of fixed costs.")
    else:
        key = T(f"Nein, kein Engpass in Sicht: In den nächsten {n} Monaten bleiben immer mindestens {_fmt_chf(lowest['low'])}.",
                f"No, no squeeze in sight: over the next {n} months at least {_fmt_chf(lowest['low'])} always remain.")
    change = []
    if s["no_salary"]:
        change.append(T("ohne deinen Lohn", "without your salary"))
    if s["monthly"]:
        change.append(T(f"mit {_fmt_chf(abs(s['monthly']))} {'mehr' if s['monthly'] > 0 else 'weniger'} Ausgaben pro Monat",
                        f"with {_fmt_chf(abs(s['monthly']))} {'more' if s['monthly'] > 0 else 'less'} spending a month"))
    if s["once"]:
        when = mn(next(r["month"] for r in rows if s["once_month"] in (None, int(r["month"][5:7])))) if any(
            s["once_month"] in (None, int(r["month"][5:7])) for r in rows) else T("im ersten Monat", "in the first month")
        change.append(T(f"mit einer einmaligen Ausgabe von {_fmt_chf(s['once'])} im {when}", f"with a one-off {_fmt_chf(s['once'])} in {when}"))
    lines = "; ".join(T(f"Ende {short(r['month'])}: {_fmt_chf(r['end'])} (vor dem Lohn ~{_fmt_chf(r['low'])})",
                        f"end of {short(r['month'])}: {_fmt_chf(r['end'])} (before the salary ~{_fmt_chf(r['low'])})") for r in rows)
    basis = T("Gerechnet ist vorsichtig: pro Monat die höheren Ausgaben und die tieferen Einnahmen aus dem gleichen Monat letztes Jahr "
              "und dem Schnitt der letzten 6 Monate",
              "It is calculated cautiously: for each month the higher spending and the lower income of the same month last year "
              "and the average of the last 6 months")
    kept_out = (T(f" ({', '.join(p['left_out'])} zählt nicht mit, das ist das Geld deines Kindes)", f" ({', '.join(p['left_out'])} is not counted: it is your child's money)")
                if p["left_out"] else "")
    text = T(f"Prognose für deine Konten ohne Säule 3a{kept_out}" + (f", {' und '.join(change)}" if change else "") + f": {lines}. "
             f"Start heute {_fmt_chf(p['start'])}, davon gehen diesen Monat noch etwa {_fmt_chf(p['this_month_rest'])} weg. "
             f"{basis}. «Vor dem Lohn» heisst: alles ausgegeben, bevor der Lohn kommt.",
             f"Projection for your accounts without pillar 3a{kept_out}" + (f", {' and '.join(change)}" if change else "") + f": {lines}. "
             f"Starting today at {_fmt_chf(p['start'])}; about {_fmt_chf(p['this_month_rest'])} still goes out this month. "
             f"{basis}. “Before the salary” means everything spent before the salary arrives.")
    step = None
    if lowest["low"] < 0:
        step = T("Plane für diesen Monat eine Reserve ein oder verschiebe eine grössere Ausgabe; die Budgetberatung Schweiz hilft kostenlos.",
                 "Plan a reserve for that month or move a bigger expense; Budgetberatung Schweiz helps for free.")
    chart = {"title": T(f"Prognose: Stand Ende Monat, nächste {n} Monate", f"Projection: balance at month end, next {n} months"),
             "labels": [short(r["month"]) for r in rows],
             "series": [{"name": T("Ende Monat", "Month end"), "values": [r["end"] for r in rows], "color": "#1F5C55"},
                        {"name": T("Vor dem Lohn (vorsichtig)", "Before the salary (cautious)"), "values": [r["low"] for r in rows], "color": "#D9A85C"}],
             "unit": "CHF"}
    links = []  # the bookings the projection is built on: the same months last year
    for r in [r for r in rows if r["basis"] == "last_year"][:3]:
        y, mm = int(r["month"][:4]) - 1, int(r["month"][5:7])
        links.append({"label": T(f"Buchungen {mn(f'{y}-{mm:02d}')}", f"Bookings {mn(f'{y}-{mm:02d}')}"),
                      "path": f"/movements?from={y}-{mm:02d}-01&to={y}-{mm:02d}-{calendar.monthrange(y, mm)[1]:02d}"})
    figures = [{"value": _fmt_chf(p["start"]), "means": T("Heute auf deinen Konten ohne Säule 3a", "Today on your accounts without pillar 3a"), "path": "/accounts"}]
    for r in rows:
        if r["basis"] == "last_year":
            y, mm = int(r["month"][:4]) - 1, int(r["month"][5:7])
            path = f"/movements?from={y}-{mm:02d}-01&to={y}-{mm:02d}-{calendar.monthrange(y, mm)[1]:02d}"
            figures.append({"value": _fmt_chf(r["end"]), "means": T(f"Erwartet Ende {short(r['month'])}, gerechnet wie {mn(f'{y}-{mm:02d}')}",
                                                                    f"Expected at the end of {short(r['month'])}, like {mn(f'{y}-{mm:02d}')}"), "path": path})
    return {"key": key, "text": text, "step": step, "links": links, "source": "facts", "intent": "forecast", "checked": True, "figures": figures,
            "chart": chart, "suggestions": [T("Was wäre, wenn ich jeden Monat 300 weniger ausgebe?", "What if I spend 300 less a month?"),
                                            T("Und wenn mein Lohn wegfällt?", "And if my salary stops?")]}
