"""General Swiss banking terms, explained from fixed texts the bank stands behind, not by the model.

Live, Apertus explained SARON vs. fixed-rate mortgages fluently and got the key point backwards ("with rising rates
SARON is cheaper"). For a bank that is not acceptable: these explanations are written once, checked, and given word
for word, in German or English. They are general explanations, not advice, and they contain no customer data; the
customer's own figures (their tranches, their 3a account) are answered elsewhere. Only questions that ask what a term
means or how two compare land here ("Was ist …", "Unterschied …", "Erkläre …", "What is …").
"""
from __future__ import annotations

import re

EXPLAIN = re.compile(r"\b(was ist|was sind|was bedeutet|was heisst|was heißt|was versteht man|erklär\w*|unterschied\w*|wie funktionier\w*|"
                     r"what is|what's|what are|what does .{1,30} mean|explain|difference|how does .{1,30} work|meaning of)\b", re.I)

TERMS: dict[str, dict] = {
    "saron": {
        "match": r"\bsaron\w*",
        "de": ("Eine SARON-Hypothek hat einen variablen Zins: den SARON plus eine feste Marge der Bank.",
               "Der SARON (Swiss Average Rate Overnight) ist der Referenzzins für den Schweizer Franken, berechnet von der SIX. "
               "Der Zins wird regelmässig angepasst, meist alle drei Monate. Steigt der SARON, wird die Hypothek teurer; "
               "sinkt er, wird sie günstiger. Du profitierst also von tiefen Zinsen, trägst aber das Risiko steigender Zinsen."),
        "en": ("A SARON mortgage has a variable rate: SARON plus a fixed margin of the bank.",
               "SARON (Swiss Average Rate Overnight) is the reference rate for the Swiss franc, calculated by SIX. The rate is "
               "adjusted regularly, usually every three months. If SARON rises, the mortgage gets more expensive; if it falls, "
               "cheaper. You benefit from low rates but carry the risk of rising ones."),
    },
    "fixed": {
        "match": r"\bfesthypothek\w*|\bfixed[- ]rate mortgage\w*|\bfixed mortgage\w*",
        "de": ("Bei einer Festhypothek bleibt der Zins während der ganzen Laufzeit gleich, typischerweise 2 bis 15 Jahre.",
               "Das gibt Planungssicherheit: Steigen die Zinsen, zahlst du weiter den vereinbarten Satz. Sinken sie, profitierst "
               "du nicht davon. Wer vor dem Ende aussteigt, zahlt meist eine Vorfälligkeitsentschädigung."),
        "en": ("With a fixed-rate mortgage the rate stays the same for the whole term, typically 2 to 15 years.",
               "That makes costs plannable: if rates rise, you keep paying the agreed rate; if they fall, you don't benefit. "
               "Leaving before the end usually costs an early repayment fee."),
    },
    "amortisation": {
        "match": r"\bamorti[sz]\w*",
        "de": ("Amortisation heisst: Du zahlst die Hypothek schrittweise zurück.",
               "In der Schweiz muss die zweite Hypothek (der Teil über zwei Dritteln des Belehnungswerts) in der Regel innert "
               "15 Jahren, spätestens bis zur Pensionierung, zurückgezahlt werden. Direkt amortisiert sinkt die Schuld und damit "
               "der Zins. Indirekt zahlst du in eine verpfändete Säule 3a ein: Die Schuld bleibt gleich, dafür sparst du Steuern."),
        "en": ("Amortisation means paying the mortgage back step by step.",
               "In Switzerland the second mortgage (the part above two thirds of the lending value) usually has to be repaid "
               "within 15 years, at the latest by retirement. Direct amortisation lowers the debt and so the interest. Indirect "
               "amortisation pays into a pledged pillar 3a instead: the debt stays the same, but you save taxes."),
    },
    "pillar3a": {
        "match": r"\bs[äa]ule\s*3a\b|\b3a\b|\bpillar\s*3a\b|\bthird pillar\b|\bdritte\w* s[äa]ule\b",
        "de": ("Die Säule 3a ist die steuerbegünstigte private Vorsorge.",
               "Einzahlungen bis zum jährlichen Höchstbetrag, den der Bund festlegt, kannst du vom steuerbaren Einkommen abziehen. "
               "Das Geld ist gebunden: Beziehen kannst du es frühestens fünf Jahre vor dem ordentlichen Rentenalter, vorher nur "
               "für selbst bewohntes Wohneigentum, die Selbständigkeit oder wenn du die Schweiz endgültig verlässt. "
               "Beim Bezug wird es getrennt vom übrigen Einkommen zu einem tieferen Satz besteuert."),
        "en": ("Pillar 3a is tax-advantaged private retirement saving.",
               "Contributions up to the yearly maximum set by the federal government are deductible from taxable income. The "
               "money is tied up: you can withdraw it at the earliest five years before the regular retirement age, earlier "
               "only for a home you live in, to become self-employed, or when leaving Switzerland for good. At withdrawal it is "
               "taxed separately from other income, at a lower rate."),
    },
    "pillars": {
        "match": r"\bdrei[- ]s[äa]ulen\w*|\bthree[- ]pillars?\b|\bs[äa]ulen[- ]?system\b",
        "de": ("Die Schweizer Vorsorge hat drei Säulen.",
               "Die 1. Säule (AHV/IV) sichert das Existenzminimum, für alle obligatorisch. Die 2. Säule (Pensionskasse, BVG) "
               "soll mit der AHV den gewohnten Lebensstandard erhalten, für Angestellte ab einem Mindestlohn obligatorisch. "
               "Die 3. Säule ist freiwillig: 3a gebunden und steuerbegünstigt, 3b frei."),
        "en": ("Swiss retirement provision rests on three pillars.",
               "Pillar 1 (AHV/IV) covers basic needs and is compulsory for everyone. Pillar 2 (pension fund, BVG) together with "
               "AHV is meant to keep the usual standard of living, compulsory for employees above a minimum wage. Pillar 3 is "
               "voluntary: 3a tied and tax-advantaged, 3b free."),
    },
    "affordability": {
        "match": r"\btragbarkeit\w*|\baffordability\b",
        "de": ("Die Tragbarkeit prüft, ob du dir ein Eigenheim auf Dauer leisten kannst.",
               "Banken rechnen dafür meist mit einem kalkulatorischen Zins von rund 5% statt dem heutigen, dazu Amortisation und "
               "Nebenkosten von rund 1% des Liegenschaftswerts im Jahr. Zusammen sollte das nicht mehr als einen Drittel des "
               "Bruttoeinkommens ausmachen."),
        "en": ("Affordability checks whether you can carry a home in the long run.",
               "Banks usually calculate with an imputed rate of about 5% instead of today's, plus amortisation and running costs "
               "of about 1% of the property value a year. Together this should not exceed a third of gross income."),
    },
    "equity": {
        "match": r"\beigenmittel\w*|\beigenkapital\w*|\bdown ?payment\b|\bbelehnung\w*|\bloan[- ]to[- ]value\b",
        "de": ("Für ein Eigenheim brauchst du in der Regel mindestens 20% Eigenmittel.",
               "Die Bank finanziert also höchstens 80% des Werts. Mindestens 10% müssen «harte» Eigenmittel sein, also nicht aus "
               "der Pensionskasse stammen, zum Beispiel Erspartes oder die Säule 3a."),
        "en": ("For a home you usually need at least 20% of your own funds.",
               "So the bank lends at most 80% of the value. At least 10% must be 'hard' equity, not from the pension fund, "
               "for example savings or pillar 3a."),
    },
}
_RE = {k: re.compile(v["match"], re.I) for k, v in TERMS.items()}
NOTE = {True: "Das ist eine allgemeine Erklärung, keine Beratung. Für deine Situation hilft dir deine Beraterin oder dein Berater.",
        False: "This is a general explanation, not advice. For your own situation, your advisor can help."}


