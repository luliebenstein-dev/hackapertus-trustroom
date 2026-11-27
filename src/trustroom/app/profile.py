"""The customer's TrustRoom profile: what they told us, and what we learned from how they use it.

Stored per customer as a JSON file inside the bank's environment (DATA_DIR). Nothing here is shared or
used for anything except arranging this customer's own TrustRoom.
"""

from __future__ import annotations

import json
import math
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
GOAL_KINDS = ("car", "trip", "home", "other")
STANDARD = {"detail": 0.5, "tone": "factual", "focus": []}  # the same view for every customer


def clean_goal(goal: dict | None, account_ids: set[str]) -> dict | None:
    """Validate a goal the customer entered; None removes it."""
    if not goal:
        return None
    try:
        target = float(goal.get("target") or 0)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(target) or target <= 0:  # "nan"/"inf" would break the JSON response
        return None
    date_ok = isinstance(goal.get("target_date"), str) and re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", goal["target_date"])
    return {
        "name": str(goal.get("name") or "My goal").strip()[:60] or "My goal",
        "kind": goal.get("kind") if goal.get("kind") in GOAL_KINDS else "other",
        "target": round(min(target, 10_000_000), 2),
        "target_date": goal["target_date"] if date_ok else None,
        "account_id": goal.get("account_id") if goal.get("account_id") in account_ids else None,
    }
TONES = ("reassuring", "factual", "expert")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mode_of(detail: float) -> str:
    return "simple" if detail < 0.35 else "balanced" if detail < 0.67 else "detailed"


# There is no separate tone choice: the wording follows the complexity the customer picked.
TONE_BY_MODE = {"simple": "reassuring", "balanced": "factual", "detailed": "expert"}


def tone_of(profile: dict) -> str:
    """The tone for this profile, derived from its complexity (detail level)."""
    return TONE_BY_MODE[mode_of(float(profile.get("detail", 0.5)))]


def set_view(profile: dict, view: str) -> bool:
    """Set the complexity (calm / overview / deep); returns True when it changed."""
    if view not in VIEWS or mode_of(profile.get("detail", 0.5)) == mode_of(VIEWS[view]):
        return False
    profile["detail"] = VIEWS[view]
    profile["tone"] = tone_of(profile)
    return True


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
    return {"view": view, "focus": focus[:3], "tone": TONE_BY_MODE[mode_of(VIEWS[view])]}


def new_profile(customer_id: str) -> dict:
    return {
        "customer_id": customer_id, "version": 1, "onboarded": False, "created": now(), "updated": now(),
        "answers": {}, "detail": 0.5, "tone": "factual", "focus": [], "hidden": [], "added": [], "goal": None,
        "memories": [], "memory_edits": {},
        "engagement": {}, "counters": {"detail_requests": 0, "sessions": 0}, "ignored": {},
        "last_session": None, "last_visible": [], "dismissed": [], "log": [], "note": None,
    }


def apply_answers(profile: dict, answers: dict, interpretation: dict | None, account_ids: set[str] = frozenset()) -> dict:
    view = answers.get("view") if answers.get("view") in VIEWS else "overview"
    detail = VIEWS[view]
    focus = [t for t in answers.get("focus") or [] if t in TOPICS]

    if interpretation:
        shift = {"simpler": -0.2, "more": 0.2}.get(interpretation.get("detail") or "", 0.0)
        detail = min(max(detail + shift, 0.05), 0.95)
        focus += [t for t in interpretation.get("focus") or [] if t in TOPICS and t not in focus]

    goal = clean_goal(answers.get("goal"), set(account_ids)) if "goal" in focus else None
    profile.update({
        "onboarded": True, "answers": answers, "detail": detail, "focus": focus[:4], "tone": TONE_BY_MODE[mode_of(detail)], "goal": goal,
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
    keys = ("customer_id", "onboarded", "answers", "detail", "tone", "focus", "hidden", "added", "goal", "log", "note",
            "counters")
    return {k: profile.get(k) for k in keys} | {"mode": mode_of(profile.get("detail", 0.5))}
