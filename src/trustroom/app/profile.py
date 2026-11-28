"""The customer's TrustRoom profile: what they told us, and what we learned from how they use it.

Stored per customer as a JSON file inside the bank's environment (DATA_DIR). Nothing here is shared or used
for anything except arranging this customer's own TrustRoom. The customer can see, export and delete it.

Six dimensions (spec §2), each a continuous score 0–1 with a confidence and a source:
    depth                  0 = "just tell me if it's OK" … 1 = "show me all the data"
    literacy               comfort with financial terms
    time_budget            time and attention the customer wants to spend
    loss_sensitivity       how stressful losses feel (never guessed from data)
    complexity             accounts / asset classes / loans (from the data, not asked)
    notification_tolerance how often the customer wants to hear from us
"Stated" values come from the customer; "inferred" ones from behaviour (only with consent) never overwrite a
stated value silently (see adapt.py).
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
SCHEMA_VERSION = 2
CONSENT_TEXT_VERSION = "2026-11-1"

TOPICS = {
    "month": "Getting through the month",
    "cushion": "Building a safety cushion",
    "goal": "Saving for something",
    "spending": "Understanding where my money goes",
    "invest": "My investments",
    "mortgage": "My mortgage and home",
}
DIMENSIONS = ("depth", "literacy", "time_budget", "loss_sensitivity", "complexity", "notification_tolerance")
DIMENSION_LABELS = {
    "depth": "How much detail you want", "literacy": "Comfort with financial terms",
    "time_budget": "Time you want to spend", "loss_sensitivity": "How much losses worry you",
    "complexity": "How varied your finances are", "notification_tolerance": "How often we may get in touch",
}
# Onboarding answers → stated values (spec §1).
ANSWER_VALUES = {
    "depth": {"ok": 0.10, "overview": 0.50, "all": 0.90},
    "literacy": {"low": 0.15, "mid": 0.50, "high": 0.90},
    "time_budget": {"low": 0.10, "mid": 0.40, "high": 0.85},
    "loss_sensitivity": {"stress": 0.85, "calm": 0.45, "all": 0.15},
    "notification_tolerance": {"on_demand": 0.15, "weekly": 0.50, "daily": 0.85},
}
ANSWER_CONFIDENCE = {"depth": 0.8, "literacy": 0.7, "time_budget": 0.8, "loss_sensitivity": 0.7, "notification_tolerance": 0.8}
VIEWS = {"calm": "ok", "overview": "overview", "deep": "all"}  # answers of the first version
GOAL_KINDS = ("car", "trip", "home", "other")
TONES = ("reassuring", "factual", "expert")
RHYTHMS = ("on_demand", "weekly", "daily")
# The standard view: the same for every customer, ignores the personalisation.
STANDARD = {"detail": 0.5, "tone": "factual", "focus": []}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mode_of(detail: float) -> str:
    return "simple" if detail < 0.33 else "balanced" if detail < 0.66 else "detailed"


def score(value: float, confidence: float, source: str) -> dict:
    return {"value": round(value, 3), "confidence": round(confidence, 2), "source": source,
            "stated_value": round(value, 3) if source == "stated" else None, "inferred_value": None,
            "locked": False, "updated_at": now(), "evidence": []}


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


def clean_target(target: dict | None) -> dict | None:
    """Allocation target set by the customer: {asset class: share 0–1}, shares summing to about 1."""
    if not target:
        return None
    out = {}
    for k, v in target.items():
        try:
            share = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(share) and 0 <= share <= 1 and isinstance(k, str) and k.strip():
            out[k.strip()[:40]] = round(share, 4)
    return out if out and abs(sum(out.values()) - 1) <= 0.02 else None


# --- Derived view parameters (spec §3a) -------------------------------------------------------------

def dim(profile: dict, name: str) -> float:
    return float(((profile.get("dimensions") or {}).get(name) or {}).get("value", 0.5))


def view_level(profile: dict) -> float:
    return round(0.6 * dim(profile, "depth") + 0.25 * dim(profile, "time_budget") + 0.15 * dim(profile, "literacy"), 3)


def derived_tone(profile: dict) -> str:
    if dim(profile, "literacy") > 0.7 and dim(profile, "loss_sensitivity") <= 0.6:
        return "expert"
    if dim(profile, "literacy") < 0.35 or dim(profile, "loss_sensitivity") > 0.6:
        return "reassuring"
    return "factual"


def recompute(profile: dict) -> None:
    """Keep the view level (`detail`) and the tone in line with the dimensions."""
    profile["detail"] = view_level(profile)
    if not profile.get("tone_set_by_user"):
        profile["tone"] = derived_tone(profile)


def complexity_from_data(facts: dict) -> float:
    accounts = [a for a in facts["accounts"] if a["balance"] > 0]
    positions = len((facts.get("portfolio") or {}).get("positions") or [])
    value = (0.3 * min(len(accounts) / 6, 1) + 0.3 * max(len(facts["asset_classes"]) - 1, 0) / 2
             + 0.2 * bool(facts.get("loans")) + 0.2 * min(positions / 6, 1))
    return round(min(value, 1.0), 3)


def set_complexity(profile: dict, facts: dict) -> None:
    s = profile["dimensions"]["complexity"]
    value = complexity_from_data(facts)
    if s["source"] != "data" or abs(s["value"] - value) > 0.001:
        profile["dimensions"]["complexity"] = score(value, 0.9, "data")


# --- Profile life cycle --------------------------------------------------------------------------------

# There is no separate tone choice (one style choice, as in the design system): the wording follows the
# customer's answers about financial terms and about losses (spec §3a), not a setting of its own.
TONE_BY_MODE = {"simple": "reassuring", "balanced": "factual", "detailed": "expert"}  # profiles without dimensions


def tone_of(profile: dict) -> str:
    """The wording for this profile: from literacy and loss sensitivity; by view level for old-style profiles."""
    if "dimensions" in profile:
        return derived_tone(profile)
    return TONE_BY_MODE[mode_of(float(profile.get("detail", 0.5)))]


def set_view(profile: dict, view: str) -> bool:
    """The customer picks calm / overview / deep: a stated depth (spec §1, Q1). True when the view changed."""
    if view not in VIEWS or "dimensions" not in profile:
        return False
    before = mode_of(profile.get("detail", 0.5))
    set_stated(profile, "depth", ANSWER_VALUES["depth"][VIEWS[view]], f"You chose the {view} view")
    return mode_of(profile["detail"]) != before


def suggested_from_data(facts: dict) -> dict:
    """Hints for Q1, Q5 and Q6 only (spec §1): shown as 'suggested from your accounts', never pre-ticked.
    Q2 (literacy) and Q4 (loss sensitivity) are never suggested from data."""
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
    depth = "ok" if flags["tight_budget"] else "all" if flags["has_portfolio"] else "overview"
    contact = "on_demand" if flags["tight_budget"] else "weekly"
    return {"depth": depth, "focus": focus[:3], "contact": contact}


def new_profile(customer_id: str) -> dict:
    return {
        "customer_id": customer_id, "schema_version": SCHEMA_VERSION, "onboarded": False,
        "created": now(), "updated": now(), "answers": {},
        "dimensions": {d: score(0.5, 0.2, "default") for d in DIMENSIONS},
        "consent": {"behavioural_profiling": {"granted": False, "at": None, "text_version": CONSENT_TEXT_VERSION}},
        "checkin": {"rhythm": "weekly", "channels": ["in_app"]},
        "ui": {"view_locked": False, "large_text": False, "web_search": True},
        "allocation_target": None,
        "detail": 0.5, "tone": "factual", "tone_set_by_user": False, "focus": [], "hidden": [], "added": [], "goal": None,
        "memories": [], "memory_edits": {},
        "engagement": {}, "counters": {"sessions": 0}, "ignored": {},
        "last_session": None, "last_visible": [], "last_eval": None, "last_review": None,
        "dismissed": [], "cooldowns": {}, "log": [], "note": None,
    }


def apply_answers(profile: dict, answers: dict, interpretation: dict | None, account_ids: set[str] = frozenset()) -> dict:
    """Onboarding answers → stated dimensions. A skipped question becomes 0.5 with confidence 0.2 (default)."""
    answers = dict(answers)
    if "depth" not in answers and answers.get("view") in VIEWS:  # first-version answers
        answers["depth"] = VIEWS[answers["view"]]
    answers.pop("tone", None)  # no tone answer: the wording follows literacy and loss sensitivity
    keys = {"depth": "depth", "literacy": "literacy", "time_budget": "time", "loss_sensitivity": "losses",
            "notification_tolerance": "contact"}
    for name, key in keys.items():
        choice = answers.get(key)
        if choice in ANSWER_VALUES[name]:
            profile["dimensions"][name] = score(ANSWER_VALUES[name][choice], ANSWER_CONFIDENCE[name], "stated")
        else:
            profile["dimensions"][name] = score(0.5, 0.2, "default")
    if answers.get("time") in ("low", "high"):  # Q3 nudges depth a little (spec §1)
        d = profile["dimensions"]["depth"]
        d["value"] = round(min(max(d["value"] + (0.05 if answers["time"] == "high" else -0.05), 0), 1), 3)
        if d["source"] == "stated":
            d["stated_value"] = d["value"]

    focus = [t for t in answers.get("focus") or [] if t in TOPICS]
    if interpretation:
        shift = {"simpler": -0.15, "more": 0.15}.get(interpretation.get("detail") or "", 0.0)
        if shift:
            d = profile["dimensions"]["depth"]
            d["value"] = round(min(max(d["value"] + shift, 0.05), 0.95), 3)
            d["stated_value"] = d["value"]
        focus += [t for t in interpretation.get("focus") or [] if t in TOPICS and t not in focus]

    if answers.get("contact") in RHYTHMS:
        profile["checkin"]["rhythm"] = answers["contact"]
    consent = bool(answers.get("consent"))
    profile["consent"]["behavioural_profiling"] = {"granted": consent, "at": now(), "text_version": CONSENT_TEXT_VERSION}
    goal = clean_goal(answers.get("goal"), set(account_ids)) if "goal" in focus else None
    profile.update({
        "onboarded": True, "answers": answers, "focus": focus[:4], "goal": goal,
        "note": (interpretation or {}).get("summary"), "updated": now(), "last_review": now(), "tone_set_by_user": False,
    })
    recompute(profile)
    log(profile, "you", f"You set up your TrustRoom: {mode_of(profile['detail'])} view, "
                        f"{', '.join(TOPICS[t].lower() for t in focus[:4]) or 'no special topics'}; learning from "
                        f"your usage is {'on' if consent else 'off'}.")
    return profile


def set_stated(profile: dict, name: str, value: float, reason: str) -> None:
    """The customer stated a value (settings, explicit feedback, accepted suggestion)."""
    s = profile["dimensions"][name]
    old = s["value"]
    s.update({"value": round(min(max(value, 0), 1), 3), "stated_value": round(min(max(value, 0), 1), 3),
              "source": "stated", "confidence": max(s["confidence"], 0.8), "updated_at": now()})
    before = mode_of(profile["detail"])
    recompute(profile)
    log(profile, "you", f"{reason} ({DIMENSION_LABELS[name].lower()}: {round(old * 100)} → {round(s['value'] * 100)}%"
                        + (f"; view {before} → {mode_of(profile['detail'])}" if before != mode_of(profile["detail"]) else "") + ").")


def reset_dimension(profile: dict, name: str) -> None:
    """Back to the customer's own answer: forget what was inferred."""
    s = profile["dimensions"][name]
    if s.get("stated_value") is not None:
        s.update({"value": s["stated_value"], "source": "stated"})
    s.update({"inferred_value": None, "evidence": [], "updated_at": now()})
    recompute(profile)
    log(profile, "you", f"You reset “{DIMENSION_LABELS[name]}” to your own answer.")


