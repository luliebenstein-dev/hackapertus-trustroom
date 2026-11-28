"""Can I afford <something I am already saving for>? Answered from the customer's own goals and accounts, exactly.

"Kann ich mir die Japan-Reise mit meinen aktuellen Ersparnissen leisten?" is about Lukas' savings goal "Japanreise 2027:
CHF 12'000", not about a product to look up: the answer is in his accounts (and, if he uploaded it, in the travel
offer). So before anything else, an affordability question is matched against the goals the bank knows (savings goals
on accounts, the TrustRoom goal); a match is answered here, with nothing leaving the bank. Every figure is the bank's
(or the document's, checked against its text), and the code does the sums.
"""
from __future__ import annotations

import re

from .insights import _fmt_chf

AFFORD = re.compile(r"\b(leisten|afford\w*|reicht|reichen|genug|enough|finanzier\w*|bezahlen|pay for|liegt\b.*\bdrin|drinliegen)\b", re.I)
# Words that name no goal of their own ("Sparziel", "Reise" alone would match too much).
_GENERIC = {"ziel", "ziele", "goal", "goals", "sparziel", "sparen", "saving", "savings", "konto", "account", "model",
            "mind", "ca", "chf", "des", "der", "die", "das", "und", "für", "fuer", "for", "the", "and", "neue", "neuer",
            "neues", "mein", "meine", "meinen", "unser", "unsere", "reise", "trip", "auto", "car", "haus", "house",
            "nach", "with", "mit", "from", "von", "eine", "einen", "einer", "into", "über", "ueber", "this", "that"}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zäöüéèàç]+", text.lower())


def _name(label: str) -> str:
    """ "Japanreise 2027: CHF 12'000" -> "Japanreise 2027" """
    return label.split(":")[0].strip()


def _matches(goal_name: str, question: str) -> bool:
    q = _words(question)
    joined = "".join(q)  # "Japan-Reise" -> "japanreise"
    for w in _words(goal_name):
        if len(w) < 4 or w in _GENERIC:
            continue
        if w in joined:
            return True
        # "Japan trip" for "Japanreise", "Teslas" for "Tesla": the first five letters start one of their words
        if len(w) >= 6 and any(x.startswith(w[:5]) for x in q if len(x) >= 5):
            return True
    return False


def find_goal(question: str, facts: dict) -> dict | None:
    """The goal the question is about: {name, target, saved, account_name, account_path, eta, monthly, kind}."""
    for g in facts.get("goals") or []:
        if g.get("target") and _matches(_name(g["label"]), question):
            return {"name": _name(g["label"]), "target": g["target"], "saved": g["current"], "account_name": g.get("account_name"),
                    "account_path": g.get("path"), "eta": g.get("eta_month"), "monthly": g.get("monthly_change_6m"), "kind": "goal"}
    d = facts.get("dream")
    if d and d.get("target") and _matches(d["name"], question):
        return {"name": d["name"], "target": d["target"], "saved": d["saved"], "account_name": d.get("account_name"),
                "account_path": d.get("account_path"), "eta": d.get("eta_current"), "eta_plan": d.get("eta_plan"),
                "monthly": d.get("capacity"), "kind": "dream"}
    return None


def wanted(question: str, facts: dict) -> bool:
    return bool(AFFORD.search(question)) and find_goal(question, facts) is not None


def _made_of(doc: dict, goal: dict, T) -> str:
    """ "Arrangement CHF 9'055 + nicht inbegriffen (Richtwert) CHF 2'800 = CHF 11'855; dein Sparziel: CHF 12'000. " """
    parts = [_fmt_chf(doc["total"]["value"])] + [_fmt_chf(x["value"]) for x in doc.get("extra") or []]
    sum_txt = " + ".join(parts) + (f" = {_fmt_chf(doc['price'])}" if len(parts) > 1 else "")
    extra = T(" (Arrangement plus was die Offerte als nicht inbegriffen schätzt)", " (the package plus what the offer estimates as not included)") if len(parts) > 1 else ""
    vs = T(f"; geplant hattest du {_fmt_chf(goal['target'])}", f"; you had planned {_fmt_chf(goal['target'])}") if goal.get("target") else ""
    return T(f"Laut Offerte: {sum_txt}{extra}{vs}. ", f"According to the offer: {sum_txt}{extra}{vs}. ")


def _month(ym: str | None, de: bool) -> str | None:
    if not ym:
        return None
    de_m = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
    en_m = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    return f"{(de_m if de else en_m)[int(ym[5:7]) - 1]} {ym[:4]}"


def answer(question: str, facts: dict, de: bool, document: dict | None = None) -> dict | None:
    """The whole answer, or None if the question is not about a known goal. `document`: an uploaded offer for this goal
    ({"name", "price", "quote"}); its price, checked against its text, replaces the goal's planned amount."""
    goal = find_goal(question, facts)
    return answer_for(goal, facts, de, document) if goal else None


