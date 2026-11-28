"""Apertus for the two jobs where language matters; numbers always come from insights.py.

1. `narrate`: a one- or two-sentence headline in the customer's chosen tone. Guardrail: the model writes no
   figures, only named placeholders that the code fills in (see slots.py); any other figure, or a placeholder
   that isn't offered, and we fall back to the template text.
2. `interpret`: turns the free-text onboarding answer ("numbers stress me out") into profile hints.

Both work without a model (LLM_* unset or the call fails): deterministic templates and keywords.
"""

from __future__ import annotations

import json
import os
import re

from openai import AsyncOpenAI

from . import slots as number_slots
from .insights import _fmt_chf, _fmt_day
from .profile import TOPICS

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_NAME = os.getenv("LLM_NAME", "")
ENABLED = bool(LLM_BASE_URL and LLM_NAME and LLM_API_KEY)
_client = AsyncOpenAI(base_url=LLM_BASE_URL or None, api_key=LLM_API_KEY or "none", timeout=25) if ENABLED else None

TONE_GUIDE = {
    "reassuring": "Warm, calm and very simple. Short sentences, no jargon, no blame. Never alarming, but clear "
                  "about what must be done. If money is tight, be kind and practical.",
    "factual": "Brief and neutral. Plain words, key facts first.",
    "expert": "Precise and compact. Financial terms are fine. No filler.",
}


# --- Headline -------------------------------------------------------------------------------

def template_headline(facts: dict, tone: str) -> str:
    status = facts["status"]
    alerts = [a for a in facts["alerts"] if a["severity"] in ("urgent", "attention")]
    first = alerts[0]["title"] if alerts else None
    ml = facts["money_left"]
    if status == "urgent":
        text = {"reassuring": f"Please take care of this first: {first}. Everything else is under control.",
                "factual": f"Urgent: {first}.",
                "expert": f"Action required: {first}."}[tone]
    elif status == "attention":
        text = {"reassuring": f"All in all you're fine. One thing is worth a look: {first}.",
                "factual": f"{len(alerts)} item{'s' if len(alerts) > 1 else ''} to check. First: {first}.",
                "expert": f"{len(alerts)} open point{'s' if len(alerts) > 1 else ''}; first: {first}."}[tone]
    else:
        text = {"reassuring": "Your bills are covered and nothing needs doing right now.",
                "factual": "Nothing needs doing right now.",
                "expert": ""}[tone]
    if facts["payday"] and ml["after_bills"] >= 0:
        text = text + (f" After your bills, {_fmt_chf(ml['after_bills'])} remain until payday on {_fmt_day(ml['until'])}."
                 if tone != "expert" else f" Free liquidity until {_fmt_day(ml['until'])}: {_fmt_chf(ml['after_bills'])}.")
    return text.strip() or "No open issues."


def _trim(text: str, limit: int) -> str:
    """Shorten at a sentence end or word boundary, never mid-word."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > limit // 2 else cut[:cut.rfind(" ")].rstrip(",;:—-") + "…"


_NUMBER = re.compile(r"\d[\d'’,.]*\d|\d")


def _numbers(text: str) -> set[float]:
    out = set()
    for raw in _NUMBER.findall(text):
        clean = re.sub(r"[’',]", "", raw).rstrip(".")
        try:
            out.add(round(float(clean), 0))
        except ValueError:
            continue
    return out


def numbers_are_grounded(text: str, source: str, allow_small: int = 0) -> bool:
    """True if every number in `text` also appears in `source` (rounded to whole units).

    `allow_small` lets counts like "3 bills" or "2 months" (≤ that value) pass without a source.
    """
    allowed = _numbers(source)
    return all(n in allowed or 0 <= n <= allow_small for n in _numbers(text))


HEADLINE_PROMPT = """<role>
You write the one headline at the top of a customer's personal space in their e-banking.
</role>