def carry_over(old: dict, fresh: dict) -> dict:
    """Answering the questions again changes the view, but keeps the history and the customer's memories."""
    for key, empty in (("log", []), ("memories", []), ("memory_edits", {}), ("memory_usage", {})):
        fresh[key] = old.get(key) or empty
    return fresh


def log(profile: dict, kind: str, text: str) -> None:
    profile["log"] = ([{"at": now(), "kind": kind, "text": text}] + profile.get("log", []))[:60]


def migrate(profile: dict) -> dict:
    """Profiles of the first version (detail/tone only) → dimensions."""
    if profile.get("schema_version") == SCHEMA_VERSION and "dimensions" in profile:
        return profile
    fresh = new_profile(profile["customer_id"])
    merged = {**fresh, **{k: v for k, v in profile.items() if k in fresh}}
    merged["schema_version"] = SCHEMA_VERSION
    if profile.get("onboarded"):
        merged["dimensions"]["depth"] = score(float(profile.get("detail", 0.5)), 0.6, "stated")
        merged["tone_set_by_user"] = True
    merged["detail"] = view_level(merged) if profile.get("onboarded") else 0.5
    return merged


# --- Storage, export, deletion --------------------------------------------------------------------------

def _path(customer_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "", customer_id)
    return DATA_DIR / "profiles" / f"{safe}.json"


