"""Questions about spending and income, answered exactly from the bookings, without Apertus.

"Wie viel habe ich diesen Monat ausgegeben?", "Was gebe ich im Schnitt für Restaurants aus?", "Wofür gebe ich am
meisten aus?", "Habe ich im Oktober mehr ausgegeben als sonst?", "Wo kann ich sparen?", "Wie hoch sind meine
Fixkosten?", "Was hat mich Shopping letztes Jahr gekostet?", "How much did I earn in September?"

Live, Apertus timed out on such questions ("Sorry, I couldn't reach Apertus just now") or answered for the wrong period.
The bank has every figure (facts["months"]: income, spending and spending by category per month, 36 months), so:

    period     this month (so far) · last month · a named month (± year) · last N months · this / last year · 12 months
    category   from the customer's words (Restaurant, Migros, Krankenkasse, Abo, Benzin, …)
    kind       total · biggest categories · compared with usual · where to save · fixed costs · income · average

Every answer links to the bookings behind it. Spending never includes transfers to the customer's own accounts.
"""

from __future__ import annotations

import re
from datetime import date

from .insights import GOAL_LEVERS, _fmt_chf

SPEND = re.compile(
    r"\b(ausgegeben|ausgeben|ausgabe\w*|gebe ich|gab ich|geb ich|kostet mich|kosteten mich|gekostet|kosten mich|bezahlt|"
    r"spend\w*|spent|expenses?|outgoings|wof[üu]r|wohin|money go|geld (?:hin|weg)|verbraucht|fixkosten|fixe kosten|"
    r"fixed costs?|wo kann ich sparen|where can i save|sparpotenzial|einsparen|budget|einnahmen|verdien\w*|eingenommen|"
    r"income|earn\w*|lohn eingang|money in|reingekommen|bekommen)\b", re.I)
_PERSONAL = re.compile(r"\b(ich|mich|mir|mein\w*|i|me|my)\b", re.I)

CATEGORIES = {
    "Eating out": ("restaurant", "auswärts", "auswaerts", "essen gehen", "eating out", "take ?away", "takeaway", "lieferdienst",
                   "dining", "café", "cafe", "bar", "mcdonald", "pizza", "uber eats", "just eat", "zmittag", "mittagessen"),
    "Groceries": ("lebensmittel", "einkauf", "einkäufe", "groceries", "grocery", "supermarkt", "migros", "coop", "aldi", "lidl",
                  "denner", "volg", "essen einkaufen"),
    "Shopping": ("shopping", "kleider", "kleidung", "clothes", "zalando", "online.?shop", "galaxus", "digitec", "h&m", "zara", "manor"),
    "Leisure & travel": ("freizeit", "ferien", "reise\\w*", "urlaub", "travel", "leisure", "holiday", "kino", "hobby", "sport",
                         "fitness", "konzert", "hotel", "flug\\w*", "flight"),
    "Transport & car": ("transport", "auto", "car", "benzin", "tanken", "fuel", "zug", "train", "sbb", "öv", "bus", "parking",
                        "parkieren", "velo", "uber"),
    "Health & insurance": ("gesundheit", "health", "krankenkasse", "versicherung\\w*", "insurance", "arzt", "doctor", "zahnarzt",
                           "apotheke", "medikament\\w*", "franchise"),
    "Phone, internet & subscriptions": ("handy", "phone", "internet", "abo\\w*", "subscription\\w*", "streaming", "netflix",
                                        "spotify", "swisscom", "sunrise", "salt", "telefon"),
    "Housing & energy": ("miete", "rent", "wohnen", "wohnung", "housing", "strom", "electricity", "energie", "energy", "heizung",
                         "nebenkosten"),
    "Kids & family": ("kinder", "kind", "kids", "kita", "familie", "family", "schule", "school", "hort", "betreuung"),
    "Taxes": ("steuer\\w*", "tax\\w*"),
    "Mortgage & loans": ("hypothek\\w*", "mortgage", "kredit", "darlehen", "loan"),
    "Payments to people": ("an personen", "twint", "privat überwiesen", "to people", "freunde", "friends"),
    "Cash withdrawals": ("bargeld", "cash", "bancomat", "atm", "abgehoben"),
    "Bank fees": ("bankgebühr\\w*", "gebühren", "bank fees", "fees"),
}
_CAT_RE = {c: re.compile(r"\b(?:" + "|".join(words) + r")(?:s|e|n|en|er|es)?\b", re.I) for c, words in CATEGORIES.items()}  # "Restaurants"
_HABIT = re.compile(r"\b(gebe ich|geb ich|kostet mich|kosten mich|zahle ich|do i spend|i spend|does .* cost me)\b", re.I)


