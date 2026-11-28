"""Widgets from the chat: "Erstelle mir ein Widget mit allen Zahlungen der nächsten 30 Tage".

The chat answers with which TrustRoom part the widget shows (and its options, e.g. the number of days); the browser
renders a preview with that part's own widget definition (web/js/modules.js) and pins it to the customer's e-banking
dashboard only when they click (POST /dashboards/{id}/widgets with their own token). Nothing is created without a click.
A follow-up like "nur die nächsten 14 Tage" refines the last widget.
"""
from __future__ import annotations

import re

WIDGET = re.compile(r"\b(widget\w*|kachel\w*|dashboard\w*|anpinn\w*|pinn\w*|pin it|startseite)\b", re.I)
_REFINE = re.compile(r"\b(nur|only|stattdessen|instead|lieber|rather|ändere|aendere|change|mach\w*|zeig\w*|show|statt|bloss|just)\b", re.I)
_DAYS = re.compile(r"\b(\d{1,3})\s*(?:tage?n?|days?)\b", re.I)
_WEEKS = re.compile(r"\b(\d{1,2})\s*(?:wochen?|weeks?)\b|\b(?:eine[rn]?|one|a|next|nächsten?|naechsten?|kommenden?)\s+(?:woche|week)\b", re.I)

# The TrustRoom part a widget shows, found from the words of the request (first match wins, the specific ones first).
TOPICS = [
    ("upcoming", r"zahlung|rechnung|fällig|faellig|anstehend|lastschrift|dauerauftr|bills?\b|payments?\b|\bdue\b|upcoming|standing order"),
    ("money_left", r"zahltag|payday|bis zum lohn|übrig|uebrig|left until|until payday"),
    ("cashflow", r"einnahm|einkommen|income|cash ?flow|money in|geldfluss|ein und aus|monatlich\w* ausgab|ausgaben pro monat|"
                 r"ausgaben (?:der|in den|über die) letzten|spending (?:over|per|by) month|monthly spending"),
    ("spending", r"ausgab|kategor|spending|spent|ausgegeben|wofür|where .*money goes"),
    ("goals", r"sparziel|\bziel|goal|sparen\b|savings goal"),
    ("mortgage", r"hypothek|mortgage|tranche"),
    ("performance", r"depot|portfolio|performance|wertschrift"),
    ("allocation", r"allokation|allocation|anlageklass|asset class"),
    ("yearly", r"jahr für jahr|year by year|jährlich|jaehrlich|yearly|vermögen|net ?worth|wealth|assets"),
]
NAMES = {
    "upcoming": ("Zahlungen der nächsten {days} Tage", "Payments in the next {days} days"),
    "money_left": ("Geld bis zum Zahltag", "Money until payday"),
    "cashflow": ("Geld rein und raus, 6 Monate", "Money in and out, 6 months"),
    "spending": ("Ausgaben nach Kategorie, letzter Monat", "Spending by category, last month"),
    "goals": ("Deine Sparziele", "Your savings goals"),
    "mortgage": ("Deine Hypothekar-Tranchen", "Your mortgage tranches"),
    "performance": ("Depotwert und Einzahlungen", "Portfolio value and money paid in"),
    "allocation": ("Depot nach Anlageklasse", "Portfolio by asset class"),
    "yearly": ("Vermögen Jahr für Jahr", "Assets year by year"),
}


def _available(module: str, facts: dict) -> bool:
    return {"mortgage": bool(facts.get("loans")), "performance": bool(facts.get("portfolio")), "allocation": bool(facts.get("portfolio")),
            "goals": bool(facts.get("goals")), "money_left": bool(facts.get("payday"))}.get(module, True)


def topic(text: str) -> str | None:
    for module, pattern in TOPICS:
        if re.search(pattern, text, re.I):
            return module
    return None


def days_in(text: str) -> int | None:
    m = _DAYS.search(text)
    if m:
        return int(m.group(1))
    w = _WEEKS.search(text)
    if w:
        return 7 * (int(w.group(1)) if w.group(1) else 1)  # "2 Wochen" -> 14, "next week" -> 7
    return None


