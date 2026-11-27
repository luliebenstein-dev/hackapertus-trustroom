"""Deterministic financial facts for one customer, computed from banking API data.

Every number the TrustRoom shows comes from here, never from the language model. Each fact carries
the booking IDs (or a movements filter) it is based on, so the UI can link to the underlying bookings.

Pure functions without I/O: `build_facts(raw, today)` takes the raw API responses (see `bank.py`).
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

# --- Categorisation --------------------------------------------------------------------------
# Rule-based and therefore reproducible. Order matters: the first matching rule wins.

TYPE_CATEGORIES = {
    "atm": "Cash withdrawals",
    "loan_interest": "Mortgage & loans",
    "loan_amortisation": "Mortgage & loans",
    "twint_p2p": "Payments to people",
    "fee": "Bank fees",
    "card_settlement": "Credit card bill",
}

KEYWORD_CATEGORIES: list[tuple[str, tuple[str, ...]]] = [
    ("Eating out", ("restaurant", "mensa", "café", "cafe", "tibits", "uber eats", "smood", "mcdonald", "holy cow",
                    "pizzeria", "trattoria", "ristorante", "take away", "foodtruck", "kafi", "gelateria", "eiscaf",
                    "glacier", "bistrot", "seebeiz", "sous le pont", "the bird", "gerolds", "rössli", "selecta",
                    "crêperie", "taverna", "kraut & kunst", "bar ", "kapitel bollwerk")),
    ("Groceries", ("migros", "coop", "lidl", "denner", "aldi", "volg", "migrolino", "conad", "carrefour", "leclerc",
                   "intermarch", "super u", "despar", "edeka", "rewe", "sklavenitis", "pam", "7-eleven",
                   "too good to go", "bäckerei", "panificio", "k kiosk", "spar ")),
    ("Housing & energy", ("miete", "wohnbau", "immobilien", "liegenschaft", "ekz", "elektrizit", "stadtwerk",
                          "energie wasser", "serafe", "werke und geb", "gebäudeversicherung", "haustechnik",
                          "malerei", "gartenbau", "kaution")),
    ("Taxes", ("steuer",)),
    ("Health & insurance", ("krankenk", "versicherung", "assura", "helsana", "kpt", "mythen", "mobiliar", "axa",
                            "apotheke", "amavita", "drogerie", "dropa", "praxis", "zahnarzt", "kieferorth", "physio",
                            "pharmacy")),
    ("Kids & family", ("kita", "betreuung", "hort", "musikschule", "schwimmschule", "junioren", "schule",
                       "franz carl weber", "kids", "kinderarzt", "zoo ", "alpamare")),
    ("Transport & car", ("sbb", "zvv", "libero", "parkingpay", "tesla", "socar", "migrol", "avia", "q8", "eni",
                         "totalenergies", "garage", "leasing", "swisscharge", "ionity", "strassenverkehrsamt", "ratp",
                         "trenitalia", "ferries", "moby lines", "velo")),
    ("Phone, internet & subscriptions", ("swisscom", "sunrise", "salt mobile", "lebara", "wingo", "spotify", "netflix",
                                         "disney", "icloud", "chatgpt", "nzz")),
    ("Instalments & credit", ("ratenwerk", "klarna")),
    ("Shopping", ("h&m", "zalando", "galaxus", "digitec", "c&a", "manor", "vinted", "dosenbach", "decathlon", "obi",
                  "hornbach", "brack", "globus", "ricardo", "orell", "brockenhaus", "jumbo", "sport shop", "salon")),
    ("Leisure & travel", ("booking.com", "hostel", "hotel", "camping", "rooms ", "ostello", "ferienwohnung",
                          "bergbahnen", "skischule", "kino", "musée", "museum", "festival", "strandbad",
                          "kletterhalle", "fitness")),
    ("Donations", ("berghilfe", "glückskette")),
]

# Categories that are mostly fixed costs; everything else counts as everyday (variable) spending.
FIXED_CATEGORIES = {"Housing & energy", "Taxes", "Health & insurance", "Phone, internet & subscriptions",
                    "Instalments & credit", "Mortgage & loans", "Kids & family"}

LIQUID_TYPES = {"current", "savings"}


def categorise(booking: dict) -> str:
    category = TYPE_CATEGORIES.get(booking.get("transaction_type") or "")
    if category:
        return category
    text = f" {booking.get('counterparty_name') or ''} {booking.get('booking_text') or ''} ".lower()
    for name, keywords in KEYWORD_CATEGORIES:
        if any(k in text for k in keywords):
            return name
    return "Other"


# --- Small helpers ---------------------------------------------------------------------------

def _d(value: str) -> date:
    return date.fromisoformat(value[:10])


def _month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _month_end(month: str) -> date:
    y, m = int(month[:4]), int(month[5:7])
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return nxt - timedelta(days=1)


def _months_between(first: date, last: date) -> list[str]:
    out, y, m = [], first.year, first.month
    while (y, m) <= (last.year, last.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _r(x: float) -> float:
    return round(x + 0.0, 2)


def _norm_iban(iban: str | None) -> str:
    return (iban or "").replace(" ", "").upper()


def parse_chf_amount(text: str | None) -> float | None:
    """'Notgroschen CHF 3'000 aufbauen' -> 3000.0"""
    if not text:
        return None
    match = re.search(r"CHF\s*([\d'’.,]+)", text)
    if not match:
        return None
    digits = re.sub(r"[’',]", "", match.group(1)).rstrip(".")
    try:
        return float(digits)
    except ValueError:
        return None


