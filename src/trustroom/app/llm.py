"""Apertus for the two jobs where language matters; numbers always come from insights.py.

1. `narrate`: a one- or two-sentence headline in the customer's chosen tone. Guardrail: every number in
   the model's text must appear in the facts we gave it, otherwise we fall back to the template text.
2. `interpret`: turns the free-text onboarding answer ("numbers stress me out") into profile hints.

Both work without a model (LLM_* unset or the call fails): deterministic templates and keywords.
"""

from __future__ import annotations

import json
import os
import re

from openai import AsyncOpenAI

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


def _facts_for_model(facts: dict) -> dict:
    ml = facts["money_left"]
    return {
        "customer_first_name": facts["customer"]["first_name"],
        "status": facts["status"],
        "to_do": [{"severity": a["severity"], "title": a["title"], "explanation": a["simple"]}
                  for a in facts["alerts"] if a["severity"] in ("urgent", "attention")][:4],
        "good_to_know": [a["title"] for a in facts["alerts"] if a["severity"] == "info"][:2],
        "good_news": [a["title"] for a in facts["alerts"] if a["severity"] == "good"][:3],
        "money_left_until_payday": None if not facts["payday"] else {
            "after_bills_chf": round(ml["after_bills"]), "payday": _fmt_day(ml["until"]), "days": ml["days"]},
    }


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


def clean_headline(raw: str) -> str | None:
    """One line, no greeting, at most two sentences; None if it is still too long for a headline."""
    text = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S)
    lines = [l.strip() for l in text.strip().strip('"').splitlines() if l.strip()]
    if lines and re.match(r"^(hi|hello|hey|dear|hallo|liebe[r]?|grüezi)\b[^.!?]{0,40}[,!]?$", lines[0], re.I):
        lines = lines[1:]  # drop a greeting line ("Hi Daniela,")
    text = " ".join(lines)
    text = re.sub(r"^(hi|hello|hey|dear)\s+\w+[,!]\s*", "", text, flags=re.I)
    sentences = re.split(r"(?<=[.!?])\s+", text)
    text = " ".join(sentences[:2]).strip()
    return text if text and len(text) <= 320 else None


async def narrate(facts: dict, tone: str) -> dict:
    fallback = {"text": template_headline(facts, tone), "source": "template"}
    if not ENABLED:
        return fallback
    given = _facts_for_model(facts)
    given_text = json.dumps(given, ensure_ascii=False)
    messages = [
        {"role": "system", "content": (
            "You write the one headline at the top of a customer's personal banking space. "
            "Write at most two short sentences in English, addressed to the customer as 'you', as one line: "
            "no greeting, no name, no line breaks, no lists. "
            f"Style: {TONE_GUIDE.get(tone, TONE_GUIDE['factual'])} "
            "Use ONLY the facts provided. Do not add numbers, dates or advice that are not in the facts. "
            "Do not recommend credit products or investments. Mention the most important point in 'to_do' first. "
            "If 'to_do' is empty, reassure the customer: nothing needs doing; 'good_to_know' may follow as a calm "
            "tip, never as a warning. Never write the word 'status'.")},
        {"role": "user", "content": f"Facts (JSON): {given_text}"},
    ]
    try:
        response = await _client.chat.completions.create(model=LLM_NAME, messages=messages, temperature=0.3,
                                                         max_tokens=120)
        text = clean_headline(response.choices[0].message.content or "")
    except Exception as error:  # noqa: BLE001 - any model failure falls back to the template
        print(f"narrate failed: {error}", flush=True)
        return fallback
    if not text:
        return fallback
    if not numbers_are_grounded(text, given_text + " " + fallback["text"]):
        print(f"narrate rejected (ungrounded numbers): {text!r}", flush=True)
        return fallback | {"rejected": True}
    return {"text": text, "source": "apertus", "model": LLM_NAME}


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
