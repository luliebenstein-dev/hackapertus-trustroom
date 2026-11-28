"""What can I do? ("Was kann ich tun, damit es nächsten Monat besser wird?", "Gib mir Tipps")

Apertus kept inventing an amount for this ("CHF 20 a month to your savings"), the checks refused it three times and
the customer got no answer. The bank has already worked out what to do: the open points, each with its next step and a
button. This answer lists them, the urgent ones first, in the customer's language, with free counselling when money
is tight. Nothing is invented.
"""
from __future__ import annotations

import re

TODO_Q = re.compile(r"\b(?:was (?:kann|soll|könnte|muss|sollte) ich (?:tun|machen|ändern|anders machen)|wie (?:wird|kann|könnte) es besser|"
                    r"was (?:hilft|bringt) (?:mir|am meisten)|tipps?|ratschl\w*|what (?:can|should|could) i do|how (?:can|could) (?:i|it) (?:improve|get better)|"
                    r"any (?:tips|advice)|what would help)\b", re.I)
_ORDER = {"urgent": 0, "attention": 1, "info": 2}


def wanted(question: str, facts: dict) -> bool:
    return bool(TODO_Q.search(question)) and any(a.get("step") for a in facts.get("alerts") or [])


def answer(question: str, facts: dict, de: bool, translate=None) -> dict:
    T = (lambda d, e: d) if de else (lambda d, e: e)
    points = sorted([a for a in facts.get("alerts") or [] if a.get("step") and a["severity"] in _ORDER], key=lambda a: _ORDER[a["severity"]])[:3]
    lines = [f"{i}. {a['step']} ({a['title']})" for i, a in enumerate(points, start=1)]
    tight = (facts.get("flags") or {}).get("tight_budget")
    key = T(f"Das bringt am meisten, der Reihe nach:", "This helps most, in this order:")
    text = "\n".join(lines)
    if tight:
        text += T("\nWenn es öfter knapp wird: Die Budgetberatung Schweiz hilft kostenlos und vertraulich.",
                  "\nIf money is often tight: Budgetberatung Schweiz helps for free and in confidence.")
    links = [{"label": a["action"]["label"], "path": a["action"]["path"]} for a in points if (a.get("action") or {}).get("path")][:3]
    return {"key": key, "text": text, "step": None, "links": links, "source": "facts", "intent": "todo", "checked": True,
            "translate": bool(de)}  # the open points are written in English: put into German by Apertus (numbers kept)
