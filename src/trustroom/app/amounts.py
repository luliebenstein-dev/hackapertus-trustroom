"""Amounts the way people write them, in German and English.

    "CHF 20'000", "20'000 Franken", "20000.-", "20k", "20 Tausend", "1,5 Mio"
    "zwanzigtausend Euro", "fünfundzwanzigtausend", "zweihundertfünfzigtausend", "eineinhalb Millionen",
    "twenty thousand dollars", "a 5000 dollar watch", "€ 20.000", "$1,200", "£300"

parse() finds the amount, its currency and where it stands (so the rest of the sentence is the thing: "eine zwanzigtausend
Euro Kreuzfahrt" -> 20'000 EUR + "Kreuzfahrt"). to_chf() converts with the bank's own monthly rate (GET /fx-rates);
without it, a fixed fallback rate is used and said so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# CHF per 1 unit; replaced by the bank's latest monthly rates as soon as they are loaded (set_rates).
FALLBACK_RATES = {"EUR": 0.94, "USD": 0.80, "GBP": 1.10}
_rates: dict[str, float] = {}
_rates_month: str | None = None

CURRENCY = {
    "chf": "CHF", "fr": "CHF", "fr.": "CHF", "sfr": "CHF", "sfr.": "CHF", "franken": "CHF", "franke": "CHF", "francs": "CHF",
    "franc": "CHF", "stutz": "CHF", "eur": "EUR", "euro": "EUR", "euros": "EUR", "€": "EUR", "usd": "USD", "dollar": "USD",
    "dollars": "USD", "$": "USD", "us$": "USD", "gbp": "GBP", "pfund": "GBP", "pound": "GBP", "pounds": "GBP", "£": "GBP",
}
_CUR = r"(?:CHF|SFr\.?|Fr\.|Franken|Franke|francs?|Stutz|EUR|Euros?|€|USD|US\$|Dollars?|\$|GBP|Pfund|pounds?|£)"
_SCALE = {"k": 1e3, "tsd": 1e3, "tsd.": 1e3, "tausend": 1e3, "thousand": 1e3, "mio": 1e6, "mio.": 1e6, "million": 1e6,
          "millionen": 1e6, "millions": 1e6, "mrd": 1e9, "milliarde": 1e9, "milliarden": 1e9, "billion": 1e9}
_SCALE_RE = r"(?:k|tsd\.?|tausend|thousand|mio\.?|millionen|millions?|mrd\.?|milliarden?|billion)"

# --- number words -----------------------------------------------------------------------------------------
_DE_UNITS = {"null": 0, "ein": 1, "eins": 1, "eine": 1, "einen": 1, "einem": 1, "zwei": 2, "zwo": 2, "drei": 3, "vier": 4,
             "fünf": 5, "fuenf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12,
             "zwoelf": 12, "dreizehn": 13, "vierzehn": 14, "fünfzehn": 15, "fuenfzehn": 15, "sechzehn": 16, "siebzehn": 17,
             "achtzehn": 18, "neunzehn": 19, "zwanzig": 20, "dreissig": 30, "dreißig": 30, "vierzig": 40, "fünfzig": 50,
             "fuenfzig": 50, "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90}
_EN_UNITS = {"zero": 0, "one": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
             "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
             "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_HALF = {"einhalb": 0.5, "eineinhalb": 1.5, "anderthalb": 1.5, "zweieinhalb": 2.5, "dreieinhalb": 3.5, "halbe": 0.5, "half": 0.5}
_PARTS = sorted(list(_DE_UNITS) + ["hundert", "tausend", "millionen", "million", "milliarden", "milliarde", "und"] + list(_HALF),
                key=len, reverse=True)
_PART_RE = re.compile("|".join(_PARTS))


def _german_word(word: str) -> list[str] | None:
    """"zweihundertfünfzigtausend" -> ["zwei", "hundert", "fünfzig", "tausend"]; None if it isn't one number word."""
    out, i = [], 0
    while i < len(word):
        m = _PART_RE.match(word, i)
        if not m:
            return None
        out.append(m.group(0))
        i = m.end()
    return out