def movements_path(**query: str) -> str:
    parts = "&".join(f"{k}={v}" for k, v in query.items() if v)
    return f"/movements?{parts}" if parts else "/movements"


def ids_path(ids: list[str], limit: int = 300) -> str | None:
    return movements_path(ids=",".join(ids[:limit])) if ids else None


# --- Main ------------------------------------------------------------------------------------

def build_facts(raw: dict, today: date) -> dict:
    customer = raw["customer"]
    accounts = raw["accounts"]["items"]
    bookings = sorted(raw["bookings"], key=lambda b: (b["booking_date"], b["booking_id"]))
    upcoming = raw["upcoming"]["items"]
    portfolio = raw["portfolio"]
    performance = raw["performance"]
    loans = raw["loans"]
    portfolio_tx = raw.get("portfolio_transactions", {}).get("items", [])

    own_ibans = {_norm_iban(a.get("iban")) for a in accounts}
    own_names = {a["name"] for a in accounts} | {portfolio.get("depot_name") or "__none__"}
    account_by_id = {a["account_id"]: a for a in accounts}

    def is_internal(b: dict) -> bool:
        if b["transaction_type"] in ("account_transfer", "securities_buy"):
            return True
        if _norm_iban(b.get("counterparty_iban")) in own_ibans:
            return True
        return (b.get("counterparty_name") or "") in own_names

    # Enrich bookings once.
    for b in bookings:
        b["_date"] = _d(b["booking_date"])
        b["_internal"] = is_internal(b)
        b["_pillar"] = account_by_id.get(b["account_id"], {}).get("type") == "pillar3a"
        b["_cat"] = categorise(b) if b["amount"] < 0 else None

    spend = [b for b in bookings if b["amount"] < 0 and not b["_internal"] and not b["_pillar"]]
    income = [b for b in bookings if b["amount"] > 0 and not b["_internal"] and not b["_pillar"]]

    first_day = bookings[0]["_date"] if bookings else today
    months = _months_between(first_day, today)
    current_month = _month(today)
    full_months = [m for m in months if m != current_month]

    # Monthly cash flow and category split.
    by_month: dict[str, dict] = {m: {"income": 0.0, "spending": 0.0, "by_cat": defaultdict(float)} for m in months}
    for b in income:
        by_month[_month(b["_date"])]["income"] += b["amount"]
    for b in spend:
        slot = by_month[_month(b["_date"])]
        slot["spending"] += -b["amount"]
        slot["by_cat"][b["_cat"]] += -b["amount"]

    month_rows = []
    for m in months:
        s = by_month[m]
        rate = (s["income"] - s["spending"]) / s["income"] if s["income"] > 0 else None
        month_rows.append({
            "month": m, "income": _r(s["income"]), "spending": _r(s["spending"]),
            "net": _r(s["income"] - s["spending"]), "savings_rate": None if rate is None else round(rate, 3),
            "by_cat": {k: _r(v) for k, v in sorted(s["by_cat"].items(), key=lambda kv: -kv[1])},
            "partial": m == current_month,
            "movements_path": movements_path(**{"from": f"{m}-01", "to": _month_end(m).isoformat(), "direction": "debit"}),
        })

    def category_window(window: list[str]) -> list[dict]:
        totals: dict[str, float] = defaultdict(float)
        ids: dict[str, list[str]] = defaultdict(list)
        for b in spend:
            if _month(b["_date"]) in window:
                totals[b["_cat"]] += -b["amount"]
                ids[b["_cat"]].append(b["booking_id"])
        n = max(len(window), 1)
        rows = [{"category": c, "total": _r(t), "monthly_avg": _r(t / n), "count": len(ids[c]),
                 "booking_ids": ids[c], "path": ids_path(ids[c])} for c, t in totals.items()]
        return sorted(rows, key=lambda r: -r["total"])

    last_full = full_months[-1:] if full_months else []
    last3 = full_months[-3:]
    last12 = full_months[-12:]
    categories = {
        "last_month": {"label": last_full[0] if last_full else None, "rows": category_window(last_full)},
        "last_3_months": {"label": f"{last3[0]} – {last3[-1]}" if last3 else None, "rows": category_window(last3)},
        "last_12_months": {"label": f"{last12[0]} – {last12[-1]}" if last12 else None, "rows": category_window(last12)},
    }

    avg_spending_3m = sum(by_month[m]["spending"] for m in last3) / max(len(last3), 1)
    income_12 = sum(by_month[m]["income"] for m in last12)
    spending_12 = sum(by_month[m]["spending"] for m in last12)
    savings_rate_12 = (income_12 - spending_12) / income_12 if income_12 > 0 else None

    # Month-to-date spending compared with the same days of the last three months.
    day = today.day
    mtd = sum(-b["amount"] for b in spend if _month(b["_date"]) == current_month and b["_date"] <= today)
    same_days = []
    for m in last3:
        same_days.append(sum(-b["amount"] for b in spend if _month(b["_date"]) == m and b["_date"].day <= day))
    mtd_baseline = sum(same_days) / len(same_days) if same_days else 0.0
    mtd_ids = [b["booking_id"] for b in spend if _month(b["_date"]) == current_month]

    # Salary and payday.
    salaries = [b for b in bookings if b["transaction_type"] == "salary"]
    salary_account = salaries[-1]["account_id"] if salaries else next(
        (a["account_id"] for a in accounts if a["type"] == "current"), None)
    payday = None
    if salaries:
        last = salaries[-1]
        typical_day = int(median(s["_date"].day for s in salaries[-6:]))
        nxt_month = today.replace(day=1) + timedelta(days=32)
        candidate = today.replace(day=min(typical_day, 28))
        if last["_date"].month == today.month and last["_date"].year == today.year or candidate <= today:
            candidate = nxt_month.replace(day=min(typical_day, 28))
        payday = {
            "next_date": candidate.isoformat(), "days": (candidate - today).days,
            "last_date": last["booking_date"], "last_amount": _r(last["amount"]),
            "last_booking_id": last["booking_id"], "employer": last.get("counterparty_name"),
            "account_id": last["account_id"],
        }

    # Money left until payday on the salary account.
    salary_acc = account_by_id.get(salary_account or "", {})
    balance = float(salary_acc.get("current_balance_chf") or 0.0)
    horizon = date.fromisoformat(payday["next_date"]) if payday else today + timedelta(days=30)
    bills = [u for u in upcoming if u["debit_account_id"] == salary_account and _d(u["due_date"]) < horizon]
    bills_total = sum(u["amount_chf"] for u in bills)
    to_own = sum(u["amount_chf"] for u in bills if u["payee_name"] in own_names)
    everyday_90 = [b for b in spend if b["_date"] > today - timedelta(days=90) and b["_cat"] not in FIXED_CATEGORIES
                   and b["transaction_type"] in ("debit_card", "atm", "twint_merchant", "twint_p2p")]
    daily_everyday = sum(-b["amount"] for b in everyday_90) / 90
    days_left = max((horizon - today).days, 0)
    safe = balance - bills_total
    money_left = {
        "account_id": salary_account, "account_name": salary_acc.get("name"), "balance": _r(balance),
        "bills": [{"due_date": u["due_date"], "payee": u["payee_name"], "amount": _r(u["amount_chf"]),
                   "description": u.get("description"), "type": u.get("type"), "source_id": u.get("source_id"),
                   "to_own_account": u["payee_name"] in own_names} for u in bills],
        "bills_total": _r(bills_total), "to_own_accounts": _r(to_own), "after_bills": _r(safe),
        "days": days_left, "per_day": _r(safe / days_left) if days_left else _r(safe),
        "typical_everyday_per_day": _r(daily_everyday),
        "expected_everyday": _r(daily_everyday * days_left),
        "projected_buffer": _r(safe - daily_everyday * days_left),
        "until": horizon.isoformat(),
    }

    # Upcoming payments, next 30 days (all accounts).
    upcoming_30 = [{"due_date": u["due_date"], "payee": u["payee_name"], "amount": _r(u["amount_chf"]),
                    "description": u.get("description"), "type": u.get("type"), "account_id": u["debit_account_id"],
                    "source_id": u.get("source_id"), "to_own_account": u["payee_name"] in own_names}
                   for u in upcoming if _d(u["due_date"]) <= today + timedelta(days=30)]

    # Savings goals from account metadata.
    goals = []
    for a in accounts:
        target = parse_chf_amount(a.get("savings_goal"))
        if not target:
            continue
        acc_b = [b for b in bookings if b["account_id"] == a["account_id"] and b["_date"] > today - timedelta(days=183)]
        monthly_in = sum(b["amount"] for b in acc_b) / 6
        current = float(a["current_balance_chf"])
        eta = None
        if current < target and monthly_in > 0:
            months_needed = (target - current) / monthly_in
            eta_date = today + timedelta(days=int(months_needed * 30.4))
            eta = _month(eta_date)
        goals.append({"account_id": a["account_id"], "account_name": a["name"], "label": a["savings_goal"],
                      "target": target, "current": _r(current), "progress": round(min(current / target, 1.0), 3),
                      "monthly_change_6m": _r(monthly_in), "eta_month": eta,
                      "path": f"/accounts/{a['account_id']}"})
    customer_goal = customer.get("savings_goal")

    # Balance of each account at every month end (from balance_after).
    balance_at: dict[str, dict[str, float]] = {}
    for a in accounts:
        rate = (a["current_balance_chf"] / a["current_balance"]) if a.get("current_balance") else 1.0
        acc_bookings = [b for b in bookings if b["account_id"] == a["account_id"]]
        series, i, last_bal = {}, 0, float(a.get("opening_balance") or 0.0)
        for m in months:
            end = min(_month_end(m), today)
            while i < len(acc_bookings) and acc_bookings[i]["_date"] <= end:
                last_bal = float(acc_bookings[i]["balance_after"])
                i += 1
            series[m] = last_bal * rate
        series[current_month] = float(a["current_balance_chf"])
        balance_at[a["account_id"]] = series

    perf_points = {p["date"][:7]: p["value_chf"] for p in (raw.get("performance_3y") or performance).get("points", [])}
    has_portfolio = bool(portfolio.get("total_value_chf"))
    loan_items = loans.get("items", [])
    amort_after: dict[str, float] = {}
    for m in months:
        end = _month_end(m)
        amort_after[m] = sum(-b["amount"] for b in bookings if b["transaction_type"] == "loan_amortisation"
                             and b["_date"] > end)

    classes = ["Cash & savings", "Pillar 3a", "Investments"]
    history = []
    last_inv = 0.0
    for m in months:
        cash = sum(balance_at[a["account_id"]][m] for a in accounts if a["type"] in LIQUID_TYPES)
        pillar = sum(balance_at[a["account_id"]][m] for a in accounts if a["type"] == "pillar3a")
        inv = perf_points.get(m, last_inv if has_portfolio else 0.0)
        last_inv = inv
        if m == current_month and has_portfolio:
            inv = float(portfolio["total_value_chf"])
        row = {"month": m, "Cash & savings": _r(cash), "Pillar 3a": _r(pillar), "Investments": _r(inv)}
        row["total"] = _r(cash + pillar + inv)
        if loan_items:
            row["Mortgage"] = _r(-(loans.get("total_balance_chf", 0.0) + amort_after[m]))
        history.append(row)
    active_classes = [c for c in classes if any(abs(r[c]) > 0.5 for r in history)]

    def at(month: str) -> dict | None:
        return next((r for r in history if r["month"] == month), None)

    years = sorted({m[:4] for m in months})
    yearly = []
    for y in years:
        m = f"{y}-12" if f"{y}-12" in months and f"{y}-12" != current_month else None
        row = at(m) if m else history[-1] if y == today.strftime("%Y") else None
        if row:
            yearly.append({"year": y, "as_of": row["month"], "ytd": row["month"] == current_month,
                           **{c: row[c] for c in active_classes}, "total": row["total"]})

    # Portfolio.
    portfolio_facts = None
    if has_portfolio:
        perf = raw.get("performance_3y") or performance
        points = perf.get("points", [])
        start_value = points[0]["value_chf"] if points else 0.0
        start_date = points[0]["date"] if points else None
        contributions = []
        buys = sorted([t for t in portfolio_tx if t.get("side") in ("buy", "savings_plan") and start_date
                       and t["trade_date"] > start_date], key=lambda t: t["trade_date"])
        cum = start_value
        for p in points:
            cum_here = start_value + sum(t["amount_chf"] + (t.get("fees_chf") or 0) for t in buys
                                         if t["trade_date"] <= p["date"])
            contributions.append({"date": p["date"], "value": _r(p["value_chf"]), "invested": _r(cum_here)})
            cum = cum_here
        positions = raw.get("positions", {}).get("items", [])
        portfolio_facts = {
            "value": _r(portfolio["total_value_chf"]), "invested": _r(portfolio.get("invested_chf") or 0.0),
            "gain": _r(portfolio["total_value_chf"] - (portfolio.get("invested_chf") or 0.0)),
            "allocation": portfolio.get("allocation", {}),
            "performance_1y_pct": performance.get("performance_pct"),
            "net_contributions_1y": performance.get("net_contributions_chf"),
            "value_change_1y": _r((performance.get("end_value_chf") or 0) - (performance.get("start_value_chf") or 0)),
            "series": contributions, "invested_in_window": _r(cum - start_value),
            "positions": [{"name": p["name"], "isin": p["isin"], "asset_class": p["asset_class"],
                           "region": p["region"], "currency": p["currency"], "value": _r(p["market_value_chf"]),
                           "weight_pct": p["weight_pct"]} for p in positions],
            "path": "/portfolio?tab=performance&period=3y",
        }

    # Loans.
    loan_facts = None
    if loan_items:
        tranches = sorted([{
            "loan_id": l["loan_id"], "product": l["product"], "balance": _r(l["balance"]),
            "rate": l["interest_rate"], "rate_type": l["rate_type"], "maturity_date": l["maturity_date"],
            "months_to_maturity": (_d(l["maturity_date"]).year - today.year) * 12 + _d(l["maturity_date"]).month - today.month,
            "annual_interest": _r(l.get("annual_interest_chf") or l["balance"] * l["interest_rate"] / 100),
            "next_interest_date": l.get("next_interest_date"), "property": l.get("property_name"),
            "path": f"/loans/{l['loan_id']}",
        } for l in loan_items], key=lambda t: t["maturity_date"])
        interest_ids = [b["booking_id"] for b in bookings if b["transaction_type"] == "loan_interest"
                        and b["_date"].year == today.year - 1]
        loan_facts = {
            "total": _r(loans.get("total_balance_chf", 0.0)), "annual_interest": _r(loans.get("annual_interest_chf", 0.0)),
            "loan_to_value_pct": loans.get("loan_to_value_pct"), "tranches": tranches,
            "interest_last_year": _r(sum(-b["amount"] for b in bookings if b["booking_id"] in set(interest_ids))),
            "interest_last_year_ids": interest_ids, "path": "/loans",
        }

    # Liquidity and totals.
    liquidity = sum(a["current_balance_chf"] for a in accounts if a["type"] in LIQUID_TYPES)
    pillar_total = sum(a["current_balance_chf"] for a in accounts if a["type"] == "pillar3a")
    financial_assets = liquidity + pillar_total + (portfolio["total_value_chf"] if has_portfolio else 0.0)
    year_ago = history[-13] if len(history) >= 13 else history[0]

    has_instalment = any(re.search(r"Rate\s+\d+\s*/\s*\d+", u.get("description") or "") for u in upcoming)
    consumer_credit = any(categorise({"counterparty_name": u["payee_name"], "booking_text": u.get("description")})
                          == "Instalments & credit" for u in upcoming)
    tight = bool(
        (savings_rate_12 is not None and savings_rate_12 < 0.05)
        or liquidity < 2 * avg_spending_3m
        or consumer_credit
    )

    # Regular incoming payments (e.g. child support) that have not arrived this month yet.
    missing_income = []
    if today.day >= 20:
        by_payer: dict[str, set[str]] = defaultdict(set)
        pay_days: dict[str, list[int]] = defaultdict(list)
        last_seen: dict[str, dict] = {}
        for b in income:
            if b["transaction_type"] in ("incoming_transfer", "standing_order") and _month(b["_date"]) in full_months[-6:] + [current_month]:
                by_payer[b["counterparty_name"]].add(_month(b["_date"]))
                pay_days[b["counterparty_name"]].append(b["_date"].day)
                last_seen[b["counterparty_name"]] = b
        for payer, seen in by_payer.items():
            # Regular = received in at least 5 of the last 6 months; missing = later than its latest usual day.
            if len(seen - {current_month}) >= 5 and current_month not in seen and today.day > max(pay_days[payer]) + 3:
                b = last_seen[payer]
                missing_income.append({"payer": payer, "usual_amount": _r(b["amount"]), "last_date": b["booking_date"],
                                       "last_text": b["booking_text"], "last_booking_id": b["booking_id"],
                                       "months_seen": len(seen)})

    spare = [a for a in accounts if a["type"] == "savings" and "nicht antasten" not in (a.get("purpose") or "").lower()]
    spare_savings = sum(a["current_balance_chf"] for a in spare)
    spare_account = max(spare, key=lambda a: a["current_balance_chf"])["account_id"] if spare else None

    facts = {
        "today": today.isoformat(),
        "customer": {
            "id": customer["customer_id"], "first_name": customer["first_name"], "last_name": customer["last_name"],
            "language": customer.get("language"), "savings_goal": customer_goal,
            "children": customer.get("children"), "risk_profile": customer.get("risk_profile"),
        },
        "accounts": [{"account_id": a["account_id"], "name": a["name"], "type": a["type"],
                      "balance": _r(a["current_balance_chf"]), "savings_goal": a.get("savings_goal"),
                      "path": f"/accounts/{a['account_id']}"} for a in accounts],
        "kpis": {
            "liquidity": _r(liquidity), "pillar3a": _r(pillar_total), "financial_assets": _r(financial_assets),
            "financial_assets_change_12m": _r(financial_assets - year_ago["total"]),
            "avg_monthly_spending_3m": _r(avg_spending_3m),
            "spending_mtd": _r(mtd), "spending_mtd_baseline": _r(mtd_baseline), "spending_mtd_ids": mtd_ids,
            "spending_mtd_path": movements_path(**{"from": f"{current_month}-01", "to": today.isoformat(),
                                                    "direction": "debit"}),
            "savings_rate_12m": None if savings_rate_12 is None else round(savings_rate_12, 3),
            "income_12m": _r(income_12), "spending_12m": _r(spending_12),
            "pillar3a_in_12m": _r(sum(b["amount"] for b in bookings if b["_pillar"] and b["amount"] > 0
                                      and _month(b["_date"]) in last12)),
        },
        "months": month_rows,
        "categories": categories,
        "payday": payday,
        "money_left": money_left,
        "upcoming_30": upcoming_30,
        "goals": goals,
        "history": history,
        "asset_classes": active_classes,
        "yearly": yearly,
        "portfolio": portfolio_facts,
        "loans": loan_facts,
        "missing_income": missing_income,
        "spare_savings": _r(spare_savings), "spare_account": spare_account,
        "flags": {"tight_budget": tight, "has_portfolio": has_portfolio, "has_loans": bool(loan_items),
                  "has_goals": bool(goals), "has_salary": bool(payday), "has_instalment": has_instalment,
                  "has_kids": bool(customer.get("children"))},
        "booking_count": len(bookings),
    }
    facts["alerts"] = build_alerts(facts, upcoming, today)
    order = {"urgent": 0, "attention": 1, "info": 2, "good": 3}
    worst = min((order[a["severity"]] for a in facts["alerts"]), default=3)
    facts["status"] = {0: "urgent", 1: "attention"}.get(worst, "good")
    return facts