_OWN = re.compile(r"\b(mein\w*|my|unser\w*|our)\b", re.I)
_PURE = re.compile(r"\b(unterschied\w*|difference|erklär\w*|explain|bedeutet|mean|wie funktionier\w*|how does)\b", re.I)


def wanted(question: str) -> bool:
    if _OWN.search(question) and not _PURE.search(question):
        return False  # "Was ist in meiner Säule 3a?" asks for their own balance, not what 3a is
    return bool(EXPLAIN.search(question)) and any(r.search(question) for r in _RE.values())


def answer(question: str, de: bool) -> dict | None:
    hits = [k for k, r in _RE.items() if r.search(question)]
    if not hits:
        return None
    lang = "de" if de else "en"
    if {"saron", "fixed"} <= set(hits):  # "Unterschied zwischen SARON und Festhypothek"
        key = ("Der Unterschied liegt beim Zinsrisiko: Bei der Festhypothek ist der Zins fest, bei der SARON-Hypothek bewegt er sich mit dem Markt."
               if de else "The difference is the interest-rate risk: a fixed-rate mortgage has a fixed rate, a SARON mortgage moves with the market.")
        text = " ".join(f"{TERMS[k][lang][0]} {TERMS[k][lang][1]}" for k in ("fixed", "saron"))
        text += (" Steigen die Zinsen, schützt dich die Festhypothek; sinken sie, profitierst du mit SARON. Viele kombinieren beides in mehreren Tranchen."
                 if de else " If rates rise, the fixed rate protects you; if they fall, SARON is cheaper. Many combine both in several tranches.")
    else:
        key = TERMS[hits[0]][lang][0]
        text = TERMS[hits[0]][lang][1]
    return {"key": key, "text": text, "step": NOTE[de], "links": [], "source": "bank_text", "intent": "explain", "checked": True}