def answer_plain(offer: dict, facts: dict, de: bool) -> dict:
    """An offer with no savings goal of its own: its price against all their accounts, keeping a reserve of three
    months of spending (the same rule as for any purchase, purchase.afford)."""
    from .purchase import afford as afford_price
    T = (lambda d, e: d) if de else (lambda d, e: e)
    a = afford_price(offer["price"], {**facts, "money_left": {}, "payday": None})  # a trip or a big purchase: against the assets
    head = T(f"«{offer['name']}» kostet {_fmt_chf(offer['price'])}", f"“{offer['name']}” costs {_fmt_chf(offer['price'])}")
    key = {"yes": T(f"Ja, das kannst du dir leisten. {head}.", f"Yes, you can afford it. {head}."),
           "tight": T(f"Bezahlen könntest du es, aber knapp. {head}.", f"You could pay for it, but it's tight. {head}."),
           "no": T(f"Heute reicht es noch nicht. {head}.", f"Not yet today. {head}.")}[a["verdict"]]
    body = T(f"Auf deinen Konten liegen {_fmt_chf(a['liquid'])} (ohne Säule 3a). Nach dem Bezahlen blieben {_fmt_chf(a['after'])}; "
             f"als Reserve empfehlen wir drei Monatsausgaben, also {_fmt_chf(a['reserve'])}.",
             f"Your accounts hold {_fmt_chf(a['liquid'])} (without pillar 3a). After paying, {_fmt_chf(a['after'])} would remain; "
             f"we recommend a reserve of three months of spending, {_fmt_chf(a['reserve'])}.")
    return {"key": key, "text": body, "step": None, "links": [], "source": "facts", "intent": "afford_offer", "checked": True,
            "quotes": [{"id": f"doc{i}", "n": i + 1, "text": q, "domain": offer.get("file") or T("deine Offerte", "your offer"),
                        "title": offer["name"], "url": ""} for i, q in enumerate(offer["quotes"])]}


def answer_for(goal: dict, facts: dict, de: bool, document: dict | None = None) -> dict:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    saved, liquid = goal["saved"], facts["kpis"]["liquidity"]
    cost = document["price"] if document else goal["target"]
    what = (T(f"die Offerte «{document['name']}»", f"the offer “{document['name']}”") if document
            else T(f"dein Sparziel «{goal['name']}»", f"your savings goal “{goal['name']}”"))
    on = goal["account_name"]
    where = T(f"Auf dem {on} liegen {_fmt_chf(saved)}", f"Your {on} holds {_fmt_chf(saved)}") if on else \
        T(f"Gespart hast du {_fmt_chf(saved)}", f"You have saved {_fmt_chf(saved)}")
    links = [{"label": on, "path": goal["account_path"]}] if on and goal.get("account_path") else []
    step = None if document else T(
        "Hast du die Offerte schon? Lade sie hier im Chat hoch (Büroklammer), dann vergleiche ich den genauen Preis.",
        "Do you have the offer yet? Upload it here in the chat (paper clip) and I'll compare the exact price.")
    if saved >= cost:
        rest = saved - cost
        key = T(f"Ja, das ist gedeckt: {what} kostet {_fmt_chf(cost)}.", f"Yes, that's covered: {what} costs {_fmt_chf(cost)}.") if document \
            else T(f"Ja, dafür hast du genug gespart: {_fmt_chf(saved)} für {_fmt_chf(cost)}.",
                   f"Yes, you have saved enough for it: {_fmt_chf(saved)} for {_fmt_chf(cost)}.")
        body = T(f"{where}, nach dem Bezahlen blieben dort {_fmt_chf(rest)}. Insgesamt hast du {_fmt_chf(liquid)} auf deinen Konten (ohne Säule 3a).",
                 f"{where}; after paying, {_fmt_chf(rest)} would remain there. Altogether you have {_fmt_chf(liquid)} in your accounts (without pillar 3a).")
        if not document:
            body = T(f"Für {what} hast du {_fmt_chf(cost)} vorgesehen. ", f"You planned {_fmt_chf(cost)} for {what}. ") + body
        else:
            body = _made_of(document, goal, T) + body
    else:
        missing = cost - saved
        key = T(f"Noch nicht ganz: Es fehlen {_fmt_chf(missing)}.", f"Not quite yet: {_fmt_chf(missing)} are missing.")
        body = (_made_of(document, goal, T) if document else "") + T(f"{what[0].upper() + what[1:]} kostet {_fmt_chf(cost)}. {where}.",
                                                                      f"{what[0].upper() + what[1:]} costs {_fmt_chf(cost)}. {where}.")
        eta = _month(goal.get("eta"), de) if not document else None
        if eta:
            body += T(f" Wenn du so weiter sparst, reicht es etwa im {eta}.", f" If you keep saving like this, it will be enough around {eta}.")
        plan = _month(goal.get("eta_plan"), de) if not document else None
        if plan and plan != eta:  # the same months as the goal card: today's pace and the plan, never mixed up
            body += T(f" Mit deinem Sparplan schon im {plan}.", f" With your savings plan already in {plan}.")
        if liquid >= cost:
            body += T(f" Mit allen Konten zusammen ({_fmt_chf(liquid)}, ohne Säule 3a) ginge es heute schon, dann bliebe aber weniger Reserve.",
                      f" With all your accounts together ({_fmt_chf(liquid)}, without pillar 3a) it would work today, but with less of a reserve.")
    out = {"key": key, "text": body, "step": step, "links": links, "source": "facts", "intent": "afford_goal", "checked": True,
           "figures": [{"value": _fmt_chf(saved), "means": T(f"Heute auf dem {on}", f"Today on your {on}"), "path": goal["account_path"]}]
           if on and goal.get("account_path") else []}
    if document and document.get("quotes"):  # the offer's own lines, word for word, each on its own
        out["quotes"] = [{"id": f"doc{i}", "n": i + 1, "text": q, "domain": document.get("file") or T("deine Offerte", "your offer"),
                          "title": document["name"], "url": ""} for i, q in enumerate(document["quotes"])]
    return out