def _baseline(sel: list[dict], full: list[dict]) -> tuple[list[dict], bool]:
    """What "usual" means: for one month, the other months of the last 12; for a longer period, the 12 before it."""
    if len(sel) == 1:
        return [m for m in full[-13:] if m["month"] != sel[0]["month"]][-12:], False
    return [m for m in full if m["month"] < sel[0]["month"]][-12:], True
DE_CAT = {"Eating out": "auswärts essen", "Groceries": "Lebensmittel", "Shopping": "Shopping", "Leisure & travel": "Freizeit & Reisen",
          "Transport & car": "Verkehr & Auto", "Health & insurance": "Gesundheit & Versicherungen",
          "Phone, internet & subscriptions": "Handy, Internet & Abos", "Housing & energy": "Wohnen & Energie",
          "Kids & family": "Kinder & Familie", "Taxes": "Steuern", "Mortgage & loans": "Hypothek & Kredite",
          "Payments to people": "Zahlungen an Personen", "Cash withdrawals": "Bargeld", "Bank fees": "Bankgebühren",
          "Instalments & credit": "Raten & Kredite", "Credit card bill": "Kreditkarte", "Other": "Übriges"}
MONTHS = {**{m: i for i, ms in enumerate([("januar", "january", "jan"), ("februar", "february", "feb"),
                                          ("märz", "maerz", "march", "mar", "mär"), ("april", "apr"), ("mai", "may"),
                                          ("juni", "june", "jun"), ("juli", "july", "jul"), ("august", "aug"),
                                          ("september", "sept", "sep"), ("oktober", "october", "okt", "oct"),
                                          ("november", "nov"), ("dezember", "december", "dez", "dec")], start=1) for m in ms}}
DE_MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
_NUM_WORDS = {"zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "zwölf": 12, "two": 2, "three": 3, "four": 4, "five": 5,
              "six": 6, "twelve": 12, "halbe": 6, "half": 6}


def wanted(question: str) -> bool:
    """A question about the customer's own spending or income."""
    q = question.lower()
    if not SPEND.search(q):
        return False
    if re.search(r"\b(was|wie viel|how much|what)\s+kostet\s+(?:ein|eine|einen|der|die|das|a|an|the)\b", q) and not _PERSONAL.search(q):
        return False  # "Was kostet ein Porsche?" is a price question
    return True


def _category(q: str) -> str | None:
    hits = [c for c, r in _CAT_RE.items() if r.search(q)]
    return hits[0] if hits else None


def _mname(ym: str, de: bool) -> str:
    return f"{(DE_MONTHS if de else EN_MONTHS)[int(ym[5:7]) - 1]} {ym[:4]}"


