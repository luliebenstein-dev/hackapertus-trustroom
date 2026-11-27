"""The customer's TrustRoom profile: what they told us, and what we learned from how they use it.

Stored per customer as a JSON file inside the bank's environment (DATA_DIR). Nothing here is shared or
used for anything except arranging this customer's own TrustRoom.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))

TOPICS = {
    "month": "Getting through the month",
    "cushion": "Building a safety cushion",
    "goal": "Saving for something",
    "spending": "Understanding where my money goes",
    "invest": "My investments",
    "mortgage": "My mortgage and home",
}
VIEWS = {"calm": 0.12, "overview": 0.5, "deep": 0.88}
TONES = ("reassuring", "factual", "expert")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mode_of(detail: float) -> str:
    return "simple" if detail < 0.35 else "balanced" if detail < 0.67 else "detailed"


def suggested_from_data(facts: dict) -> dict:
    """What the accounts suggest, used to preselect onboarding answers (the customer can change everything)."""
    flags = facts["flags"]
    focus: list[str] = []
    if flags["tight_budget"]:
        focus.append("month")
    if any(g["progress"] < 1 for g in facts["goals"]):
        focus.append("cushion" if flags["tight_budget"] else "goal")
    if flags["has_portfolio"]:
        focus.append("invest")
    if flags["has_loans"]:
        focus.append("mortgage")
    if len(focus) < 2:
        focus.append("spending")
    view = "calm" if flags["tight_budget"] else "deep" if flags["has_portfolio"] else "overview"
    tone = "reassuring" if flags["tight_budget"] else "expert" if flags["has_portfolio"] else "factual"
    return {"view": view, "focus": focus[:3], "tone": tone}


def new_profile(customer_id: str) -> dict:
    return {
        "customer_id": customer_id, "version": 1, "onboarded": False, "created": now(), "updated": now(),
        "answers": {}, "detail": 0.5, "tone": "factual", "focus": [], "hidden": [], "added": [],
        "engagement": {}, "counters": {"detail_requests": 0, "sessions": 0}, "ignored": {},
        "last_session": None, "last_visible": [], "dismissed": [], "log": [], "note": None,
    }


def apply_answers(profile: dict, answers: dict, interpretation: dict | None) -> dict:
    view = answers.get("view") if answers.get("view") in VIEWS else "overview"
    detail = VIEWS[view]
    focus = [t for t in answers.get("focus") or [] if t in TOPICS]
    tone = answers.get("tone") if answers.get("tone") in TONES else "factual"

    if interpretation:
        shift = {"simpler": -0.2, "more": 0.2}.get(interpretation.get("detail") or "", 0.0)
        detail = min(max(detail + shift, 0.05), 0.95)
        focus += [t for t in interpretation.get("focus") or [] if t in TOPICS and t not in focus]
        if interpretation.get("tone") in TONES:
            tone = interpretation["tone"]

    profile.update({
        "onboarded": True, "answers": answers, "detail": detail, "focus": focus[:4], "tone": tone,
        "note": (interpretation or {}).get("summary"), "updated": now(),
    })
    log(profile, "you", f"You set up your TrustRoom: {mode_of(detail)} view, "
                        f"{', '.join(TOPICS[t].lower() for t in focus[:4]) or 'no special topics'}.")
    return profile


def log(profile: dict, kind: str, text: str) -> None:
    profile["log"] = ([{"at": now(), "kind": kind, "text": text}] + profile.get("log", []))[:40]


# --- Storage -----------------------------------------------------------------------------------

def _path(customer_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "", customer_id)
    return DATA_DIR / "profiles" / f"{safe}.json"


def load(customer_id: str) -> dict:
    path = _path(customer_id)
    if path.exists():
        try:
            return {**new_profile(customer_id), **json.loads(path.read_text(encoding="utf-8"))}
        except (OSError, json.JSONDecodeError):
            pass
    return new_profile(customer_id)


def save(profile: dict) -> None:
    path = _path(profile["customer_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    profile["updated"] = now()
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def public(profile: dict) -> dict:
    """What the browser gets (everything except internal bookkeeping)."""
    keys = ("customer_id", "onboarded", "answers", "detail", "tone", "focus", "hidden", "added", "log", "note",
            "counters")
    return {k: profile.get(k) for k in keys} | {"mode": mode_of(profile.get("detail", 0.5))}