SAVE_FASTER = re.compile(r"\b(?:schneller|rascher|früher|frueher|mehr)\b.{0,40}\bspar\w*|\bspar\w*\b.{0,40}\b(?:schneller|rascher|früher)\b|"
                         r"\bwie (?:kann|könnte|koennte) ich\b.{0,40}\bspar\w*|\bsave (?:up )?(?:faster|quicker|more)\b|"
                         r"\bhow (?:can|could) i save\b|\breach (?:it|my goal) (?:faster|sooner)\b", re.I)
_DE_CAT = {"Eating out": "auswärts essen", "Shopping": "Shopping", "Leisure & travel": "Freizeit & Reisen", "Groceries": "Lebensmittel",
           "Phone, internet & subscriptions": "Telefon, Internet & Abos", "Transport & car": "Verkehr & Auto", "Health & insurance": "Gesundheit & Versicherung"}


def wants_plan(question: str, facts: dict) -> bool:
    """ "Wie kann ich schneller für den Tesla sparen?": their own goal, not a product to look up."""
    goal = find_goal(question, facts)
    if goal and goal["kind"] != "dream":
        return False
    # "Wie kann ich schneller sparen?" names no goal: it means the one they save for
    return bool(SAVE_FASTER.search(question) and (facts.get("dream") or {}).get("levers"))


def plan_answer(question: str, facts: dict, de: bool) -> dict:
    """The goal's own savings plan: today's pace, with the plan, and the levers from their own spending."""
    T = (lambda d, e: d) if de else (lambda d, e: e)
    d = facts["dream"]
    levers = sorted(d["levers"], key=lambda l: -l["saving"])
    month = lambda ym: _month(ym, de) or T("–", "–")
    key = T(f"Mit deinem Sparplan erreichst du «{d['name']}» im {month(d['eta_plan'])} statt im {month(d['eta_current'])}.",
            f"With your savings plan you reach “{d['name']}” in {month(d['eta_plan'])} instead of {month(d['eta_current'])}.")
    lines = ", ".join(T(f"{round(l['share'] * 100)}% weniger {_DE_CAT.get(l['category'], l['category'])} (+{_fmt_chf(l['saving'])})",
                        f"{round(l['share'] * 100)}% less {l['category'].lower()} (+{_fmt_chf(l['saving'])})") for l in levers)
    text = T(f"Heute bleiben dir im Schnitt {_fmt_chf(max(d['capacity'], 0))} im Monat dafür übrig; mit dem Plan sind es {_fmt_chf(d['plan_capacity'])}. "
             f"Die Hebel aus deinen eigenen Ausgaben der letzten 3 Monate: {lines}. Noch fehlen {_fmt_chf(d['remaining'])}.",
             f"Today about {_fmt_chf(max(d['capacity'], 0))} a month is left over for it; with the plan {_fmt_chf(d['plan_capacity'])}. "
             f"The levers from your own spending of the last 3 months: {lines}. Still missing: {_fmt_chf(d['remaining'])}.")
    figures = [{"value": f"+{_fmt_chf(l['saving'])}", "means": T(f"Was {round(l['share'] * 100)}% weniger {_DE_CAT.get(l['category'], l['category'])} im Monat bringt",
                                                               f"What {round(l['share'] * 100)}% less {l['category'].lower()} saves a month"), "path": l["path"]}
               for l in levers if l.get("path")]
    if d.get("account_path"):
        figures.append({"value": _fmt_chf(d["remaining"]), "means": T(f"Fehlt noch, gespart auf dem {d['account_name']}", f"Still missing, saved on {d['account_name']}"),
                        "path": d["account_path"]})
    return {"key": key, "text": text, "step": T("Im Tab deines Ziels kannst du die Hebel an- und abwählen und siehst das Datum live.",
                                                "On your goal's tab you can switch the levers on and off and see the date move."),
            "links": [], "source": "facts", "intent": "goal_plan", "checked": True, "figures": figures}
