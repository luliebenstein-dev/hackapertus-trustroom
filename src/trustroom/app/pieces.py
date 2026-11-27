"""The puzzle pieces: every building block the TrustRoom can show, described so they can be fitted together.

A piece has two halves:
- here, what the composer needs to know: what it is about, when it makes sense, how it leads to other pieces;
- in the browser, how it looks: its renderer, registered in web/js/pieces/ (see web/js/pieces/README.md).

The dashboard modules of `layout.py` are pieces too; their title, topics and data requirement come from there,
so both stay in step. To add a new piece, add a `Piece` to `EXTRA` below and register its renderer under the
same id. The composer only ever uses pieces that exist on both sides.

Leads are short, number-free sentences: they say why a piece follows in a composition, so they are always safe
to show, whatever the data. Numbers only ever come from the renderers, which read the computed facts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .layout import MODULES

# What a piece does in a composed page. The composer keeps the curated order of a piece's links and puts
# the bigger picture ("overview") and help ("help") at the end.
ROLES = ("cause", "detail", "plan", "action", "help", "overview")


@dataclass(frozen=True)
class Piece:
    title: str
    about: str  # one sentence: what the piece shows (for the composer and Apertus)
    lead: str  # one number-free sentence: why it follows in a composition
    role: str = "detail"
    topics: tuple[str, ...] = ()
    links: tuple[str, ...] = ()  # pieces it naturally leads to, most fitting first
    requires: Callable[[dict], bool] = field(default=lambda f: True)


# Composition knowledge for the dashboard modules (title, topics and requirement come from layout.MODULES).
_MODULE_PIECES: dict[str, dict] = {
    "status": dict(about="Overall status: the traffic light and a one-line summary of what matters.",
                   lead="First, how things stand overall.", role="overview",
                   links=("actions", "money_left", "upcoming", "support", "alert_box")),
    "dream": dict(about="The customer's own goal: progress, a savings plan from their spending, projection.",
                  lead="Your own goal, and the plan built from your spending.", role="plan",
                  links=("goal_pace", "spending", "shared_pot", "goal_milestones", "money_left", "cashflow", "goals")),
    "actions": dict(about="Open points that need attention, each with one button to act.",
                    lead="What needs doing, so nothing gets in the way.", role="action",
                    links=("money_left", "upcoming", "support", "alert_box")),
    "kpis": dict(about="Key figures: liquidity, spending this month, savings rate, financial assets.",
                 lead="The key figures behind it.", role="overview",
                 links=("cashflow", "spending", "networth")),
    "money_left": dict(about="Money left on the salary account until payday, after the scheduled bills.",
                       lead="What's left until payday, after your bills.", role="cause",
                       links=("upcoming", "spending", "actions", "support")),
    "upcoming": dict(about="Payments due in the next 30 days.",
                     lead="The payments coming up next.", role="detail",
                     links=("money_left", "actions")),
    "goals": dict(about="Savings goals set on the accounts and how far along they are.",
                  lead="Your savings goals on your accounts.", role="plan",
                  links=("dream", "cashflow", "spending", "shared_pot")),
    "mortgage": dict(about="Mortgage tranches, interest and when each one renews.",
                     lead="Your mortgage and when it renews.", role="detail",
                     links=("upcoming", "networth", "cashflow")),
    "spending": dict(about="Spending by category compared with the usual months.",
                     lead="Where your money goes, the place to find room.", role="cause",
                     links=("cashflow", "dream", "money_left")),
    "cashflow": dict(about="Money in and out per month.",
                     lead="Money in and out over the last months.", role="cause",
                     links=("spending", "networth", "goals")),
    "networth": dict(about="Financial assets over time by asset class.",
                     lead="How your assets developed.", role="overview",
                     links=("wealth_mix", "yearly", "performance", "allocation", "cashflow")),
    "performance": dict(about="Portfolio value compared with what was paid in.",
                        lead="How your portfolio performed.", role="detail",
                        links=("depot_split", "allocation", "networth", "yearly")),
    "allocation": dict(about="How the portfolio is spread across asset classes, currencies and regions.",
                       lead="How your portfolio is spread.", role="detail",
                       links=("performance", "networth")),
    "yearly": dict(about="Assets year by year, by asset class.",
                   lead="Your assets year by year.", role="overview",
                   links=("networth", "cashflow", "wealth_mix")),
    "support": dict(about="Free, confidential budget and debt counselling in Switzerland.",
                    lead="Free, confidential help if you want it.", role="help",
                    links=("money_left", "actions")),
    "fees": dict(about="Bank and trading fees per year, from the bookings and trades.",
                 lead="What your banking and investing cost in fees.", role="detail",
                 links=("performance", "spending", "cashflow")),
}

# New pieces that are not dashboard modules go here, e.g.
#   "trip_budget": Piece("Trip budget", about="…", lead="…", role="plan", topics=("goal",),
#                        links=("dream", "spending"), requires=lambda f: bool(f.get("dream"))),
EXTRA: dict[str, Piece] = {
    # From the TrustRoom design system (renderers in web/js/pieces/). Simple view: the alert box.
    "alert_box": Piece("The one thing to do",
                       about="The single most important open point as a big card with one button to act.",
                       lead="The one thing that needs you first.", role="action", topics=("month",),
                       links=("money_left", "upcoming", "support", "actions"),
                       requires=lambda f: any(a["severity"] in ("urgent", "attention", "info") for a in f["alerts"])),
    # The customer's own goal (car, trip, home): pace, milestones, and a warning when the pot is shared.
    "goal_pace": Piece("Pace to your goal",
                       about="Today's savings pace, the plan and the customer's own date side by side, each with its month.",
                       lead="When you get there: today's pace, the plan and your date.", role="plan", topics=("goal",),
                       links=("dream", "goal_milestones", "spending"),
                       requires=lambda f: bool(f.get("dream")) and f["dream"].get("remaining", 0) > 0),
    "goal_milestones": Piece("Milestones",
                             about="The goal in four steps (25, 50, 75, 100 percent) and the month the plan reaches each.",
                             lead="Your goal in steps, so progress is easy to see.", role="detail", topics=("goal",),
                             links=("goal_pace", "dream"),
                             requires=lambda f: bool(f.get("dream")) and bool(f["dream"].get("milestones"))),
    "shared_pot": Piece("One account, two jobs",
                        about="The goal is saved on an account that also holds another savings goal, such as the emergency fund.",
                        lead="Worth knowing: this money also has another job.", role="cause", topics=("goal", "cushion"),
                        links=("goals", "dream"),
                        requires=lambda f: bool(f.get("dream")) and bool(f["dream"].get("shared_with"))),
    # Detailed view: where the depot value comes from, and today's mix of assets.
    "depot_split": Piece("Your money vs. the market",
                         about="The depot value split into the value at the start, the customer's own buys and the market's part.",
                         lead="How much of it is your own money, and how much the market added.", role="detail",
                         topics=("invest",), links=("performance", "allocation", "wealth_mix"),
                         requires=lambda f: f["flags"]["has_portfolio"] and len(f["portfolio"].get("series") or []) >= 2),
    "wealth_mix": Piece("Your wealth mix",
                        about="Today's share of each asset class and how much each changed since the first year end.",
                        lead="How your wealth is split today, and what changed.", role="overview",
                        topics=("invest", "goal"), links=("yearly", "networth", "depot_split"),
                        requires=lambda f: len(f.get("yearly") or []) >= 2),
}


def _build() -> dict[str, Piece]:
    missing = set(MODULES) - set(_MODULE_PIECES)
    if missing:
        raise RuntimeError(f"Modules without piece description: {sorted(missing)}")
    pieces = {
        module_id: Piece(title=MODULES[module_id].title, topics=MODULES[module_id].topics,
                         requires=MODULES[module_id].requires, **_MODULE_PIECES[module_id])
        for module_id in MODULES
    }
    clash = set(pieces) & set(EXTRA)
    if clash:
        raise RuntimeError(f"Piece ids used twice: {sorted(clash)}")
    pieces.update(EXTRA)
    for piece_id, piece in pieces.items():
        if piece.role not in ROLES:
            raise RuntimeError(f"Piece {piece_id}: unknown role {piece.role!r}")
        unknown = set(piece.links) - set(pieces)
        if unknown:
            raise RuntimeError(f"Piece {piece_id} links to unknown pieces: {sorted(unknown)}")
    return pieces


PIECES: dict[str, Piece] = _build()


def available(facts: dict, client_pieces: list[str] | None = None) -> list[str]:
    """Pieces that have data for this customer (and, if given, a renderer in the browser)."""
    out = []
    for piece_id, piece in PIECES.items():
        if client_pieces is not None and piece_id not in client_pieces:
            continue
        try:
            if piece.requires(facts):
                out.append(piece_id)
        except (KeyError, TypeError, AttributeError):
            continue  # a piece whose data is missing is simply not offered
    return out