_REFINE_START = re.compile(r"^\s*(?:und |and |aber |but |bitte |please )?(?:nur|only|just|bloss|stattdessen|instead|lieber|rather|"
                           r"ändere?|aendere?|change|mach\w*|make it|zeig\w* (?:nur|mir nur)|show (?:only|just)|die nächsten|the next|"
                           r"für die nächsten|for the next)\b", re.I)
_OTHER_ASK = re.compile(r"\b(chart|diagramm\w*|grafik\w*|graph|wie viel|how much|kann ich|can i|warum|why)\b", re.I)


def is_request(text: str, last: dict | None = None) -> bool:
    """A widget wish, or a short refinement of the widget just shown ("nur die nächsten 14 Tage"). A new question
    right after a widget ("Can you show me my spending as a chart?") is not a refinement."""
    if WIDGET.search(text):
        return True
    return bool(last and last.get("module") and len(text) <= 70 and _REFINE_START.search(text) and not _OTHER_ASK.search(text)
                and (days_in(text) or topic(text)))


def answer(text: str, facts: dict, de: bool, last: dict | None = None) -> dict:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    module = topic(text) or (last or {}).get("module")
    if not module:
        return {"key": T("Gern. Was soll das Widget zeigen?", "Sure. What should the widget show?"),
                "text": T("Zum Beispiel deine nächsten Zahlungen, deine Ausgaben nach Kategorie oder das Geld bis zum Zahltag.",
                          "For example your next payments, your spending by category or your money until payday."),
                "step": None, "links": [], "source": "widget", "intent": "widget", "checked": True,
                "suggestions": [T("Widget: Zahlungen der nächsten 30 Tage", "Widget: payments in the next 30 days"),
                                T("Widget: Ausgaben nach Kategorie", "Widget: spending by category"),
                                T("Widget: Geld bis zum Zahltag", "Widget: money until payday")]}
    if not _available(module, facts):
        what = {"mortgage": T("keine Hypothek", "a mortgage"), "performance": T("kein Depot", "a portfolio"),
                "allocation": T("kein Depot", "a portfolio"), "goals": T("keine Sparziele", "savings goals"),
                "money_left": T("keinen Lohneingang", "a salary payment")}[module]
        return {"key": T(f"Dafür finde ich nichts: Du hast bei uns {what}.", f"I can't find that in your accounts: you don't have {what} with us."),
                "text": T("Wähle etwas anderes, zum Beispiel deine nächsten Zahlungen.", "Pick something else, for example your next payments."),
                "step": None, "links": [], "source": "widget", "intent": "widget", "checked": True,
                "suggestions": [T("Widget: Zahlungen der nächsten 30 Tage", "Widget: payments in the next 30 days")]}
    spec: dict = {"module": module}
    note = ""
    if module == "upcoming":
        wanted = days_in(text) or (last or {}).get("days") or 30
        days = max(1, min(wanted, 30))
        spec["days"] = days
        if wanted > 30:
            note = T(" Die Bank kennt die Zahlungen der nächsten 30 Tage, darum zeige ich diese.", " The bank knows the payments of the next 30 days, so I show those.")
    name_de, name_en = NAMES[module]
    name = T(name_de, name_en).format(days=spec.get("days", 30))
    spec["title"] = name_en.format(days=spec.get("days", 30))
    refine = [T("Nur die nächsten 7 Tage", "Only the next 7 days"), T("Nur die nächsten 14 Tage", "Only the next 14 days")] if module == "upcoming" else []
    return {"key": T(f"Hier ist dein Widget: {name}.", f"Here is your widget: {name}."),
            "text": T("Schau es dir an. Mit einem Klick kommt es auf dein Dashboard im E-Banking und bleibt dort; du kannst es "
                      "auch zuerst anpassen." + note,
                      "Have a look. One click puts it on your e-banking dashboard, where it stays; you can also adjust it first." + note),
            "step": None, "links": [], "source": "widget", "intent": "widget", "checked": True, "widget": spec,
            "suggestions": refine + [T("Widget: Ausgaben nach Kategorie", "Widget: spending by category")] if module != "spending"
            else [T("Widget: Zahlungen der nächsten 30 Tage", "Widget: payments in the next 30 days")]}