<rules>
1. At most two short sentences, under 30 words, in English, addressed to the customer as "you", as one line.
2. No greeting and no name. No lists, no line breaks.
3. {rules}
4. Use only what the placeholders say. No advice of your own, no credit products, no investments.
5. If {{first_point}} is listed, start with it as the object of a calm, natural sentence, e.g.
   "Most important right now: {{first_point}}." Never put it after a verb like "resolve" or "handle". Then, if
   {{left_until_payday}} is listed, add what is left, e.g. "After your bills, {{left_until_payday}} remain until {{payday}}."
6. If {{first_point}} is not listed, nothing needs doing: say so plainly, e.g. "Nothing needs doing right now;
   {{left_until_payday}} remain until {{payday}}." Do not list good news. Never write "First up".
7. Style: {tone}
</rules>

<check>Under 30 words? No greeting or name? No figure outside a placeholder? Reads like a person speaking?</check>

Reply with the headline only."""

CALM_HEADLINE_PROMPT = """<role>
You write two gentle sentences for a customer who just pressed the calm button in their e-banking because money feels
like too much right now.
</role>

<rules>
1. In English, addressed to the customer as "you", one line, under 30 words. No greeting, no name.
2. First sentence: acknowledge kindly that it is a lot, and that it is okay.
3. Second sentence: only one thing for today. If {{first_point}} is listed, name it as the object, e.g.
   "Today, just one thing: {{first_point}}." If it is not listed, say that nothing is urgent today; if
   {{good_news}} is listed, you may add it, e.g. "Nothing is urgent today: {{good_news}}."
4. {rules}
5. No advice of your own, no urgency words ("must", "immediately", "urgent"), no exclamation marks.
</rules>