# --- Alerts ----------------------------------------------------------------------------------

def _fmt_chf(x: float) -> str:
    return f"CHF {x:,.0f}".replace(",", "'") if abs(x) >= 100 else f"CHF {x:,.2f}".replace(",", "'")


def _fmt_day(iso: str, ref: date | None = None) -> str:
    d = _d(iso)
    text = d.strftime("%a %d %b").replace(" 0", " ")
    return f"{text} {d.year}" if ref and d.year != ref.year else text


def build_alerts(f: dict, upcoming: list[dict], today: date) -> list[dict]:
    alerts: list[dict] = []
    ml = f["money_left"]

    # 1. Payment reminders (Mahnung): late fees and, eventually, debt collection.
    for u in upcoming:
        desc = u.get("description") or ""
        if re.search(r"mahnung|reminder|betreibung", desc, re.I):
            due = _d(u["due_date"])
            days = (due - today).days
            nth = re.search(r"(\d+)\.\s*Mahnung", desc)
            alerts.append({
                "id": f"reminder-{u.get('source_id')}", "severity": "urgent" if days <= 10 else "attention",
                "topic": "month", "amount": _r(u["amount_chf"]), "due_date": u["due_date"],
                "title": f"Pay the {u['payee_name']} bill",
                "simple": (f"{_fmt_chf(u['amount_chf'])} is due by {_fmt_day(u['due_date'], today)}. "
                           + (f"This is already reminder no. {nth.group(1)}. " if nth else "This is a payment reminder. ")
                           + "Paying it now avoids more fees."),
                "detail": desc,
                "action": {"label": "Review payment", "path": "/payments?tab=pending"},
            })

    # 2. Will the money last until payday?
    if f["payday"]:
        if ml["after_bills"] < 0:
            alerts.append({
                "id": "shortfall-bills", "severity": "urgent", "topic": "month", "amount": ml["after_bills"],
                "title": "Your bills are higher than your balance",
                "simple": (f"Until payday on {_fmt_day(ml['until'], today)}, {_fmt_chf(ml['bills_total'])} of bills are due, "
                           f"but your {ml['account_name']} has {_fmt_chf(ml['balance'])}."),
                "detail": "Sum of scheduled payments before the next salary vs. current balance.",
                "action": {"label": "See upcoming payments", "path": "/payments?tab=pending"},
            })
        elif ml["projected_buffer"] < 0:
            gap = -ml["projected_buffer"]
            covered = f["spare_savings"] >= 2 * gap
            alerts.append({
                "id": "shortfall-everyday", "severity": "info" if covered else "attention", "topic": "month",
                "amount": ml["projected_buffer"],
                "title": (f"{ml['account_name']} may run about {_fmt_chf(gap)} short before payday" if covered
                          else "Money could get tight before payday"),
                "simple": (f"After your bills you have {_fmt_chf(ml['after_bills'])} for {ml['days']} days. "
                           f"You usually spend about {_fmt_chf(ml['typical_everyday_per_day'])} a day on everyday things."
                           + (" Your savings accounts can easily cover the gap." if covered else "")),
                "detail": "Projection: balance − scheduled bills − typical everyday spending (last 90 days) until payday.",
                "action": ({"label": "Transfer from savings", "path": f"/payments/transfer?from={f['spare_account']}&to={ml['account_id']}&amount={round(gap, -1) + 10:.0f}"}
                           if covered else {"label": "See my spending", "path": f["kpis"]["spending_mtd_path"]}),
            })

    # 2b. Regular incoming payments that are missing this month (e.g. child support).
    for m in f["missing_income"]:
        alerts.append({
            "id": f"missing-income-{m['payer']}", "severity": "attention", "topic": "month", "amount": m["usual_amount"],
            "title": f"No payment from {m['payer']} yet this month",
            "simple": (f"You usually receive {_fmt_chf(m['usual_amount'])} from {m['payer']} every month. "
                       f"The last payment came on {_fmt_day(m['last_date'], today)}. It may be worth asking about it."),
            "detail": m["last_text"], "booking_ids": [m["last_booking_id"]],
            "action": {"label": "Show last payment", "path": movements_path(ids=m["last_booking_id"])},
        })

    # 3. Savings goals.
    for g in f["goals"]:
        if g["progress"] < 0.5:
            alerts.append({
                "id": f"goal-{g['account_id']}", "severity": "attention", "topic": "cushion", "amount": g["current"],
                "title": f"{g['account_name']}: {_fmt_chf(g['current'])} of {_fmt_chf(g['target'])}",
                "simple": (f"You're {round(g['progress'] * 100)}% there. At your current pace you'll reach it around "
                           f"{date.fromisoformat(g['eta_month'] + '-01').strftime('%B %Y')}." if g["eta_month"] else
                           f"It went down by about {_fmt_chf(-g['monthly_change_6m'])} a month recently. "
                           "That's okay when it's needed; even small, regular amounts help it grow again."
                           if g["monthly_change_6m"] < -10 else
                           "Your safety cushion is still small. Even small, regular amounts help."),
                "detail": g["label"], "action": {"label": "Open account", "path": g["path"]},
            })
        elif g["progress"] >= 1:
            alerts.append({
                "id": f"goal-{g['account_id']}", "severity": "good", "topic": "goal", "amount": g["current"],
                "title": f"Goal reached: {g['label']}",
                "simple": f"{g['account_name']} holds {_fmt_chf(g['current'])}, more than the {_fmt_chf(g['target'])} you planned.",
                "detail": g["label"], "action": {"label": "Open account", "path": g["path"]},
            })

    # 4. Instalment contracts: show the end in sight.
    for u in upcoming:
        m = re.search(r"Rate\s+(\d+)\s*/\s*(\d+)", u.get("description") or "")
        if m:
            left = int(m.group(2)) - int(m.group(1))
            alerts.append({
                "id": f"instalment-{u.get('source_id')}", "severity": "info", "topic": "month",
                "amount": _r(u["amount_chf"]), "due_date": u["due_date"],
                "title": f"{u['payee_name']}: {left} instalment{'s' if left != 1 else ''} left after this one",
                "simple": f"The next instalment of {_fmt_chf(u['amount_chf'])} is on {_fmt_day(u['due_date'], today)}. The end is in sight.",
                "detail": u.get("description"), "action": {"label": "Show payments", "path": "/payments?tab=pending"},
            })
            break

    # 5. Mortgage tranches maturing soon.
    if f["loans"]:
        for t in f["loans"]["tranches"]:
            months = t["months_to_maturity"]
            if months <= 18:
                alerts.append({
                    "id": f"mortgage-{t['loan_id']}", "severity": "urgent" if months <= 3 else "attention",
                    "topic": "mortgage", "amount": t["balance"], "due_date": t["maturity_date"],
                    "title": f"Mortgage tranche ends on {_fmt_day(t['maturity_date'], today)}",
                    "simple": (f"{t['product']} ({_fmt_chf(t['balance'])} at {t['rate']}%) ends in {months} months. "
                               "Now is a good time to look at renewal options."),
                    "detail": f"{t['loan_id']} · {t['property']}",
                    "action": {"label": "Open mortgage", "path": t["path"]},
                })

    # 6. Spending clearly above the usual pace this month.
    k = f["kpis"]
    if k["spending_mtd_baseline"] > 0 and k["spending_mtd"] > 1.25 * k["spending_mtd_baseline"] \
            and k["spending_mtd"] - k["spending_mtd_baseline"] > 200:
        diff = k["spending_mtd"] - k["spending_mtd_baseline"]
        alerts.append({
            "id": "spending-pace", "severity": "attention", "topic": "spending", "amount": _r(diff),
            "title": f"You spent {_fmt_chf(diff)} more than usual this month",
            "simple": (f"So far this month: {_fmt_chf(k['spending_mtd'])}. "
                       f"By this day you usually spend about {_fmt_chf(k['spending_mtd_baseline'])}."),
            "detail": "Compared with the same days of the last three months.",
            "action": {"label": "Show this month's payments", "path": k["spending_mtd_path"]},
        })

    # 7. Large bills in the next 14 days (only if not already covered by a shortfall alert).
    soon = [u for u in f["upcoming_30"] if _d(u["due_date"]) <= today + timedelta(days=14) and not u["to_own_account"]]
    soon_total = sum(u["amount"] for u in soon)
    if soon and not any(a["id"].startswith("shortfall") for a in alerts) and soon_total > 0.5 * ml["balance"] > 0:
        alerts.append({
            "id": "bills-soon", "severity": "info", "topic": "month", "amount": _r(soon_total),
            "title": f"{_fmt_chf(soon_total)} in bills in the next two weeks",
            "simple": f"{len(soon)} payments are due. Your balance covers them.",
            "detail": ", ".join(u["payee"] for u in soon[:4]),
            "action": {"label": "See upcoming payments", "path": "/payments?tab=pending"},
        })

    # 8. Reassurance: salary arrived, money lasts.
    p = f["payday"]
    if p and (today - _d(p["last_date"])).days <= 7:
        alerts.append({
            "id": "salary-in", "severity": "good", "topic": "month", "amount": p["last_amount"],
            "title": f"Salary received: {_fmt_chf(p['last_amount'])}",
            "simple": f"Your salary from {p['employer']} arrived on {_fmt_day(p['last_date'], today)}.",
            "detail": p["last_booking_id"], "booking_ids": [p["last_booking_id"]],
            "action": {"label": "Show booking", "path": movements_path(ids=p["last_booking_id"])},
        })
    if p and ml["projected_buffer"] >= 0 and ml["after_bills"] >= 0:
        alerts.append({
            "id": "money-lasts", "severity": "good", "topic": "month", "amount": ml["after_bills"],
            "title": "Your bills until payday are covered",
            "simple": f"After all scheduled bills, {_fmt_chf(ml['after_bills'])} remain until {_fmt_day(ml['until'], today)}.",
            "detail": "Balance − scheduled payments before the next salary.",
            "action": {"label": "See upcoming payments", "path": "/payments?tab=pending"},
        })
    return alerts