def _value(tokens: list[str]) -> float | None:
    """The value of number-word tokens (German or English), or None."""
    total, current, seen = 0.0, 0.0, False
    for t in tokens:
        if t in ("und", "and"):
            continue
        if t in _HALF:
            current += _HALF[t]
        elif t in _DE_UNITS or t in _EN_UNITS:
            current += _DE_UNITS.get(t, _EN_UNITS.get(t, 0))
        elif t == "hundert" or t == "hundred":
            current = (current or 1) * 100
        elif t in ("tausend", "thousand"):
            total += (current or 1) * 1000
            current = 0
        elif t in ("million", "millionen", "millions"):
            total += (current or 1) * 1e6
            current = 0
        elif t in ("milliarde", "milliarden", "billion"):
            total += (current or 1) * 1e9
            current = 0
        else:
            return None
        seen = True
    return total + current if seen else None


def _number_word_spans(text: str) -> list[tuple[float, int, int, bool]]:
    """(value, start, end, has_scale) for each run of number words in the text."""
    spans = []
    words = list(re.finditer(r"[A-Za-zÄÖÜäöüß]+", text))
    scales = ("hundert", "tausend", "million", "millionen", "milliarde", "milliarden", "hundred", "thousand", "millions", "billion")
    articles = ("a", "an", "ein", "eine", "einen", "einem", "einer")
    i = 0
    while i < len(words):
        tokens, j, scale = [], i, False
        while j < len(words):
            w = words[j].group(0).lower()
            if not tokens and w in articles:
                nxt = words[j + 1].group(0).lower() if j + 1 < len(words) else ""
                if nxt in scales:          # "eine Million", "a thousand": the article is the 1
                    tokens.append("ein")
                    j += 1
                    continue
                if _is_number_word(nxt):   # "eine zwanzigtausend Euro …": the article is just an article
                    i = j = j + 1
                    continue
                break
            part = [w] if w in _EN_UNITS or w in ("hundred", "thousand", "million", "millions", "billion", "and") else _german_word(w)
            if not part:
                break
            if w in ("and", "und") and not tokens:
                break
            tokens += part
            scale = scale or any(p in ("hundert", "tausend", "million", "millionen", "milliarde", "milliarden", "hundred",
                                       "thousand", "millions", "billion") for p in part)
            j += 1
        while tokens and tokens[-1] in ("and", "und", "a", "ein", "eine", "einen"):  # "… und", "eine" at the end
            tokens.pop()
            j -= 1
        value = _value(tokens) if tokens else None
        if value and j > i:
            spans.append((value, words[i].start(), words[j - 1].end(), scale))
            i = j
        else:
            i += 1
    return spans


def _is_number_word(w: str) -> bool:
    return w in _EN_UNITS or w in ("hundred", "thousand", "million", "millions", "billion") or bool(_german_word(w))


# --- amounts -----------------------------------------------------------------------------------------------
@dataclass
class Amount:
    value: float          # in its own currency
    currency: str         # CHF, EUR, USD, GBP
    start: int
    end: int
    explicit: bool        # a currency or a price word stands with it ("Euro", "für", "kostet"), not just a number

    @property
    def chf(self) -> float:
        return to_chf(self.value, self.currency)


_DIGITS = r"(\d{1,3}(?:[’'.,\s]\d{3})+|\d+)(?:[.,](\d{1,2}))?(?:\.[-–]+)?"
_NOT_AFTER = r"(?!\s*(?:monat\w*|jahr\w*|tag\w*|woche\w*|person\w*|leute|stück|km|%|mal|minute\w*|stunde\w*|month\w*|year\w*|" \
             r"day\w*|week\w*|people|times|ps|kw|gb|tb|zoll|inch\w*)\b)"
_PRICE_WORD = r"(?:für|um|zu|zum preis von|for|at|kostet|kosten|kostete|costs?|preis|price|betrag|amount|budget|von|of|ca\.?|circa|etwa|ungefähr|rund|about|around)"


def _num(digits: str, cents: str | None) -> float:
    whole = float(re.sub(r"[’'.,\s]", "", digits))
    return whole + (int(cents) / 10 ** len(cents) if cents else 0)


