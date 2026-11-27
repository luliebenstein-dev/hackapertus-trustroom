"""Long-term adaptation: learn from how the customer uses their TrustRoom.

Two kinds of change, both visible to the customer:
- Quiet ones the customer can always undo: modules they use move up (with the reason "you look at this often").
- Bigger ones only as a suggestion they accept or decline: more or less detail, hiding unused modules,
  adding a topic. The customer stays in control; the TrustRoom never switches its whole look by itself.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .layout import MODULES, build_layout, engagement_norm
from .profile import TOPICS, log, mode_of, now, tone_of

HALF_LIFE_DAYS = 21
WEIGHTS = {"expand": 1.0, "trace": 1.5, "pin": 2.0, "toggle": 0.5, "add": 1.5, "compose": 1.0}
DETAIL_REQUESTS_FOR_SUGGESTION = 3
IGNORED_SESSIONS_FOR_SUGGESTION = 3


def _age_days(iso: str | None) -> float:
    if not iso:
        return 0.0
    then = datetime.fromisoformat(iso)
    return max((datetime.now(timezone.utc) - then).total_seconds() / 86400, 0.0)


def _bump(profile: dict, module_id: str, weight: float) -> None:
    if module_id not in MODULES or weight <= 0:
        return
    entry = profile.setdefault("engagement", {}).setdefault(module_id, {"score": 0.0, "updated": None})
    decay = 0.5 ** (_age_days(entry["updated"]) / HALF_LIFE_DAYS)
    entry["score"] = round(entry["score"] * decay + weight, 3)
    entry["updated"] = now()
    entry["last_engaged"] = now()


def apply_events(profile: dict, events: list[dict]) -> None:
    counters = profile.setdefault("counters", {"detail_requests": 0, "sessions": 0})
    for e in events[:200]:
        kind, module_id = e.get("kind"), e.get("module")
        if kind == "session":
            _start_session(profile, [m for m in e.get("visible") or [] if m in MODULES])
        elif kind == "view":
            _bump(profile, module_id, min(float(e.get("ms") or 0) / 8000, 1.0) * 0.6)
        elif kind in WEIGHTS:
            _bump(profile, module_id, WEIGHTS[kind])
            if e.get("detail") or kind == "add":
                counters["detail_requests"] = counters.get("detail_requests", 0) + 1
        elif kind == "hide" and module_id in MODULES:
            if module_id not in profile["hidden"]:
                profile["hidden"].append(module_id)
                log(profile, "you", f"You hid “{MODULES[module_id].title}”.")
        elif kind == "unhide" and module_id in MODULES:
            profile["hidden"] = [m for m in profile["hidden"] if m != module_id]
            log(profile, "you", f"You brought back “{MODULES[module_id].title}”.")


def _start_session(profile: dict, visible: list[str]) -> None:
    """At the start of a session, look back: which modules were shown last time but not used?"""
    last_start = profile.get("last_session")
    if last_start and _age_days(last_start) * 86400 < 60:
        return  # a reload, not a new session
    ignored = profile.setdefault("ignored", {})
    for module_id in profile.get("last_visible") or []:
        engaged = (profile.get("engagement") or {}).get(module_id, {}).get("last_engaged")
        ignored[module_id] = 0 if engaged and last_start and engaged >= last_start else ignored.get(module_id, 0) + 1
    profile["last_session"] = now()
    profile["last_visible"] = visible
    profile["counters"]["sessions"] = profile["counters"].get("sessions", 0) + 1


def suggestions(profile: dict) -> list[dict]:
    mode = mode_of(profile.get("detail", 0.5))
    dismissed = set(profile.get("dismissed") or [])
    out = []

    if mode != "detailed" and profile["counters"].get("detail_requests", 0) >= DETAIL_REQUESTS_FOR_SUGGESTION \
            and "more-detail" not in dismissed:
        out.append({"id": "more-detail",
                    "text": "You've opened the details a few times. Shall I show a bit more by default?",
                    "accept": "Yes, show more", "decline": "No, keep it simple"})

    ignored = [m for m, n in (profile.get("ignored") or {}).items()
               if n >= IGNORED_SESSIONS_FOR_SUGGESTION and m not in profile["hidden"] and m != "status"]
    if ignored and "hide-unused" not in dismissed:
        names = ", ".join(f"“{MODULES[m].title}”" for m in ignored[:3])
        out.append({"id": "hide-unused", "modules": ignored,
                    "text": f"You haven't looked at {names} for a while. Hide {'it' if len(ignored) == 1 else 'them'} "
                            "for a calmer view?", "accept": "Hide", "decline": "Keep"})

    focus = set(profile.get("focus") or [])
    for module_id, m in MODULES.items():
        topic = next((t for t in m.topics if t not in focus), None)
        if topic and not (focus & set(m.topics)) and engagement_norm(profile, module_id) > 0.5 \
                and f"topic-{topic}" not in dismissed:
            out.append({"id": f"topic-{topic}", "topic": topic,
                        "text": f"You often check “{m.title}”. Add “{TOPICS[topic]}” to your topics, "
                                "so related things show up first?", "accept": "Add topic", "decline": "No thanks"})
            break
    return out[:2]


def resolve(profile: dict, suggestion_id: str, accept: bool) -> None:
    current = {s["id"]: s for s in suggestions(profile)}
    s = current.get(suggestion_id)
    if not (s and accept):
        profile.setdefault("dismissed", []).append(suggestion_id)
        return
    if suggestion_id == "more-detail":
        before = mode_of(profile["detail"])
        profile["detail"] = min(profile["detail"] + 0.35, 0.95)
        profile["tone"] = tone_of(profile)
        profile["counters"]["detail_requests"] = 0
        log(profile, "learned", f"Switched from {before} to {mode_of(profile['detail'])} view, "
                                "because you often opened the details (you agreed).")
    elif suggestion_id == "hide-unused":
        profile["hidden"] += [m for m in s["modules"] if m not in profile["hidden"]]
        log(profile, "learned", "Hid " + ", ".join(MODULES[m].title for m in s["modules"])
            + " because you didn't use them (you agreed).")
    elif suggestion_id.startswith("topic-"):
        profile["focus"].append(s["topic"])
        log(profile, "learned", f"Added the topic “{TOPICS[s['topic']]}” because you use it often (you agreed).")


def room_layout(profile: dict, facts: dict) -> dict:
    layout = build_layout(profile, facts)
    layout["suggestions"] = suggestions(profile)
    return layout