def period(q: str, months: list[dict], today: date) -> dict:
    """Which months the question is about: {"months": [...], "label": ..., "kind": "month"|"range"|"mtd", "explicit": bool}."""
    full = [m for m in months if not m["partial"]]
    current = months[-1] if months and months[-1]["partial"] else None
    by_ym = {m["month"]: m for m in months}
    ql = q.lower()

    if re.search(r"\b(diesen monat|dieser monat|im laufenden monat|bisher|bis jetzt|this month|so far|month to date|aktuell\w* monat)\b", ql) and current:
        return {"months": [current], "kind": "mtd", "explicit": True}
    if re.search(r"\b(letzten monat|letzter monat|im letzten monat|vormonat|last month|previous month)\b", ql) and full:
        return {"months": [full[-1]], "kind": "month", "explicit": True}
    # a named month, with or without a year ("im Oktober", "September 2025")
    m = re.search(r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b\.?\s*(20\d\d)?", ql)
    if m and m.group(1) in ("may", "mar") and not re.search(r"\b(?:im|in|seit|during|for|für|of)\s+" + m.group(1) + r"\b", ql):
        m = None  # "May I …" is not the month of May
    if m:
        num, year = MONTHS[m.group(1)], m.group(2)
        cands = [x for x in months if int(x["month"][5:7]) == num and (not year or x["month"][:4] == year)]
        if cands:
            pick = cands[-1]
            return {"months": [pick], "kind": "mtd" if pick["partial"] else "month", "explicit": True}
    # last N months
    m = re.search(r"\b(?:letzten|vergangenen|last|past)\s+(\d{1,2}|" + "|".join(_NUM_WORDS) + r")\s+(?:monat\w*|months?)\b", ql)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _NUM_WORDS[m.group(1)]
        sel = full[-max(1, min(n, len(full))):]
        return {"months": sel, "kind": "range", "explicit": True}
    if re.search(r"\b(halbes jahr|half a year|six months)\b", ql):
        return {"months": full[-6:], "kind": "range", "explicit": True}
    if re.search(r"\b(dieses jahr|this year|seit januar|since january|year to date)\b", ql) or re.search(rf"\b(im jahr |in )?{today.year}\b", ql):
        sel = [x for x in months if x["month"].startswith(str(today.year))]
        return {"months": sel, "kind": "range", "explicit": True, "year": today.year}
    if re.search(r"\b(letztes jahr|letzten jahr|vorjahr|last year|previous year)\b", ql) or re.search(rf"\b{today.year - 1}\b", ql):
        sel = [x for x in months if x["month"].startswith(str(today.year - 1))]
        return {"months": sel, "kind": "range", "explicit": True, "year": today.year - 1}
    if re.search(r"\b(12 monat\w*|12 months|zwölf monat\w*|twelve months|jahr|year|jährlich|yearly|per year|pro jahr)\b", ql):
        return {"months": full[-12:], "kind": "range", "explicit": True}
    return {"months": [full[-1]] if full else [], "kind": "month", "explicit": False}


def _label(p: dict, de: bool) -> str:
    ms = p["months"]
    if not ms:
        return ""
    if p["kind"] == "mtd":
        return f"im {_mname(ms[0]['month'], True)} bis heute" if de else f"in {_mname(ms[0]['month'], False)} so far"
    if p["kind"] == "month":
        return f"im {_mname(ms[0]['month'], True)}" if de else f"in {_mname(ms[0]['month'], False)}"
    if p.get("year"):
        return (f"im Jahr {p['year']}" if de else f"in {p['year']}") + (
            (" (bis heute)" if de else " (so far)") if any(m["partial"] for m in ms) else "")
    first, last = ms[0]["month"], ms[-1]["month"]
    return (f"in den letzten {len(ms)} Monaten ({_mname(first, True)} bis {_mname(last, True)})" if de
            else f"in the last {len(ms)} months ({_mname(first, False)} to {_mname(last, False)})")


def _avg(months: list[dict], key: str, cat: str | None = None) -> float:
    vals = [(m["by_cat"].get(cat, 0.0) if cat else m[key]) for m in months]
    return sum(vals) / len(vals) if vals else 0.0


def _path(p: dict, f: dict) -> str | None:
    ms = p["months"]
    if not ms:
        return None
    if len(ms) == 1:
        return ms[0]["movements_path"]
    first, last = ms[0]["month"], ms[-1]["month"]
    end = last + "-31" if last != f["today"][:7] else f["today"]
    return f"/movements?from={first}-01&to={end}&direction=debit"


def answer(question: str, f: dict) -> dict | None:
    """The exact answer, or None if the question is not one this module knows how to answer."""
    q = question.strip()
    ql = q.lower()
    de = bool(re.search(r"[äöü]|\b(ich|mich|mir|wie|was|viel|habe|gebe|im|für|wofür|wohin|monat|ausgaben|letzten|diesen)\b", ql))
    T = (lambda d, e: d) if de else (lambda d, e: e)
    months = f.get("months") or []
    if not months:
        return None
    today = date.fromisoformat(f["today"])
    full = [m for m in months if not m["partial"]]
    p = period(q, months, today)
    if not p["explicit"] and _HABIT.search(ql) and len(full) >= 2:  # "Wofür gebe ich am meisten aus?": what is usual
        p = {"months": full[-12:], "kind": "range", "explicit": False}
    if not p["months"]:
        return None
    sel = p["months"]
    label = _label(p, de)
    cat = _category(ql)
    C = (lambda c: DE_CAT.get(c, c)) if de else (lambda c: c)
    year12 = full[-12:]
    links: list[dict] = []

    def msg(key: str, lines: list[str], step: str | None = None) -> dict:
        return {"key": key, "text": "\n".join(x for x in lines if x), "step": step, "links": links[:3], "source": "facts",
                "intent": "spending"}

    def month_link(ms: list[dict] = sel) -> None:
        path = _path({"months": ms}, f)
        if path:
            links.append({"label": T("Die Buchungen dazu", "The bookings"), "path": path})

    def cat_link(c: str) -> None:
        for key in ("last_month", "last_3_months", "last_12_months"):
            row = next((r for r in f["categories"][key]["rows"] if r["category"] == c), None)
            if row and row.get("path"):
                links.append({"label": T(f"Buchungen {C(c)}", f"{c} bookings"), "path": row["path"]})
                return

    # --- fixed costs ------------------------------------------------------------------------------------
    if re.search(r"\b(fixkosten|fixe kosten|fixed costs?|feste kosten|laufende kosten)\b", ql):
        fixed = f.get("fixed_monthly") or 0
        avg = _avg(year12, "spending")
        share = fixed / avg if avg else 0
        links.append({"label": T("Daueraufträge und Rechnungen", "Standing orders and bills"), "path": "/payments?tab=pending"})
        return msg(T(f"Deine Fixkosten: rund {_fmt_chf(fixed)} im Monat.", f"Your fixed costs: about {_fmt_chf(fixed)} a month."),
                   [T(f"Das sind {round(share * 100)}% deiner durchschnittlichen Ausgaben ({_fmt_chf(avg)} im Monat, letzte 12 Monate).",
                      f"That's {round(share * 100)}% of your average spending ({_fmt_chf(avg)} a month, last 12 months).")])

    # --- where to save -------------------------------------------------------------------------------------
    if re.search(r"\b(wo kann ich sparen|wo könnte ich sparen|sparpotenzial|einsparen|kürzen|weniger ausgeben|where can i save|"
                 r"save money|cut back|spend less|sparen kann|reduzieren)\b", ql):
        rows = {r["category"]: r for r in f["categories"]["last_3_months"]["rows"]}
        levers = []
        for c, share in GOAL_LEVERS:
            r = rows.get(c)
            if r and round(r["monthly_avg"] * share) >= 20:
                levers.append((c, share, r["monthly_avg"], round(r["monthly_avg"] * share), r.get("path")))
        if not levers:
            return msg(T("Bei den Alltagsausgaben sehe ich kaum Spielraum.", "I see little room in your everyday spending."),
                       [T("Restaurants, Shopping, Freizeit und Abos sind schon tief.", "Eating out, shopping, leisure and subscriptions are already low.")])
        total = sum(x[3] for x in levers)
        for c, *_rest, path in levers[:3]:
            if path:
                links.append({"label": T(f"Buchungen {C(c)}", f"{c} bookings"), "path": path})
        return msg(T(f"Am meisten Spielraum: {_fmt_chf(total)} im Monat, ohne Fixkosten anzutasten.",
                     f"The most room: {_fmt_chf(total)} a month, without touching fixed costs."),
                   [T(f"• {C(c)}: {round(s * 100)}% weniger von {_fmt_chf(a)} im Monat = +{_fmt_chf(v)}",
                      f"• {c}: {round(s * 100)}% less of {_fmt_chf(a)} a month = +{_fmt_chf(v)}") for c, s, a, v, _ in levers]
                   + [T("Grundlage: deine Buchungen der letzten drei Monate.", "Based on your bookings of the last three months.")])

    # --- income --------------------------------------------------------------------------------------------
    if re.search(r"\b(einnahmen|verdien\w*|eingenommen|income|earn\w*|money in|reingekommen|lohn eingang)\b", ql) and not re.search(r"ausgeg|ausgab|spend|spent", ql):
        total = sum(m["income"] for m in sel)
        lines = []
        if len(sel) > 1:
            lines.append(T(f"Im Schnitt {_fmt_chf(total / len(sel))} im Monat.", f"On average {_fmt_chf(total / len(sel))} a month."))
        else:
            lines.append(T(f"Im Schnitt der letzten 12 Monate: {_fmt_chf(_avg(year12, 'income'))} im Monat.",
                           f"Average of the last 12 months: {_fmt_chf(_avg(year12, 'income'))} a month."))
        month_link()
        return msg(T(f"Eingenommen {label}: {_fmt_chf(total)}.", f"Money in {label}: {_fmt_chf(total)}."), lines)

    # --- compared with usual --------------------------------------------------------------------------------
    if re.search(r"\b(mehr als|weniger als|als sonst|als üblich|als normal|vergleich\w*|compared|than usual|than normal|more than|less than|zu viel|too much)\b", ql):
        if p["kind"] == "mtd" or (not p["explicit"] and months[-1]["partial"]):
            k = f["kpis"]
            diff = k["spending_mtd"] - k["spending_mtd_baseline"]
            cur = months[-1]
            links.append({"label": T("Diesen Monat", "This month"), "path": k["spending_mtd_path"]})
            top = sorted(cur["by_cat"].items(), key=lambda kv: -kv[1])[:3]
            return msg(T(f"Diesen Monat bisher {_fmt_chf(k['spending_mtd'])}: {_fmt_chf(abs(diff))} {'mehr' if diff > 0 else 'weniger'} als sonst bis zu diesem Tag.",
                         f"This month so far {_fmt_chf(k['spending_mtd'])}: {_fmt_chf(abs(diff))} {'more' if diff > 0 else 'less'} than usual by this day."),
                       [T(f"Sonst bis heute: {_fmt_chf(k['spending_mtd_baseline'])}.", f"Usually by today: {_fmt_chf(k['spending_mtd_baseline'])}."),
                        T("Am meisten bisher: ", "Biggest so far: ") + ", ".join(f"{C(c)} {_fmt_chf(v)}" for c, v in top) + "."])
        base, before = _baseline(sel, full)
        base = base or year12
        if cat:
            now, usual = sum(m["by_cat"].get(cat, 0) for m in sel) / len(sel), _avg(base, "", cat)
            subject = C(cat)
        else:
            now, usual = sum(m["spending"] for m in sel) / len(sel), _avg(base, "spending")
            subject = T("Ausgaben", "spending")
        diff = now - usual
        word = T("mehr" if diff > 0 else "weniger", "more" if diff > 0 else "less")
        month_link()
        if cat:
            cat_link(cat)
        per = "" if len(sel) == 1 else T(" im Monat", " a month")
        return msg(T(f"{subject.capitalize() if not cat else subject} {label}: {_fmt_chf(now)}{per}, {_fmt_chf(abs(diff))} {word} als üblich.",
                     f"{subject.capitalize()} {label}: {_fmt_chf(now)}{per}, {_fmt_chf(abs(diff))} {word} than usual."),
                   [T(f"Üblich ({'die 12 Monate davor' if before else 'Schnitt der übrigen letzten 12 Monate'}): {_fmt_chf(usual)} im Monat.",
                      f"Usual ({'the 12 months before' if before else 'average of the other recent 12 months'}): {_fmt_chf(usual)} a month.")])

    # --- biggest categories ---------------------------------------------------------------------------------
    if not cat and re.search(r"\b(wof[üu]r|wohin|am meisten|größt\w*|grösst\w*|hauptsächlich|kategorien|where did|what do i spend|"
                             r"what did i spend|biggest|most|money go|geld (?:hin|weg)|aufteilung|breakdown)\b", ql):
        totals: dict[str, float] = {}
        for m in sel:
            for c, v in m["by_cat"].items():
                totals[c] = totals.get(c, 0) + v
        total = sum(m["spending"] for m in sel)
        top = sorted(totals.items(), key=lambda kv: -kv[1])[:5]
        per = len(sel) if len(sel) > 1 else 1
        month_link()
        if top:
            cat_link(top[0][0])
        return msg(T(f"Am meisten {label}: {C(top[0][0])} mit {_fmt_chf(top[0][1] / per)}{' im Monat' if per > 1 else ''}.",
                     f"Most {label}: {top[0][0].lower()}, {_fmt_chf(top[0][1] / per)}{' a month' if per > 1 else ''}."),
                   [T(f"Insgesamt {_fmt_chf(total)}{f' ({_fmt_chf(total / per)} im Monat)' if per > 1 else ''}. Die grössten Posten:",
                      f"In total {_fmt_chf(total)}{f' ({_fmt_chf(total / per)} a month)' if per > 1 else ''}. The biggest:")]
                   + [f"• {C(c)}: {_fmt_chf(v / per)}{T(' im Monat', ' a month') if per > 1 else ''} ({round(v / total * 100) if total else 0}%)" for c, v in top])

    # --- average --------------------------------------------------------------------------------------------
    avg_q = re.search(r"\b(im schnitt|durchschnitt\w*|average|on average|pro monat|per month|monatlich|a month|im monat)\b", ql)
    if avg_q and not p["explicit"]:
        sel, label = year12, T("in den letzten 12 Monaten", "in the last 12 months")
        p = {"months": sel, "kind": "range"}

    # --- total (for a category or everything) ----------------------------------------------------------------
    if cat:
        total = sum(m["by_cat"].get(cat, 0) for m in sel)
        lines = []
        if len(sel) > 1:
            lines.append(T(f"Das sind {_fmt_chf(total / len(sel))} im Monat.", f"That's {_fmt_chf(total / len(sel))} a month."))
        base, before = _baseline(sel, full)
        if base:
            usual = _avg(base, "", cat)
            lines.append(T(f"Üblich: {_fmt_chf(usual)} im Monat ({'die 12 Monate davor' if before else 'Schnitt der übrigen letzten 12 Monate'}).",
                           f"Usual: {_fmt_chf(usual)} a month ({'the 12 months before' if before else 'average of the other recent 12 months'})."))
        if p["kind"] == "mtd":
            lines.append(T("Der Monat läuft noch.", "The month isn't over yet."))
        cat_link(cat)
        month_link()
        name = C(cat)
        return msg(T(f"{name[0].upper() + name[1:]} {label}: {_fmt_chf(total)}.", f"{cat} {label}: {_fmt_chf(total)}."), lines)

    total = sum(m["spending"] for m in sel)
    income = sum(m["income"] for m in sel)
    top = sorted({c: sum(m["by_cat"].get(c, 0) for m in sel) for m in sel for c in m["by_cat"]}.items(), key=lambda kv: -kv[1])[:3]
    lines = []
    if len(sel) > 1:
        lines.append(T(f"Das sind {_fmt_chf(total / len(sel))} im Monat.", f"That's {_fmt_chf(total / len(sel))} a month."))
    kept = income - total
    lines.append(T(f"Eingenommen: {_fmt_chf(income)}, " + (f"übrig: {_fmt_chf(kept)}." if kept >= 0 else f"also {_fmt_chf(-kept)} mehr ausgegeben als eingenommen."),
                   f"Money in: {_fmt_chf(income)}, " + (f"left over: {_fmt_chf(kept)}." if kept >= 0 else f"so {_fmt_chf(-kept)} more out than in.")))
    if p["kind"] == "mtd":
        k = f["kpis"]
        lines.append(T(f"Sonst bis zu diesem Tag: {_fmt_chf(k['spending_mtd_baseline'])}.", f"Usually by this day: {_fmt_chf(k['spending_mtd_baseline'])}."))
    if top:
        lines.append(T("Am meisten: ", "Biggest: ") + ", ".join(f"{C(c)} {_fmt_chf(v)}" for c, v in top) + ".")
    lines.append(T("Überträge auf deine eigenen Konten zählen nicht als Ausgaben.", "Transfers to your own accounts don't count as spending."))
    month_link()
    return msg(T(f"Ausgegeben {label}: {_fmt_chf(total)}.", f"Spent {label}: {_fmt_chf(total)}."), lines)