def parse(text: str) -> Amount | None:
    """The first amount in the text, or None. Numbers that are counts, model numbers or durations are not amounts."""
    found: list[Amount] = []
    # 1. a currency before or after digits: "CHF 20'000", "€ 20.000", "$1,200", "20'000 Euro", "5000 Dollar", "20k CHF"
    for m in re.finditer(r"(?<![\w$€£])(" + _CUR + r")\s?" + _DIGITS + r"\s*(" + _SCALE_RE + r")?(?!\w)", text, re.I):
        value = _num(m.group(2), m.group(3)) * _SCALE.get((m.group(4) or "").lower(), 1)
        found.append(Amount(value, CURRENCY.get(m.group(1).lower(), "CHF"), m.start(), m.end(), True))
    for m in re.finditer(r"(?<![\w.,'’])" + _DIGITS + r"\s*(" + _SCALE_RE + r")?\s*(" + _CUR + r")(?![\w])", text, re.I):
        value = _num(m.group(1), m.group(2)) * _SCALE.get((m.group(3) or "").lower(), 1)
        cur = m.group(4).lower()
        found.append(Amount(value, CURRENCY.get(cur, CURRENCY.get(cur.rstrip("s"), "CHF")), m.start(), m.end(), True))
    for m in re.finditer(r"(?<![\w.,'’])(\d{1,3}(?:[’']\d{3})+|\d+)\.[-–]{1,2}(?!\d)", text):  # Swiss price notation "20'000.-"
        found.append(Amount(_num(m.group(1), None), "CHF", m.start(), m.end(), True))
    # 2. number words, with or without a currency: "zwanzigtausend Euro", "twenty thousand", "eineinhalb Millionen"
    for value, s, e, scale in _number_word_spans(text):
        cur = re.match(r"\s*(" + _CUR + r")(?![\w])", text[e:], re.I)
        before = re.search(_PRICE_WORD + r"\s*$", text[:s], re.I)
        if cur:
            found.append(Amount(value, CURRENCY.get(cur.group(1).lower(), "CHF"), s, e + cur.end(), True))
        elif scale or before:
            found.append(Amount(value, "CHF", s, e, bool(before)))
    # 3. digits with a scale: "20k", "20 Tausend", "1,5 Mio"
    for m in re.finditer(r"(?<![\w.,'’])(\d{1,4}(?:[.,]\d{1,2})?)\s*(" + _SCALE_RE + r")(?!\w)", text, re.I):
        value = float(m.group(1).replace(",", ".")) * _SCALE[m.group(2).lower()]
        money = m.group(2).lower() == "k" or bool(re.search(_PRICE_WORD + r"\s*$", text[:m.start()], re.I))  # "20k" is money talk
        found.append(Amount(value, "CHF", m.start(), m.end(), money))
    # 4. a bare number after a price word: "für 150000", "um 150'000", "Preis: 2500"
    for m in re.finditer(r"\b" + _PRICE_WORD + r"\s*[:=]?\s*" + _DIGITS + r"\b" + _NOT_AFTER, text, re.I):
        value = _num(m.group(1), m.group(2))
        if value >= 10:
            found.append(Amount(value, "CHF", m.start(1), m.end(), True))
    found = [a for a in found if a.value > 0]
    if not found:
        return None
    # the earliest; for the same place the longest (the one with the currency)
    found.sort(key=lambda a: (a.start, -(a.end - a.start)))
    return found[0]


def strip(text: str, amount: Amount) -> str:
    """The text without the amount (and a "für"/"for" right before it): "eine zwanzigtausend Euro Kreuzfahrt" -> "eine Kreuzfahrt"."""
    before = re.sub(r"\s*\b(?:für|um|zu|zum preis von|for|at|kostet|kosten|costs?|preis|price|von|of|ca\.?|circa|etwa|ungefähr|rund|"
                    r"about|around)\s*[:=]?\s*$", " ", text[:amount.start], flags=re.I)
    return re.sub(r"\s+", " ", before + " " + text[amount.end:]).strip()


def set_rates(items: list[dict]) -> None:
    """The bank's monthly rates (GET /fx-rates): the latest month per currency."""
    global _rates, _rates_month
    latest: dict[str, tuple[str, float]] = {}
    for it in items:
        cur, month, rate = it.get("currency"), it.get("month", ""), it.get("rate")
        if cur and rate and (cur not in latest or month > latest[cur][0]):
            latest[cur] = (month, float(rate))
    if latest:
        _rates = {c: r for c, (_, r) in latest.items()}
        _rates_month = max(m for m, _ in latest.values())


def rate(currency: str) -> float:
    return 1.0 if currency == "CHF" else _rates.get(currency, FALLBACK_RATES.get(currency, 1.0))


def rate_source() -> str | None:
    return _rates_month


def to_chf(value: float, currency: str) -> float:
    return round(value * rate(currency), 2)
