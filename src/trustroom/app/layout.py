"""Turns profile + facts into the customer's personal layout: which modules, in which order and form.

The same building blocks serve everyone; what changes is the selection, the order and the variant
(simple / balanced / detailed). The order follows the customer's stated topics first and, over time,
what they actually use (`engagement`, see adapt.py). Every module carries a human-readable reason.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .profile import TOPICS, mode_of, tone_of


@dataclass(frozen=True)
class Module:
    title: str
    topics: tuple[str, ...] = ()
    base: float = 20
    min_detail: float = 0.0
    max_detail: float = 1.0
    requires: Callable[[dict], bool] = field(default=lambda f: True)
    data_reason: str | None = None


MODULES: dict[str, Module] = {
    "status": Module("How you're doing", base=100),
    "dream": Module("Your goal", ("goal",), base=70, requires=lambda f: bool(f.get("dream")),
                    data_reason="Your own goal"),
    "actions": Module("What needs attention", base=60,
                      requires=lambda f: any(a["severity"] in ("urgent", "attention", "info") for a in f["alerts"])),
    "kpis": Module("Key figures", base=48, min_detail=0.35),
    "money_left": Module("Until payday", ("month",), base=40, requires=lambda f: f["flags"]["has_salary"],
                         data_reason="Based on your salary and scheduled payments"),
    "upcoming": Module("Upcoming payments", ("month",), base=30, requires=lambda f: bool(f["upcoming_30"])),
    "goals": Module("Savings goals", ("cushion", "goal"), base=26, requires=lambda f: f["flags"]["has_goals"],
                    data_reason="Your accounts have savings goals"),
    "mortgage": Module("Mortgage", ("mortgage",), base=24, requires=lambda f: f["flags"]["has_loans"],
                       data_reason="You have a mortgage"),
    "spending": Module("Where your money goes", ("spending",), base=28),
    "cashflow": Module("Money in and out", ("spending", "month", "cushion"), base=22, min_detail=0.35),
    "networth": Module("Your assets over time", ("invest", "goal", "cushion"), base=20, min_detail=0.35),
    "performance": Module("Portfolio performance", ("invest",), base=19, min_detail=0.35,
                          requires=lambda f: f["flags"]["has_portfolio"], data_reason="You have a portfolio"),
    "allocation": Module("Portfolio allocation", ("invest",), base=17, min_detail=0.6,
                         requires=lambda f: f["flags"]["has_portfolio"], data_reason="You have a portfolio"),
    "yearly": Module("Year by year", ("invest", "goal"), base=18, min_detail=0.6,
                     requires=lambda f: len(f["yearly"]) > 1),
    "support": Module("Free help nearby", ("month",), base=14, max_detail=0.7,
                      requires=lambda f: f["flags"]["tight_budget"],
                      data_reason="Shown because money is tight at times"),
    "fees": Module("Fees", ("invest", "spending"), base=12, min_detail=0.6,
                   requires=lambda f: any(x["total"] > 0 for x in f.get("fees") or []),
                   data_reason="Bank and trading fees from your bookings"),
}
# Safety floor (spec §5): these are never hidden, and a hidden module comes back while it has an open alert.
ALWAYS_VISIBLE = {"status", "actions"}

VISIBLE = {"simple": 4, "balanced": 12, "detailed": 99}
WIDE = {"detailed": {"cashflow", "networth", "yearly", "performance", "spending", "allocation", "dream"},
        "balanced": {"cashflow", "networth", "dream"}, "simple": {"dream"}}

# Sections keep each page short: a slim status bar on top, then one section at a time.
SECTION = {"actions": "overview", "kpis": "overview", "money_left": "overview", "upcoming": "overview",
           "goals": "overview", "support": "overview", "dream": "goal", "spending": "spending",
           "cashflow": "spending", "networth": "wealth", "yearly": "wealth", "performance": "wealth",
           "allocation": "wealth", "mortgage": "wealth", "fees": "spending"}
SECTION_LABEL = {"overview": "Overview", "goal": "My goal", "spending": "Spending", "wealth": "Wealth"}
# The detailed view is for people who read charts: assets and cash flow open the overview, full width.
OVERVIEW_CHARTS = {"detailed": {"networth": 12, "cashflow": 12}}
# Width on a 12-column grid, per view. Rows are planned so cards fill them without gaps.
SIZE = {
    "balanced": {"actions": 6, "kpis": 6, "money_left": 6, "upcoming": 6, "goals": 6, "support": 6, "dream": 12,
                 "spending": 6, "cashflow": 6, "networth": 12, "yearly": 6, "performance": 6, "allocation": 6,
                 "mortgage": 12, "fees": 6},
    "detailed": {"actions": 4, "kpis": 4, "money_left": 4, "upcoming": 6, "goals": 6, "support": 6, "dream": 12,
                 "spending": 12, "cashflow": 8, "fees": 4, "networth": 8, "allocation": 4, "performance": 6,
                 "yearly": 6, "mortgage": 12},
    "simple": {},
}


def engagement_norm(profile: dict, module_id: str) -> float:
    score = (profile.get("engagement") or {}).get(module_id, {}).get("score", 0.0)
    return score / (score + 3.0)


def build_layout(profile: dict, facts: dict) -> dict:
    detail = profile.get("detail", 0.5)
    mode = mode_of(detail)
    focus = set(profile.get("focus") or [])
    open_alerts = [a for a in facts["alerts"] if a["severity"] in ("urgent", "attention")]
    protected = ALWAYS_VISIBLE | {a.get("module") for a in open_alerts}
    hidden = set(profile.get("hidden") or []) - protected  # critical information can't be adapted away
    # Usage only reorders with consent and an unlocked view.
    learns = bool((profile.get("consent") or {}).get("behavioural_profiling", {}).get("granted"))         and not (profile.get("ui") or {}).get("view_locked")

    candidates, unavailable = [], []
    for module_id, m in MODULES.items():
        if not m.requires(facts):
            continue
        if not (m.min_detail <= detail <= m.max_detail) and module_id not in (profile.get("added") or []):
            unavailable.append(module_id)
            continue
        candidates.append(module_id)

    def score(module_id: str, with_learning: bool = True) -> float:
        m = MODULES[module_id]
        if module_id == "status":
            return 1000.0  # always first
        s = m.base + (25 if focus & set(m.topics) else 0)
        if module_id == "actions" and facts["status"] == "urgent":
            s += 50
        if with_learning and learns:
            s += 40 * engagement_norm(profile, module_id)
        return s

    ordered = sorted(candidates, key=lambda i: -score(i))
    baseline = sorted(candidates, key=lambda i: -score(i, with_learning=False))

    modules = []
    for rank, module_id in enumerate(ordered):
        m = MODULES[module_id]
        moved_up = baseline.index(module_id) - rank
        learned = engagement_norm(profile, module_id) if learns else 0.0
        if module_id == "status":
            reason = None
        elif module_id in protected - ALWAYS_VISIBLE and module_id in set(profile.get("hidden") or []):
            reason = "Shown again: something here needs your attention"
        elif moved_up >= 2 and learned > 0.3:
            reason = "Moved up: you look at this often"
        elif focus & set(m.topics):
            topic = next(t for t in m.topics if t in focus)
            reason = f"You said: {TOPICS[topic].lower()}"
        elif learned > 0.4:
            reason = "You look at this often"
        else:
            reason = m.data_reason
        title = facts["dream"]["name"] if module_id == "dream" else m.title
        modules.append({"id": module_id, "title": title, "reason": reason,
                        "wide": module_id in WIDE[mode], "learned": round(learned, 2),
                        "section": "overview" if module_id in OVERVIEW_CHARTS.get(mode, {}) else SECTION.get(module_id, "top"),
                        "size": OVERVIEW_CHARTS.get(mode, {}).get(module_id) or SIZE[mode].get(module_id, 12),
                        "protected": module_id in protected})

    visible = [x for x in modules if x["id"] not in hidden]
    added = set(profile.get("added") or [])
    shown = visible[:VISIBLE[mode]] + [x for x in visible[VISIBLE[mode]:] if x["id"] in added]
    more = [x for x in visible if x not in shown]
    # When money is tight, free counselling is always within reach (not hidden behind "more").
    support = next((x for x in more if x["id"] == "support"), None)
    if support:
        more.remove(support)
        shown.append(support)
    # Section tabs: Overview first, the others ordered by their best module (topics and usage).
    sections = []
    for module in shown:
        sec = module["section"]
        if sec != "top" and sec not in [x["id"] for x in sections]:
            label = facts["dream"]["name"] if sec == "goal" and facts.get("dream") else SECTION_LABEL[sec]
            sections.append({"id": sec, "label": label})
    sections.sort(key=lambda x: x["id"] != "overview")
    return {
        "mode": mode, "detail": detail, "tone": tone_of(profile),
        "modules": shown, "more": more, "sections": sections,
        "hidden": [{"id": i, "title": MODULES[i].title} for i in MODULES if i in hidden and i in candidates],
        "unavailable": [{"id": i, "title": MODULES[i].title} for i in unavailable],
    }
