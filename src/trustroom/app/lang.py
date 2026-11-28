"""Which language did the customer write in? One answer for the whole chat.

Every module used to guess on its own, with lists that contained words both languages share: "What was my savings
rate last year?" counted as German because of "was". Here words that exist in both ("was", "die", "an", "in") don't
count; German- and English-only words are weighed against each other, and umlauts and ß count for German.
French and Italian (the bank's other languages) are treated as not-English for translation, see not_english().
"""
from __future__ import annotations

import re

_DE = re.compile(r"\b(ich|mich|mir|mein\w*|dein\w*|wie|wieso|warum|wann|wo|wohin|woher|wofür|viel\w*|habe|hab|hast|hat|kann|"
                 r"kannst|könnte|muss|soll|bitte|und|oder|ist|sind|der|das|dem|den|des|ein|eine\w*|nicht|kein\w*|noch|schon|auch|"
                 r"für|mit|von|zum|zur|bei|nach|seit|bis|über|letzte\w*|nächste\w*|diese\w*|monat\w*|jahr\w*|heute|morgen|gestern|"
                 r"geld|zeig\w*|gib|erstelle\w*|ausgegeben|ausgaben|einnahmen|gespart|sparen|leisten|bezahlt|zahle\w*|lohn|"
                 r"rechnung\w*|konto|konten|ziel|reicht|bleibt|tun|machen|erkläre?|unterschied|zwischen)\b", re.I)
_EN = re.compile(r"\b(i|i'm|i've|my|me|mine|you|your|what|what's|how|why|when|where|which|who|much|many|did|do|does|have|has|"
                 r"can|could|should|would|will|am|are|is|the|a|an|and|or|not|no|yet|already|also|for|with|from|to|of|at|by|"
                 r"since|until|last|next|this|that|these|month\w*|year\w*|today|tomorrow|yesterday|money|show|give|create|"
                 r"spend|spent|spending|income|saved|save|savings|afford|paid|pay|salary|bill\w*|account\w*|goal|enough|left|"
                 r"please|explain|difference|between)\b", re.I)
_OTHER = re.compile(r"[àéèçâêîôû]|\b(je|mon|ma|mes|combien|quand|est-ce|pourquoi|il mio|la mia|quanto|posso|quando|perché)\b", re.I)


def german(text: str) -> bool:
    """True if the text is German; ties and texts without any clue count as German (the bank's default)."""
    t = text or ""
    de = len(_DE.findall(t)) + 2 * len(re.findall(r"[äöüß]", t, re.I))
    en = len(_EN.findall(t))
    return de >= en


def not_english(text: str) -> bool:
    """German, French or Italian: an answer written in English must be translated."""
    t = text or ""
    return german(t) or bool(_OTHER.search(t))


_WD = {"Mon": "Mo", "Tue": "Di", "Wed": "Mi", "Thu": "Do", "Fri": "Fr", "Sat": "Sa", "Sun": "So"}
_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_MONTH = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
_DE_MONTH = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
_DAY_RE = re.compile(r"\b(?:(Mon|Tue|Wed|Thu|Fri|Sat|Sun) )?(\d{1,2}) (" + "|".join(_MON) + r")\b(?: (20\d\d))?")
_MONTH_RE = re.compile(r"\b(" + "|".join(_MONTH) + r") (20\d\d)\b")


def german_dates(text: str | None) -> str | None:
    """English dates that the bank's figures carry ("Wed 31 Mar 2027", "December 2027") written the Swiss German way
    ("Mi 31.3.2027", "Dezember 2027") inside a German answer. Only full date shapes are touched, never other words."""
    if not text:
        return text

    def day(m: re.Match) -> str:
        wd, d, mon, y = m.groups()
        if not wd and not y:
            return m.group(0)  # "5 Mar" alone could be anything; with a weekday or a year it is a date
        return f"{_WD[wd] + ' ' if wd else ''}{int(d)}.{_MON.index(mon) + 1}.{y or ''}"

    text = re.sub(r"(\d\.\d{1,2}\.)\.(?!\.)", r"\1", _DAY_RE.sub(day, text))  # "25.12.." at a sentence end
    return _MONTH_RE.sub(lambda m: f"{_DE_MONTH[_MONTH.index(m.group(1))]} {m.group(2)}", text)
