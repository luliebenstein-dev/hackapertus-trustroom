"""Long-term adaptation (spec §5): learn from how the customer uses their TrustRoom, slowly and visibly.

- Only with consent: without "behavioural_profiling" consent, usage signals are dropped. Explicit actions
  (hide, show again, "too much / too little") always work, because the customer states them.
- Signals become evidence per dimension (depth, time_budget, literacy) that fades with a half-life of 21 days.
- Changes are slow and bounded: a small step per evaluation, at most MAX_DRIFT per dimension per 30 days.
- Inferred values never overwrite a stated one. If they disagree by more than ASK_GAP for ASK_SESSIONS
  sessions over ASK_DAYS days, the TrustRoom asks ("You often open the details. Show more by default?").
  A "no" starts a cooldown and makes the next question less likely.
- Locks: a locked dimension or a locked view is never changed automatically.
- Quiet, reversible changes (module order) follow usage; critical information is protected by layout.py.

ADAPT_FAST=true (demo) shortens the time spans so the behaviour can be shown live.
"""

from __future__ import annotations

import math
import os
from datetime import datetime, timezone

from .layout import MODULES, build_layout, engagement_norm
from .profile import DIMENSION_LABELS, TOPICS, log, mode_of, now, recompute, set_stated, view_level

FAST = os.getenv("ADAPT_FAST", "false").lower() == "true"

HALF_LIFE_DAYS = 21
ETA = 0.5 if FAST else 0.05                   # learning rate per evaluation
MAX_DRIFT = 1.0 if FAST else 0.15             # max total change per dimension per 30 days
ASK_GAP = 0.25                                # inferred vs. stated gap that triggers a question
ASK_SESSIONS = 1 if FAST else 3
ASK_DAYS = 0 if FAST else 7
COOLDOWN_DAYS = 0.002 if FAST else 30         # after a "no" (FAST: about 3 minutes)
EVAL_EVERY_SECONDS = 0 if FAST else 86400     # evaluate at most daily
REVIEW_DAYS = 180                             # "Does this still fit?"
HIDDEN_REVIEW_DAYS = 90                       # "What you're not seeing"
SESSION_GAP_SECONDS = 60
NORM = 3.0
INFERABLE = ("depth", "time_budget", "literacy")

# Signal → evidence per dimension (spec §5).
SIGNALS = {
    "expand": {"depth": 0.6, "literacy": 0.2},
    "trace": {"depth": 0.8},
    "toggle": {"depth": 0.5, "time_budget": 0.3},
    "add": {"depth": 0.7},
    "compose": {"depth": 0.6},   # opened the page the puzzle pieces make around a click
}
MODULE_WEIGHTS = {"expand": 1.0, "trace": 1.5, "pin": 2.0, "toggle": 0.5, "add": 1.5, "compose": 1.0}