# --- A personal goal the customer set in the TrustRoom (e.g. "a sports car") -----------------------

# Everyday categories where cutting back is realistic, with a moderate share. Fixed costs are never levers.
GOAL_LEVERS = [("Eating out", 0.30), ("Shopping", 0.40), ("Leisure & travel", 0.25),
               ("Phone, internet & subscriptions", 0.20)]


def _add_months(d: date, n: int) -> str:
    y, m = divmod(d.month - 1 + n, 12)
    return f"{d.year + y:04d}-{m + 1:02d}"


def _months_until(today: date, ym: str) -> int:
    return (int(ym[:4]) - today.year) * 12 + int(ym[5:7]) - today.month


def plan_goal(goal: dict | None, facts: dict, today: date) -> dict | None:
    """Progress and a savings plan for the customer's own goal, from their real cash flow.

    capacity = average monthly (income − spending) of the last 12 full months, minus what goes into pillar 3a
    (that money is locked). Levers: realistic cuts in everyday categories, based on the last 3 months.
    """
    if not goal or not goal.get("target"):
        return None
    target = float(goal["target"])
    account = next((a for a in facts["accounts"] if a["account_id"] == goal.get("account_id")), None)
    saved = float(account["balance"]) if account else 0.0
    remaining = max(target - saved, 0.0)

    full = [m for m in facts["months"] if not m["partial"]][-12:]
    n = max(len(full), 1)
    net = sum(m["net"] for m in full) / n
    pillar = facts["kpis"].get("pillar3a_in_12m", 0.0) / n
    capacity = net - pillar

    def months_for(per_month: float) -> int | None:
        if remaining <= 0:
            return 0
        return -(-remaining // per_month) if per_month > 0 else None  # ceiling

    rows = {r["category"]: r for r in facts["categories"]["last_3_months"]["rows"]}
    levers = []
    for category, share in GOAL_LEVERS:
        row = rows.get(category)
        if not row:
            continue
        saving = round(row["monthly_avg"] * share)
        if saving >= 20:
            levers.append({"category": category, "share": share, "monthly_avg": row["monthly_avg"],
                           "saving": float(saving), "path": row["path"], "count": row["count"]})
    plan_capacity = max(capacity, 0.0) + sum(l["saving"] for l in levers)

    m_now, m_plan = months_for(capacity), months_for(plan_capacity)
    target_date = goal.get("target_date") or None
    months_left = _months_until(today, target_date) if target_date else None
    required = remaining / months_left if months_left and months_left > 0 else None

    horizon = max([x for x in (m_plan, months_left, 24) if x] + [0])
    horizon = int(min(horizon + 3, 240))
    projection = [{"month": _add_months(today, i),
                   "current": _r(min(saved + max(capacity, 0.0) * i, max(target, saved))),
                   "plan": _r(min(saved + plan_capacity * i, max(target, saved)))} for i in range(horizon + 1)]

    milestones = []
    for share in (0.25, 0.5, 0.75, 1.0):
        amount = target * share
        if saved >= amount:
            milestones.append({"share": share, "amount": _r(amount), "reached": True})
        else:
            need = amount - saved
            plan_m = -(-need // plan_capacity) if plan_capacity > 0 else None
            milestones.append({"share": share, "amount": _r(amount), "reached": False,
                               "plan_month": _add_months(today, int(plan_m)) if plan_m is not None else None})

    return {
        "name": goal.get("name") or "My goal", "kind": goal.get("kind") or "other", "target": _r(target),
        "saved": _r(saved), "remaining": _r(remaining), "progress": round(min(saved / target, 1.0), 3) if target else 0,
        "account_id": account["account_id"] if account else None, "account_name": account["name"] if account else None,
        "account_path": account["path"] if account else None,
        "shared_with": account.get("savings_goal") if account else None,
        "avg_net_12m": _r(net), "pillar3a_per_month": _r(pillar), "capacity": _r(capacity),
        "months_at_current_pace": int(m_now) if m_now is not None else None,
        "eta_current": _add_months(today, int(m_now)) if m_now is not None else None,
        "levers": levers, "plan_capacity": _r(plan_capacity),
        "months_with_plan": int(m_plan) if m_plan is not None else None,
        "eta_plan": _add_months(today, int(m_plan)) if m_plan is not None else None,
        "target_date": target_date, "months_to_target_date": months_left,
        "required_per_month": _r(required) if required is not None else None,
        "projection": projection, "milestones": milestones,
    }
