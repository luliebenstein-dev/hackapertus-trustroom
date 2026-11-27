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

# How complex a piece is. Customers get pieces up to one level above their view; advanced and expert pieces only
# in the detailed view. Dashboard modules adapt to every view and count as "simple".
LEVELS = ("simple", "balanced", "detailed", "advanced", "expert")
MAX_LEVEL = {"simple": "balanced", "balanced": "detailed", "detailed": "expert"}


@dataclass(frozen=True)
class Piece:
    title: str
    about: str  # one sentence: what the piece shows (for the composer and Apertus)
    lead: str  # one number-free sentence: why it follows in a composition
    role: str = "detail"
    topics: tuple[str, ...] = ()
    links: tuple[str, ...] = ()  # pieces it naturally leads to, most fitting first
    requires: Callable[[dict], bool] = field(default=lambda f: True)
    level: str = "simple"


# Composition knowledge for the dashboard modules (title, topics and requirement come from layout.MODULES).
_MODULE_PIECES: dict[str, dict] = {
    "status": dict(about="Overall status: the traffic light and a one-line summary of what matters.",
                   lead="First, how things stand overall.", role="overview",
                   links=("actions", "money_left", "upcoming", "support", "alert_box", "traffic_light")),
    "dream": dict(about="The customer's own goal: progress, a savings plan from their spending, projection.",
                  lead="Your own goal, and the plan built from your spending.", role="plan",
                  links=("goal_pace", "spending", "shared_pot", "goal_milestones", "money_left", "cashflow", "goals", "goal_ring")),
    "actions": dict(about="Open points that need attention, each with one button to act.",
                    lead="What needs doing, so nothing gets in the way.", role="action",
                    links=("money_left", "upcoming", "support", "alert_box", "alert_log")),
    "kpis": dict(about="Key figures: liquidity, spending this month, savings rate, financial assets.",
                 lead="The key figures behind it.", role="overview",
                 links=("cashflow", "spending", "networth")),
    "money_left": dict(about="Money left on the salary account until payday, after the scheduled bills.",
                       lead="What's left until payday, after your bills.", role="cause",
                       links=("upcoming", "spending", "actions", "support", "month_end", "balance_forecast", "payday_countdown", "income_check")),
    "upcoming": dict(about="Payments due in the next 30 days.",
                     lead="The payments coming up next.", role="detail",
                     links=("money_left", "actions", "bills_calendar", "payday_countdown")),
    "goals": dict(about="Savings goals set on the accounts and how far along they are.",
                  lead="Your savings goals on your accounts.", role="plan",
                  links=("dream", "cashflow", "spending", "shared_pot", "cushion_months")),
    "mortgage": dict(about="Mortgage tranches, interest and when each one renews.",
                     lead="Your mortgage and when it renews.", role="detail",
                     links=("upcoming", "networth", "cashflow", "loan_maturity", "rate_sensitivity", "loan_simple")),
    "spending": dict(about="Spending by category compared with the usual months.",
                     lead="Where your money goes, the place to find room.", role="cause",
                     links=("cashflow", "dream", "money_left", "top_spend", "category_trend", "fixed_costs", "category_share", "spending_heatmap")),
    "cashflow": dict(about="Money in and out per month.",
                     lead="Money in and out over the last months.", role="cause",
                     links=("spending", "networth", "goals", "year_summary", "year_compare", "cashflow_waterfall", "savings_rate", "income_trend")),
    "networth": dict(about="Financial assets over time by asset class.",
                     lead="How your assets developed.", role="overview",
                     links=("wealth_mix", "yearly", "performance", "allocation", "cashflow", "wealth_forecast")),
    "performance": dict(about="Portfolio value compared with what was paid in.",
                        lead="How your portfolio performed.", role="detail",
                        links=("depot_split", "allocation", "networth", "yearly", "contrib_area", "drawdown", "invest_simple")),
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
                       requires=lambda f: any(a["severity"] in ("urgent", "attention", "info") for a in f["alerts"]), level="simple"),
    # The customer's own goal (car, trip, home): pace, milestones, and a warning when the pot is shared.
    "goal_pace": Piece("Pace to your goal",
                       about="Today's savings pace, the plan and the customer's own date side by side, each with its month.",
                       lead="When you get there: today's pace, the plan and your date.", role="plan", topics=("goal",),
                       links=("dream", "goal_milestones", "spending"),
                       requires=lambda f: bool(f.get("dream")) and f["dream"].get("remaining", 0) > 0, level="balanced"),
    "goal_milestones": Piece("Milestones",
                             about="The goal in four steps (25, 50, 75, 100 percent) and the month the plan reaches each.",
                             lead="Your goal in steps, so progress is easy to see.", role="detail", topics=("goal",),
                             links=("goal_pace", "dream"),
                             requires=lambda f: bool(f.get("dream")) and bool(f["dream"].get("milestones")), level="detailed"),
    "shared_pot": Piece("One account, two jobs",
                        about="The goal is saved on an account that also holds another savings goal, such as the emergency fund.",
                        lead="Worth knowing: this money also has another job.", role="cause", topics=("goal", "cushion"),
                        links=("goals", "dream"),
                        requires=lambda f: bool(f.get("dream")) and bool(f["dream"].get("shared_with")), level="balanced"),
    # Status at a glance (simple): one of three words.
    "traffic_light": Piece("How things stand",
                           about="The whole situation in one of three words: no worries, look into this, or do this now.",
                           lead="First, how things stand in one word.", role="overview", topics=("month",),
                           links=("alert_box", "money_left", "month_end"), level="simple"),
    # Spending: the biggest everyday categories (simple) and one category month by month (detailed).
    "top_spend": Piece("Where most money went",
                       about="The three biggest everyday spending categories of last month, fixed costs left out.",
                       lead="Where most of your everyday money went.", role="cause", topics=("spending",),
                       links=("spending", "category_trend", "money_left"),
                       requires=lambda f: bool(f["categories"]["last_month"]["rows"]), level="simple"),
    "category_trend": Piece("One category over time",
                            about="Spending on one kind of thing (eating out, groceries, shopping) per month over a year, with its average and trend.",
                            lead="How one kind of spending changed over the year.", role="detail", topics=("spending",),
                            links=("spending", "top_spend", "dream"),
                            requires=lambda f: len([m for m in f["months"] if not m["partial"]]) >= 3, level="detailed"),
    # Goal at a glance (simple).
    "goal_ring": Piece("Your goal at a glance",
                       about="The customer's goal as one progress ring and one sentence: how far, and whether it is on time.",
                       lead="Your goal at a glance.", role="plan", topics=("goal",),
                       links=("dream", "goal_pace", "goal_milestones"),
                       requires=lambda f: bool(f.get("dream")), level="simple"),
    # Forecasts: extrapolations from the customer's own data, never market predictions.
    "month_end": Piece("Will it last until payday?",
                       about="Yes or tight: whether the salary account lasts until payday at the usual everyday spending.",
                       lead="Will your money last until payday?", role="cause", topics=("month",),
                       links=("balance_forecast", "money_left", "upcoming", "support"),
                       requires=lambda f: f["flags"]["has_salary"], level="simple"),
    "balance_forecast": Piece("Balance until payday",
                              about="The salary account day by day until payday, extrapolated from the balance, scheduled bills and usual daily spending.",
                              lead="How your balance will likely move until payday.", role="detail", topics=("month",),
                              links=("money_left", "upcoming", "top_spend", "support"),
                              requires=lambda f: f["flags"]["has_salary"], level="balanced"),
    "wealth_forecast": Piece("Where your assets are heading",
                             about="Total assets over two years, extrapolated twelve months ahead at the last year's average monthly change.",
                             lead="Where your assets are heading if the last year continues.", role="overview",
                             topics=("invest", "goal", "cushion"), links=("networth", "wealth_mix", "year_compare"),
                             requires=lambda f: len(f.get("history") or []) >= 13, level="advanced"),
    # Years: one sentence (simple) and a table per calendar year (detailed).
    "year_summary": Piece("Your last 12 months",
                          about="What came in, what went out and what was kept over the last twelve months.",
                          lead="Your last twelve months in one line.", role="overview", topics=("spending", "cushion"),
                          links=("year_compare", "cashflow", "spending"), level="simple"),
    "year_compare": Piece("Year by year: in, out, kept",
                          about="Income, spending, what was kept and the savings rate per calendar year.",
                          lead="Each year side by side: in, out and kept.", role="detail", topics=("spending", "cushion", "invest"),
                          links=("year_summary", "cashflow", "yearly"),
                          requires=lambda f: len(f["months"]) >= 2, level="detailed"),
    # More pieces along the grid (topic × complexity), see web/js/pieces/catalog.js.
    "payday_countdown": Piece("Days until payday", about="How many days until the next salary, when it comes and how much came last time.",
                              lead="How long until the next salary.", role="detail", topics=("month",), links=("money_left", "month_end", "income_check"),
                              requires=lambda f: bool(f.get("payday")) and f["flags"]["has_salary"], level="simple"),
    "income_check": Piece("Did the money come in?", about="Whether the salary and other regular payments arrived this month, and which regular payer is missing.",
                          lead="Whether your regular money came in.", role="cause", topics=("month",), links=("money_left", "income_trend", "support"),
                          requires=lambda f: f["flags"]["has_salary"], level="simple"),
    "income_trend": Piece("Income per month", about="Money coming in per month over the last year, with its average and lowest month.",
                          lead="What came in month by month.", role="detail", topics=("month", "spending"), links=("cashflow", "income_check", "year_compare"),
                          requires=lambda f: len([m for m in f["months"] if not m["partial"]]) >= 3, level="balanced"),
    "bills_calendar": Piece("Bills calendar", about="The next thirty days as a calendar with each scheduled payment on its day and payday marked.",
                            lead="Your payments on a calendar.", role="detail", topics=("month",), links=("upcoming", "money_left", "balance_forecast"),
                            requires=lambda f: bool(f["upcoming_30"]), level="detailed"),
    "alert_log": Piece("All open points", about="Every open point and every piece of good news as one table with level, amount and due date.",
                       lead="Everything open, in one list.", role="action", topics=("month",), links=("actions", "alert_box", "upcoming"),
                       requires=lambda f: bool(f["alerts"]), level="detailed"),
    "fixed_costs": Piece("Fixed costs", about="How much of the income is already spoken for by rent, insurance, taxes and instalments.",
                         lead="How much of your income is already spoken for.", role="cause", topics=("spending", "month"), links=("spending", "money_left", "top_spend"),
                         level="balanced"),
    "category_share": Piece("Spending mix over time", about="Each month's spending as one hundred percent, split into the biggest categories, over a year.",
                            lead="How your spending mix shifted month by month.", role="detail", topics=("spending",), links=("category_trend", "spending_heatmap", "spending"),
                            requires=lambda f: len([m for m in f["months"] if not m["partial"]]) >= 3, level="advanced"),
    "cashflow_waterfall": Piece("Where last month's money went", about="Last full month as a waterfall: income, then each spending category, down to what was left.",
                                lead="Last month step by step, from income to what was left.", role="cause", topics=("spending", "month"), links=("cashflow", "category_share", "fixed_costs"),
                                requires=lambda f: any(not m["partial"] for m in f["months"]), level="advanced"),
    "spending_heatmap": Piece("Spending heatmap", about="Every spending category against every month of the last year, coloured by distance from the category's own average.",
                              lead="Seasonal patterns and outliers in your spending.", role="detail", topics=("spending",), links=("category_trend", "category_share"),
                              requires=lambda f: len([m for m in f["months"] if not m["partial"]]) >= 6, level="expert"),
    "cushion_months": Piece("Your safety cushion", about="How many months of spending the money on the accounts would cover, pillar 3a left out.",
                            lead="How long your savings would carry you.", role="overview", topics=("cushion",), links=("goals", "savings_rate", "year_summary"),
                            requires=lambda f: f["kpis"].get("avg_monthly_spending_3m", 0) > 0, level="simple"),
    "savings_rate": Piece("Savings rate over time", about="The share of income kept, month by month over two years, with a rolling average and the overall average.",
                          lead="How much of your income you keep, month by month.", role="detail", topics=("cushion", "spending"), links=("cashflow", "year_compare", "cushion_months"),
                          requires=lambda f: len([m for m in f["months"] if not m["partial"]]) >= 6, level="advanced"),
    "invest_simple": Piece("Your investments", about="The depot value and how it compares with what was put in, in one sentence.",
                           lead="Your investments in one line.", role="overview", topics=("invest",), links=("depot_split", "performance"),
                           requires=lambda f: f["flags"]["has_portfolio"] and len(f["portfolio"].get("series") or []) >= 2, level="simple"),
    "contrib_area": Piece("Paid in vs. market over time", about="The depot value month by month, split into what was paid in and what the market added.",
                          lead="How your own money and the market built up the depot over time.", role="detail", topics=("invest",), links=("performance", "depot_split", "drawdown"),
                          requires=lambda f: f["flags"]["has_portfolio"] and len(f["portfolio"].get("series") or []) >= 2, level="advanced"),
    "drawdown": Piece("Falls from the high", about="How far the depot fell below its previous high over time, with new buys taken out, and the largest fall.",
                      lead="How deep the dips were along the way.", role="detail", topics=("invest",), links=("performance", "contrib_area", "allocation"),
                      requires=lambda f: f["flags"]["has_portfolio"] and len(f["portfolio"].get("series") or []) >= 3, level="expert"),
    "loan_simple": Piece("Your mortgage", about="What is owed on the home and when the next part of the mortgage has to be renewed.",
                         lead="Your mortgage in one line.", role="overview", topics=("mortgage",), links=("mortgage", "loan_maturity"),
                         requires=lambda f: f["flags"]["has_loans"] and bool(f["loans"].get("tranches")), level="simple"),
    "loan_maturity": Piece("Mortgage ladder", about="Each mortgage tranche on a timeline until renewal, with rate, balance and interest per year.",
                           lead="When each part of your mortgage renews.", role="detail", topics=("mortgage",), links=("mortgage", "rate_sensitivity", "upcoming"),
                           requires=lambda f: f["flags"]["has_loans"] and bool(f["loans"].get("tranches")), level="detailed"),
    "rate_sensitivity": Piece("Renewal scenarios", about="What the next tranche to renew would cost per year at different interest rates, compared with today.",
                              lead="What a renewal could cost at different rates.", role="plan", topics=("mortgage",), links=("loan_maturity", "mortgage"),
                              requires=lambda f: f["flags"]["has_loans"] and bool(f["loans"].get("tranches")), level="expert"),
    # Detailed view: where the depot value comes from, and today's mix of assets.
    "depot_split": Piece("Your money vs. the market",
                         about="The depot value split into the value at the start, the customer's own buys and the market's part.",
                         lead="How much of it is your own money, and how much the market added.", role="detail",
                         topics=("invest",), links=("performance", "allocation", "wealth_mix"),
                         requires=lambda f: f["flags"]["has_portfolio"] and len(f["portfolio"].get("series") or []) >= 2, level="balanced"),
    "wealth_mix": Piece("Your wealth mix",
                        about="Today's share of each asset class and how much each changed since the first year end.",
                        lead="How your wealth is split today, and what changed.", role="overview",
                        topics=("invest", "goal"), links=("yearly", "networth", "depot_split"),
                        requires=lambda f: len(f.get("yearly") or []) >= 2, level="balanced"),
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
        if piece.level not in LEVELS:
            raise RuntimeError(f"Piece {piece_id}: unknown level {piece.level!r}")
        if piece.role not in ROLES:
            raise RuntimeError(f"Piece {piece_id}: unknown role {piece.role!r}")
        unknown = set(piece.links) - set(pieces)
        if unknown:
            raise RuntimeError(f"Piece {piece_id} links to unknown pieces: {sorted(unknown)}")
    return pieces


PIECES: dict[str, Piece] = _build()


def fits_mode(piece_id: str, mode: str) -> bool:
    """Whether a piece's complexity suits a customer's view (simple, balanced or detailed)."""
    piece = PIECES.get(piece_id)
    return bool(piece) and LEVELS.index(piece.level) <= LEVELS.index(MAX_LEVEL.get(mode, "expert"))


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
