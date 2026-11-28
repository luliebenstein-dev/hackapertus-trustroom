"""Number slots: Apertus never writes a figure itself. It writes a named placeholder; the code puts in the value.

    Apertus writes:  "After your bills, {left_until_payday} remain until {payday}."
    the page shows:  "After your bills, CHF 1'414 remain until Fri 25 Dec."

Every place where Apertus writes gets only the slots that belong there: the sentence above the spending piece may
use the spending slots, never the mortgage's. `fill()` accepts a text only if
- every placeholder is one of the slots offered for that place, and
- outside the placeholders there is no figure at all: no digit, no %, no number word ("two", "hundred", "half", …).
Anything else is rejected and the deterministic text is shown instead. So a figure can neither be invented nor
land in the wrong place; the worst Apertus can do is pick the wrong slot name, and the names say what they mean.

Values are formatted here from the computed facts (insights.py); nothing is calculated from model output.
To give a new piece numbers, add a function to PIECE_SLOTS (pieces without an entry may not use any figure).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from . import calc
from .insights import _fmt_chf, _fmt_day

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


@dataclass(frozen=True)
class Slot:
    value: str  # what is shown, already formatted
    means: str  # what it is, for the model
    path: str | None = None  # the bookings or the page behind it: a click on the figure in the chat opens it


Slots = dict[str, Slot]

# --- Formatting --------------------------------------------------------------------------------------

def _chf(x: float) -> str:
    return calc.chf(x)  # "CHF 1'414", carrying its exact value for calculations (calc.py)


def _month(ym: str) -> str:
    """'2027-12' -> 'December 2027'."""
    return f"{MONTHS[int(ym[5:7]) - 1]} {ym[:4]}"


def _pct(share: float) -> str:
    return calc.pct(share)


def _day(iso: str) -> str:
    return _fmt_day(iso)


def _day_year(iso: str) -> str:
    return f"{_fmt_day(iso)} {iso[:4]}"


# --- Slots per piece ---------------------------------------------------------------------------------

def _money_left(f: dict) -> Slots:
    ml = f["money_left"]
    out = {
        "left_until_payday": Slot(_chf(ml["after_bills"]), f"Left on {ml['account_name']} until payday, after the scheduled bills"),
        "days_to_payday": Slot(str(ml["days"]), "Days until payday"),
        "per_day_until_payday": Slot(_chf(ml["per_day"]), "What is left per day until payday"),
        "bills_until_payday": Slot(_chf(ml["bills_total"]), "Scheduled bills until payday, in total"),
        "usual_per_day": Slot(_chf(ml["typical_everyday_per_day"]), "Usual everyday spending per day (last 90 days)"),
    }
    if f.get("payday"):
        out["payday"] = Slot(_day(ml["until"]), "Next payday (date)")
    return out


def _upcoming(f: dict) -> Slots:
    items = f["upcoming_30"]
    if not items:
        return {}
    first = items[0]
    return {
        "upcoming_count": Slot(str(len(items)), "Number of payments due in the next 30 days"),
        "upcoming_total": Slot(_chf(sum(u["amount"] for u in items)), "All payments due in the next 30 days, in total"),
        "next_payment_payee": Slot(first["payee"], "Who the next payment goes to"),
        "next_payment_amount": Slot(_chf(first["amount"]), "Amount of the next payment"),
        "next_payment_date": Slot(_day(first["due_date"]), "Date of the next payment"),
    }


def _spending(f: dict) -> Slots:
    last = f["categories"]["last_month"]
    rows = last["rows"]
    if not rows or not last["label"]:
        return {}
    return {
        "spending_month": Slot(_month(last["label"]), "The month the spending figures are for"),
        "spending_total": Slot(_chf(sum(r["total"] for r in rows)), "Total spending in that month"),
        "top_category": Slot(rows[0]["category"], "The category with the most spending in that month"),
        "top_category_amount": Slot(_chf(rows[0]["total"]), "Spending in that top category in that month"),
    }


def _cashflow(f: dict) -> Slots:
    full = [m for m in f["months"] if not m["partial"]][-6:]
    if not full:
        return {}
    n = len(full)
    income = sum(m["income"] for m in full) / n
    spending = sum(m["spending"] for m in full) / n
    return {
        "avg_income_per_month": Slot(_chf(income), f"Average money in per month, last {n} full months"),
        "avg_spending_per_month": Slot(_chf(spending), f"Average money out per month, last {n} full months"),
        "avg_left_over_per_month": Slot(_chf(income - spending), f"Average left over per month, last {n} full months"),
    }


def _last_full_month(f: dict) -> Slots:
    full = [m for m in f["months"] if not m["partial"]]
    if not full:
        return {}
    m = full[-1]
    return {
        "flow_month": Slot(_month(m["month"]), "The last full month"),
        "flow_in": Slot(_chf(m["income"]), "Money in during that month"),
        "flow_out": Slot(_chf(m["spending"]), "Money out during that month (without transfers to own accounts)"),
        "flow_left": Slot(_chf(m["income"] - m["spending"]), "What was left in that month (in minus out)"),
    }


def _last_12_months(f: dict) -> Slots:
    k = f["kpis"]
    out = {
        "income_12m": Slot(_chf(k["income_12m"]), "Money in over the last 12 full months"),
        "spending_12m": Slot(_chf(k["spending_12m"]), "Money out over the last 12 full months"),
        "kept_12m": Slot(_chf(k["income_12m"] - k["spending_12m"]), "What was kept over the last 12 full months"),
    }
    if k.get("savings_rate_12m") is not None:
        out["savings_rate_12m"] = Slot(_pct(k["savings_rate_12m"]), "Share of income kept over the last 12 full months")
    return out


def _goal(f: dict) -> Slots:
    d = f.get("dream")
    if not d:
        return {}
    out = {
        "goal_name": Slot(d["name"], "The name of the customer's own goal"),
        "goal_saved": Slot(_chf(d["saved"]), "Saved so far for the goal"),
        "goal_target": Slot(_chf(d["target"]), "What the goal costs"),
        "goal_still_needed": Slot(_chf(d["remaining"]), "Still needed for the goal"),
        "goal_progress": Slot(_pct(d["progress"]), "How far along the goal is"),
        "goal_left_over_per_month": Slot(_chf(max(d["capacity"], 0)), "Left over per month at today's pace"),
        "goal_with_plan_per_month": Slot(_chf(d["plan_capacity"]), "Per month for the goal with the savings plan"),
    }
    if d.get("eta_current"):
        out["goal_month_at_current_pace"] = Slot(_month(d["eta_current"]), "When the goal is reached at today's pace")
    if d.get("eta_plan"):
        out["goal_month_with_plan"] = Slot(_month(d["eta_plan"]), "When the goal is reached with the savings plan")
    if d.get("target_date"):
        out["goal_own_date"] = Slot(_month(d["target_date"]), "The date the customer wants to reach the goal by")
    if d.get("required_per_month") is not None:
        out["goal_needed_per_month"] = Slot(_chf(d["required_per_month"]), "Needed per month to make the customer's own date")
    return out


def _shared_pot(f: dict) -> Slots:
    d = f.get("dream")
    out = _goal(f)
    if d and d.get("shared_with"):
        out["goal_account"] = Slot(d["account_name"], "The account the goal is saved on")
        out["other_goal_on_account"] = Slot(d["shared_with"], "The other savings goal on the same account")
    return out


def _savings_goals(f: dict) -> Slots:
    goals = f["goals"]
    if not goals:
        return {}
    g = goals[0]
    return {
        "savings_goal_count": Slot(str(len(goals)), "Number of savings goals on the accounts"),
        "savings_goal_account": Slot(g["account_name"], "The account of the first savings goal"),
        "savings_goal_saved": Slot(_chf(g["current"]), "Saved on that account"),
        "savings_goal_target": Slot(_chf(g["target"]), "The target of that savings goal"),
        "savings_goal_progress": Slot(_pct(g["progress"]), "How far along that savings goal is"),
    }


def _mortgage(f: dict) -> Slots:
    loans = f.get("loans")
    if not loans or not loans["tranches"]:
        return {}
    nxt = loans["tranches"][0]
    return {
        "mortgage_total": Slot(_chf(loans["total"]), "The whole mortgage"),
        "mortgage_interest_per_year": Slot(_chf(loans["annual_interest"]), "Mortgage interest per year"),
        "next_renewal_date": Slot(_day_year(nxt["maturity_date"]), "When the next mortgage tranche ends"),
        "next_renewal_in_months": Slot(str(nxt["months_to_maturity"]), "Months until the next tranche ends"),
        "next_renewal_amount": Slot(_chf(nxt["balance"]), "Size of the tranche that ends next"),
        "next_renewal_product": Slot(nxt["product"], "Name of the tranche that ends next"),
    }


def _assets(f: dict) -> Slots:
    k = f["kpis"]
    return {
        "financial_assets": Slot(_chf(k["financial_assets"]), "Financial assets today (accounts, pillar 3a, investments)"),
        "assets_change_12m": Slot(_chf(k["financial_assets_change_12m"]), "Change in financial assets over 12 months"),
    }


def _kpis(f: dict) -> Slots:
    k = f["kpis"]
    out = _assets(f) | {
        "liquidity": Slot(_chf(k["liquidity"]), "Money on all accounts except pillar 3a"),
        "spent_this_month": Slot(_chf(k["spending_mtd"]), "Spent so far this month"),
    }
    if k.get("savings_rate_12m") is not None:
        out["savings_rate_12m"] = Slot(_pct(k["savings_rate_12m"]), "Share of income saved over 12 months")
    return out


def _portfolio(f: dict) -> Slots:
    p = f.get("portfolio")
    if not p:
        return {}
    return {
        "portfolio_value": Slot(_chf(p["value"]), "Portfolio value today"),
        "portfolio_paid_in": Slot(_chf(p["invested"]), "Paid into the portfolio in total"),
        "portfolio_gain": Slot(_chf(p["gain"]), "Portfolio value minus what was paid in"),
        "portfolio_change_12m": Slot(_chf(p["value_change_1y"]), "Change in portfolio value over 12 months, incl. new money"),
    }


def _fees(f: dict) -> Slots:
    rows = [r for r in f.get("fees") or [] if r.get("total") is not None]
    if not rows:
        return {}
    last = rows[-1]
    so_far = str(last["year"]) == f["today"][:4]  # the current year is not over yet
    return {
        "fees_year": Slot(str(last["year"]), "The year the fee figure is for" + (" (the current year, not over yet)" if so_far else "")),
        "fees_total": Slot(_chf(last["total"]), "Bank and trading fees in that year" + (" so far" if so_far else "")),
    }


def _open_points(f: dict) -> Slots:
    points = [a for a in f["alerts"] if a["severity"] in ("urgent", "attention")]
    out = {"open_count": Slot(str(len(points)), "Number of open points that need attention")}
    if points:
        out["first_point"] = Slot(points[0]["title"], "The most important open point")
    return out


PIECE_SLOTS: dict[str, Callable[[dict], Slots]] = {
    "status": _open_points, "actions": _open_points, "alert_box": _open_points,
    "money_left": _money_left, "upcoming": _upcoming, "spending": _spending, "cashflow": _cashflow,
    "dream": _goal, "goal_pace": _goal, "goal_milestones": _goal, "shared_pot": _shared_pot,
    "goals": _savings_goals, "mortgage": _mortgage,
    "networth": _assets, "yearly": _assets, "wealth_mix": _assets, "kpis": _kpis,
    "performance": _portfolio, "depot_split": _portfolio, "allocation": _portfolio,
    "fees": _fees,
    # Design-system pieces that show the same data as a piece above share its slots.
    "traffic_light": _open_points, "alert_log": _open_points,
    "month_end": _money_left, "balance_forecast": _money_left, "payday_countdown": _money_left,
    "bills_calendar": _upcoming, "goal_ring": _goal, "wealth_forecast": _assets,
    "invest_simple": _portfolio, "contrib_area": _portfolio,
    "loan_simple": _mortgage, "loan_maturity": _mortgage, "rate_sensitivity": _mortgage,
    "cashflow_waterfall": _last_full_month, "year_summary": _last_12_months,
    # No figures on purpose: "support"; and pieces whose figures differ from every slot above, so a shared slot
    # would say something else than the piece shows (top_spend leaves fixed costs out, the trends and the heatmap
    # are time series, …). Give them their own slot function when needed.
}


def for_piece(piece_id: str, facts: dict) -> Slots:
    """The figures that may appear in text about this piece. Missing data means no figures, never an error."""
    build = PIECE_SLOTS.get(piece_id)
    if not build:
        return {}
    try:
        return build(facts)
    except (KeyError, TypeError, ValueError, IndexError) as error:
        print(f"slots for {piece_id} unavailable: {error!r}", flush=True)
        return {}


def for_alert(alert: dict) -> Slots:
    return {"point": Slot(alert["title"], "The open point the customer clicked"),
            "point_explained": Slot(alert["simple"], "That open point explained in one sentence")}


def for_headline(facts: dict) -> Slots:
    out = {"first_name": Slot(facts["customer"]["first_name"], "The customer's first name")} | _open_points(facts)
    points = [a for a in facts["alerts"] if a["severity"] in ("urgent", "attention")]
    for i, a in enumerate(points[1:3], start=2):
        out[f"point_{i}"] = Slot(a["title"], f"Open point number {i} by importance")
    good = [a for a in facts["alerts"] if a["severity"] == "good"]
    for i, a in enumerate(good[:2], start=1):
        out[f"good_news_{i}"] = Slot(a["title"], "Something that is fine")
    if facts.get("payday"):
        ml = _money_left(facts)
        out |= {k: ml[k] for k in ("left_until_payday", "payday", "days_to_payday") if k in ml}
    return out


# --- Checking and filling ---------------------------------------------------------------------------

PLACEHOLDER = re.compile(r"\{([a-z0-9_]+)\}")
_FIGURE = re.compile(r"[\d{}%‰]")  # \d includes every Unicode digit
_NUMBER_WORD = re.compile(
    r"\b(zero|null|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|"
    r"eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundreds?|thousands?|millions?|"
    r"billions?|dozens?|half|halves|quarter|quarters|twice|triple|percent|per\s?cent|"
    r"zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf|hundert|tausend|million(en)?|milliarde(n)?|"
    r"hälfte|prozent)\b", re.IGNORECASE)

RULES = ("Never write a figure yourself: no digits, amounts, dates, percentages or counts, not even as words "
         "(no 'two', 'half', 'hundred'). Wherever a figure belongs, write its placeholder exactly as listed, in "
         "curly braces, for example {left_until_payday}. Each text may only use the placeholders listed for it; "
         "if a figure you would like to mention has no placeholder there, leave it out.")


def fill(value, slots: Slots, limit: int) -> str | None:
    """The text with its placeholders filled in, or None if it breaks any rule (see the module docstring)."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split()).strip().strip('"').strip()
    if not text or len(text) > limit:
        return None
    if any(name not in slots for name in PLACEHOLDER.findall(text)):
        return None
    rest = PLACEHOLDER.sub(" ", text)
    if _FIGURE.search(rest) or _NUMBER_WORD.search(rest):
        return None
    out = PLACEHOLDER.sub(lambda m: slots[m.group(1)].value, text)
    return re.sub(r"(CHF\s?-?\d[\d'’.,]*)\s+(?:CHF|Fr\.|Franken|francs)(?!\w)", r"\1", out)  # "{x} CHF" with x = "CHF 255"


def for_prompt(slots: Slots) -> list[dict]:
    # Only the meaning, not the value: shown the value, models copy the figure instead of writing the placeholder
    # (and a copied figure is rejected, because it no longer says which figure it is).
    return [{"placeholder": "{" + name + "}", "means": s.means} for name, s in slots.items()]