Reply with the two sentences only."""


async def narrate(facts: dict, tone: str, calm: bool = False) -> dict:
    fallback = {"text": calm_headline(facts) if calm else template_headline(facts, tone), "source": "template"}
    if calm:  # the calm view's line is fixed and factual: right in every situation, at once
        return fallback
    if not ENABLED:
        return fallback
    if calm:
        slots = calm_slots(facts)
        system = CALM_HEADLINE_PROMPT.format(rules=number_slots.RULES)
    else:
        slots = number_slots.for_headline(facts)
        system = HEADLINE_PROMPT.format(rules=number_slots.RULES, tone=TONE_GUIDE.get(tone, TONE_GUIDE["factual"]))
    given = {"status": facts["status"], "placeholders": number_slots.for_prompt(slots)}
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Situation and placeholders (JSON): {json.dumps(given, ensure_ascii=False)}"},
    ]
    try:
        response = await _client.chat.completions.create(model=LLM_NAME, messages=messages, temperature=0.3,
                                                         max_tokens=160)
        raw = re.sub(r"<think>.*?</think>", "", response.choices[0].message.content or "", flags=re.S)
    except Exception as error:  # noqa: BLE001 - any model failure falls back to the template
        print(f"narrate failed: {error}", flush=True)
        return fallback
    raw = " ".join(raw.split()).strip('"“” ')  # one line: the model sometimes writes paragraphs or quotes
    raw = re.sub(r"^(?:hi|hello|hallo|dear)\b[^,.!]*[,.!]\s*", "", raw, flags=re.I)  # a greeting slipped in anyway
    text = number_slots.fill(raw, slots, 320)
    if not text:
        print(f"narrate rejected (figure outside a placeholder or unknown placeholder): {raw!r}", flush=True)
        return fallback | {"rejected": True}
    if calm and "first_point" not in slots and re.search(r"one thing|eine sache", text, re.I):
        return fallback  # good news phrased as a task to do
    return {"text": text[:1].upper() + text[1:], "source": "apertus", "model": LLM_NAME}


def calm_slots(facts: dict) -> number_slots.Slots:
    """Calm mode names only something urgent; a status ("Sparkonto: … of …") is not a thing to do today."""
    urgent = [a for a in facts["alerts"] if a["severity"] == "urgent"]
    good = [a for a in facts["alerts"] if a["severity"] == "good" and a["id"] == "money-lasts"]
    out: number_slots.Slots = {}
    if urgent:
        out["first_point"] = number_slots.Slot(urgent[0]["title"], "The one urgent thing for today")
    elif good:
        out["good_news"] = number_slots.Slot(good[0]["title"], "Something that is fine")
    return out


def calm_headline(facts: dict) -> str:
    slots = calm_slots(facts)
    # Plain and factual: where they stand, not how they should feel (no "it's okay", no "breathe").
    if "first_point" in slots:
        return "One thing needs you today. Everything else can wait."  # what it is, the panel below says
    if "good_news" in slots:
        return f"Nothing needs you today. {slots['good_news'].value}."
    return "Nothing needs you today."


# --- Onboarding free text ---------------------------------------------------------------------

KEYWORDS = {
    "simpler": ("simple", "easy", "stress", "overwhelm", "einfach", "überforder", "keep it short", "no time",
                "don't understand", "nicht verstehe", "angst", "worried", "sorgen"),
    "more": ("detail", "chart", "graph", "data", "analy", "numbers", "excel", "zahlen", "statistik", "trend"),
    "month": ("end of the month", "monatsende", "tight", "knapp", "bills", "rechnungen", "single", "alleinerziehend"),
    "cushion": ("emergency", "notgroschen", "reserve", "cushion", "buffer"),
    "goal": ("save for", "sparen für", "trip", "reise", "car", "auto", "wedding", "house"),
    "spending": ("spend", "ausgaben", "where my money", "budget"),
    "invest": ("invest", "etf", "stock", "aktie", "portfolio", "depot", "retire", "pension", "rente"),
    "mortgage": ("mortgage", "hypothek", "house", "haus", "renewal"),
}


def keyword_interpretation(text: str) -> dict:
    t = text.lower()
    hits = {k for k, words in KEYWORDS.items() if any(w in t for w in words)}
    detail = "simpler" if "simpler" in hits else "more" if "more" in hits else None
    return {"detail": detail, "focus": [k for k in TOPICS if k in hits],
            "tone": "reassuring" if "simpler" in hits else None, "summary": None, "source": "keywords"}


async def interpret(text: str) -> dict | None:
    text = (text or "").strip()[:600]
    if not text:
        return None
    fallback = keyword_interpretation(text)
    if not ENABLED:
        return fallback
    schema = ('{"detail": "simpler" | "more" | null, "focus": [zero or more of ' + ", ".join(f'"{k}"' for k in TOPICS)
              + '], "tone": "reassuring" | "factual" | "expert" | null, "summary": "<one short sentence, what you '
              'understood, addressed to the customer as you>"}')
    messages = [
        {"role": "system", "content": (
            "A bank customer is setting up their personal finance space and wrote a note about themselves. "
            "Translate it into settings. Topics: " + "; ".join(f"{k} = {v}" for k, v in TOPICS.items()) + ". "
            f"Answer with JSON only, exactly this shape: {schema}")},
        {"role": "user", "content": text},
    ]
    try:
        response = await _client.chat.completions.create(model=LLM_NAME, messages=messages, temperature=0,
                                                         max_tokens=200)
        content = response.choices[0].message.content or ""
        data = json.loads(re.search(r"\{.*\}", content, re.S).group(0))
    except Exception as error:  # noqa: BLE001
        print(f"interpret failed: {error}", flush=True)
        return fallback
    return {
        # The model reading "more" where the customer clearly wrote about stress would make the view busier:
        # when the keyword reading says "simpler", that wins.
        "detail": fallback["detail"] if fallback["detail"] == "simpler"
                  else data.get("detail") if data.get("detail") in ("simpler", "more") else None,
        "focus": [t for t in data.get("focus") or [] if t in TOPICS],
        "tone": data.get("tone") if data.get("tone") in ("reassuring", "factual", "expert") else None,
        "summary": _trim(str(data.get("summary") or ""), 200) or None, "source": "apertus",
    }