def load(customer_id: str) -> dict:
    path = _path(customer_id)
    if path.exists():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return new_profile(customer_id)
        stored.setdefault("schema_version", 1)
        return migrate({**new_profile(customer_id), **stored})
    return new_profile(customer_id)


def save(profile: dict) -> None:
    path = _path(profile["customer_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    profile["updated"] = now()
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def delete(customer_id: str) -> bool:
    """Right to erasure: removes the profile file (memories, learning, log) completely."""
    path = _path(customer_id)
    if path.exists():
        path.unlink()
        return True
    return False


def export(profile: dict) -> dict:
    """Right of access / portability: everything we store about this customer, as JSON."""
    return {"exported_at": now(), "format": "trustroom-profile", "schema_version": SCHEMA_VERSION, "profile": profile}


def public(profile: dict) -> dict:
    """What the browser gets (everything except internal bookkeeping)."""
    keys = ("customer_id", "schema_version", "onboarded", "answers", "detail", "tone", "tone_set_by_user", "focus",
            "hidden", "added", "goal", "log", "note", "consent", "checkin", "ui", "allocation_target", "built_room")
    dims = {name: {k: v for k, v in s.items() if k != "evidence"} | {"label": DIMENSION_LABELS[name],
                                                                       "reasons": [e["signal"] for e in s.get("evidence", [])[-3:]]}
            for name, s in (profile.get("dimensions") or {}).items()}
    return {k: profile.get(k) for k in keys} | {"mode": mode_of(profile.get("detail", 0.5)), "dimensions": dims}