def _age_days(iso: str | None) -> float:
    if not iso:
        return 0.0
    return max((datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds() / 86400, 0.0)


def consented(profile: dict) -> bool:
    return bool((profile.get("consent") or {}).get("behavioural_profiling", {}).get("granted"))


def _evidence(profile: dict, name: str, signal: str, delta: float) -> None:
    s = profile["dimensions"][name]
    s.setdefault("evidence", []).append({"signal": signal, "delta": round(delta, 3), "at": now()})
    s["evidence"] = s["evidence"][-20:]


def _bump_module(profile: dict, module_id: str, weight: float) -> None:
    if module_id not in MODULES or weight <= 0:
        return
    entry = profile.setdefault("engagement", {}).setdefault(module_id, {"score": 0.0, "updated": None})
    decay = 0.5 ** (_age_days(entry["updated"]) / HALF_LIFE_DAYS)
    entry["score"] = round(entry["score"] * decay + weight, 3)
    entry["updated"] = entry["last_engaged"] = now()


def apply_events(profile: dict, events: list[dict]) -> None:
    learning = consented(profile)
    for e in events[:200]:
        kind, module_id = e.get("kind"), e.get("module")
        title = MODULES[module_id].title if module_id in MODULES else module_id
        # Explicit actions: always honoured.
        if kind == "hide" and module_id in MODULES and module_id not in ("status", "actions"):
            if module_id not in profile["hidden"]:
                profile["hidden"].append(module_id)
                log(profile, "you", f"You hid “{title}”.")
            continue
        if kind == "unhide" and module_id in MODULES:
            profile["hidden"] = [m for m in profile["hidden"] if m != module_id]
            log(profile, "you", f"You brought back “{title}”.")
            continue
        if not learning:
            continue
        # Learning signals: only with consent.
        if kind == "session":
            _start_session(profile, [m for m in e.get("visible") or [] if m in MODULES])
        elif kind == "view":
            ms = float(e.get("ms") or 0)
            _bump_module(profile, module_id, min(ms / 8000, 1.0) * 0.6)
            delta = max(min((ms - 15000) / 45000, 1.0), -1.0) * 0.2
            if abs(delta) > 0.02:
                _evidence(profile, "time_budget", f"time on “{title}”", delta)
        elif kind in SIGNALS:
            _bump_module(profile, module_id, MODULE_WEIGHTS.get(kind, 0))
            for name, w in SIGNALS[kind].items():
                _evidence(profile, name, f"{kind} on “{title}”", w)
        elif kind == "pin":
            _bump_module(profile, module_id, MODULE_WEIGHTS["pin"])
    if learning:
        evaluate(profile)


def _start_session(profile: dict, visible: list[str]) -> None:
    """At the start of a session, look back: which modules were shown last time but not used?"""
    last_start = profile.get("last_session")
    if last_start and _age_days(last_start) * 86400 < SESSION_GAP_SECONDS:
        return  # a reload, not a new session
    ignored = profile.setdefault("ignored", {})
    for module_id in profile.get("last_visible") or []:
        engaged = (profile.get("engagement") or {}).get(module_id, {}).get("last_engaged")
        if engaged and last_start and engaged >= last_start:
            ignored[module_id] = 0
        else:
            ignored[module_id] = ignored.get(module_id, 0) + 1
            if MODULES[module_id].min_detail >= 0.35:  # an unused detailed module says "less depth"
                _evidence(profile, "depth", f"didn't use “{MODULES[module_id].title}”", -0.3)
    profile["last_session"] = now()
    profile["last_visible"] = visible
    profile["counters"]["sessions"] = profile["counters"].get("sessions", 0) + 1
    # Persistence of a stated-vs-inferred gap is counted per session.
    for name in INFERABLE:
        s = profile["dimensions"][name]
        gap = abs((s.get("inferred_value") or s["value"]) - s["value"]) if s["source"] == "stated" else 0
        if gap > ASK_GAP + profile.get("ask_gap_bonus", {}).get(name, 0):
            s["gap_sessions"] = s.get("gap_sessions", 0) + 1
            s.setdefault("gap_since", now())
        else:
            s["gap_sessions"], s["gap_since"] = 0, None


def evaluate(profile: dict) -> None:
    """Turn evidence into (bounded) inferred values. Stated values are left alone."""
    if profile.get("last_eval") and _age_days(profile["last_eval"]) * 86400 < EVAL_EVERY_SECONDS:
        return
    profile["last_eval"] = now()
    locked_view = (profile.get("ui") or {}).get("view_locked")
    for name in INFERABLE:
        s = profile["dimensions"][name]
        if s.get("locked") or locked_view or not s.get("evidence"):
            continue
        signal = sum(e["delta"] * 0.5 ** (_age_days(e["at"]) / HALF_LIFE_DAYS) for e in s["evidence"])
        target = 0.5 + 0.5 * math.tanh(signal / NORM)
        base = s["inferred_value"] if s.get("inferred_value") is not None else s["value"]
        drift = [d for d in s.get("drift", []) if _age_days(d["at"]) <= 30]
        budget = MAX_DRIFT - sum(abs(d["step"]) for d in drift)
        step = max(min(ETA * (target - base), budget), -budget) if budget > 0 else 0.0
        if abs(step) < 0.001:
            continue
        s["inferred_value"] = round(min(max(base + step, 0), 1), 3)
        s["drift"] = (drift + [{"at": now(), "step": round(step, 4)}])[-30:]
        s["confidence"] = round(min(0.95, s["confidence"] + 0.02), 2)
        if s["source"] != "stated":  # never stated → the inferred value may be used directly
            before = mode_of(profile["detail"])
            s.update({"value": s["inferred_value"], "source": "inferred", "updated_at": now()})
            recompute(profile)
            if before != mode_of(profile["detail"]):
                log(profile, "learned", f"Your view changed from {before} to {mode_of(profile['detail'])}, "
                                        f"based on how you use your TrustRoom.")


def _without_wealth_tab(layout: dict, profile: dict) -> None:
    """The balanced room has no Wealth tab: everyday money and the goal matter here, asset charts are for the
    detailed view. Its charts wait under "more" (addable); one the customer added, or one with an open alert, moves to
    the overview instead, so nothing important disappears."""
    added = set(profile.get("added") or [])
    keep = []
    for m in layout["modules"]:
        if m["section"] != "wealth":
            keep.append(m)
        elif m["protected"] or m["id"] in added:
            keep.append({**m, "section": "overview"})
        else:
            layout["more"].append(m)
    layout["modules"] = keep
    layout["sections"] = [x for x in layout["sections"] if x["id"] != "wealth"]


def suggestions(profile: dict) -> list[dict]:
    if (profile.get("ui") or {}).get("view_locked"):
        return []
    dismissed = set(profile.get("dismissed") or [])
    cooldowns = profile.get("cooldowns") or {}
    out = []

    def cooling(sid: str) -> bool:
        return sid in cooldowns and _age_days(cooldowns[sid]) < COOLDOWN_DAYS

    if consented(profile):
        for name in INFERABLE:
            s = profile["dimensions"][name]
            if s["source"] != "stated" or s.get("locked") or s.get("inferred_value") is None:
                continue
            gap = s["inferred_value"] - s["value"]
            persisted = s.get("gap_sessions", 0) >= ASK_SESSIONS and _age_days(s.get("gap_since")) >= ASK_DAYS
            sid = f"dim-{name}"
            if abs(gap) > ASK_GAP + profile.get("ask_gap_bonus", {}).get(name, 0) and persisted and not cooling(sid):
                more = gap > 0
                text = {
                    "depth": ("You often open the details. Shall I show a bit more by default?" if more
                              else "You rarely use the details. Shall I keep things simpler?"),
                    "time_budget": ("You take your time here. Shall I show more at once?" if more
                                    else "You usually drop in briefly. Shall I keep it shorter?"),
                    "literacy": ("You dig into the numbers. Shall I use the proper financial terms?" if more
                                 else "Shall I use plainer words?"),
                }[name]
                out.append({"id": sid, "dimension": name, "to": s["inferred_value"], "text": text,
                            "accept": "Yes, please", "decline": "No, keep it"})

        ignored = [m for m, n in (profile.get("ignored") or {}).items()
                   if n >= 3 and m not in profile["hidden"] and m not in ("status", "actions")]
        if ignored and "hide-unused" not in dismissed and not cooling("hide-unused"):
            names = ", ".join(f"“{MODULES[m].title}”" for m in ignored[:3])
            out.append({"id": "hide-unused", "modules": ignored, "text": f"You haven't looked at {names} for a while. "
                        f"Hide {'it' if len(ignored) == 1 else 'them'} for a calmer view?", "accept": "Hide", "decline": "Keep"})

        focus = set(profile.get("focus") or [])
        for module_id, m in MODULES.items():
            topic = next((t for t in m.topics if t not in focus), None)
            if topic and not (focus & set(m.topics)) and engagement_norm(profile, module_id) > 0.5 \
                    and f"topic-{topic}" not in dismissed:
                out.append({"id": f"topic-{topic}", "topic": topic, "text": f"You often check “{m.title}”. Add “{TOPICS[topic]}” "
                            "to your topics, so related things show up first?", "accept": "Add topic", "decline": "No thanks"})
                break

    # No filter bubble: periodic reviews (with or without consent).
    if profile.get("hidden") and _age_days(profile.get("last_hidden_review") or profile.get("created")) >= HIDDEN_REVIEW_DAYS:
        out.append({"id": "review-hidden", "text": f"You've hidden {len(profile['hidden'])} part(s) of your TrustRoom. "
                    "Want to see what's there now?", "accept": "Show them again", "decline": "Keep hidden"})
    if profile.get("onboarded") and _age_days(profile.get("last_review") or profile.get("created")) >= REVIEW_DAYS:
        out.append({"id": "review", "text": "It's been a while. Does your TrustRoom still fit? Three quick questions.",
                    "accept": "Answer", "decline": "Later"})
    return out[:2]


def resolve(profile: dict, suggestion_id: str, accept: bool) -> None:
    current = {s["id"]: s for s in suggestions(profile)}
    s = current.get(suggestion_id)
    if not s:
        return
    if not accept:
        profile.setdefault("cooldowns", {})[suggestion_id] = now()
        if suggestion_id.startswith("dim-"):  # ask less often next time
            bonus = profile.setdefault("ask_gap_bonus", {})
            bonus[s["dimension"]] = round(bonus.get(s["dimension"], 0) + 0.1, 2)
        elif suggestion_id in ("review", "review-hidden"):
            profile["last_review" if suggestion_id == "review" else "last_hidden_review"] = now()
        else:
            profile.setdefault("dismissed", []).append(suggestion_id)
        return
    if suggestion_id.startswith("dim-"):
        set_stated(profile, s["dimension"], s["to"], f"You agreed to a suggestion: {DIMENSION_LABELS[s['dimension']].lower()}")
        profile["dimensions"][s["dimension"]].update({"gap_sessions": 0, "gap_since": None})
        profile["log"][0]["kind"] = "learned"
    elif suggestion_id == "hide-unused":
        profile["hidden"] += [m for m in s["modules"] if m not in profile["hidden"]]
        log(profile, "learned", "Hid " + ", ".join(MODULES[m].title for m in s["modules"]) + " because you didn't use them (you agreed).")
    elif suggestion_id.startswith("topic-"):
        profile["focus"].append(s["topic"])
        log(profile, "learned", f"Added the topic “{TOPICS[s['topic']]}” because you use it often (you agreed).")
    elif suggestion_id == "review-hidden":
        profile["hidden"] = []
        profile["last_hidden_review"] = now()
        log(profile, "you", "You brought back everything you had hidden.")
    elif suggestion_id == "review":
        profile["last_review"] = now()  # the browser opens the questions


def feedback(profile: dict, direction: str) -> None:
    """Explicit "too much" / "too little": the strongest signal, stated by the customer, applied at once."""
    s = profile["dimensions"]["depth"]
    if s.get("locked"):
        return
    # Move the view one visible step (simple → balanced → detailed), via the depth dimension.
    level = view_level(profile)
    rest = level - 0.6 * s["value"]
    if direction == "more":
        target_level = 0.35 if level < 0.33 else 0.68 if level < 0.66 else None
    else:
        target_level = 0.64 if level >= 0.66 else 0.31 if level >= 0.33 else None
    reason = "You said: " + ("show me more" if direction == "more" else "that's too much")
    new = (target_level - rest) / 0.6 if target_level is not None else s["value"] + (0.2 if direction == "more" else -0.2)
    set_stated(profile, "depth", new, reason)
    # Depth alone may not reach the next step (e.g. little time stated); then the time budget follows the wish.
    if target_level is not None and (view_level(profile) < target_level if direction == "more" else view_level(profile) > target_level):
        t = profile["dimensions"]["time_budget"]
        if not t.get("locked"):
            needed = (target_level - 0.6 * profile["dimensions"]["depth"]["value"]
                      - 0.15 * profile["dimensions"]["literacy"]["value"]) / 0.25
            set_stated(profile, "time_budget", needed, reason)


def room_layout(profile: dict, facts: dict) -> dict:
    layout = build_layout(profile, facts)
    if layout["mode"] == "balanced":
        _without_wealth_tab(layout, profile)
    layout["suggestions"] = suggestions(profile)
    return layout
