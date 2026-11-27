"""Tests for the deterministic core: facts, alerts, layout, adaptation and the LLM number guard.

Run (in the container, which has all dependencies):
    docker compose run --rm trustroom python -m unittest discover -s tests -v
"""

import unittest
from datetime import date, timedelta

from app.adapt import apply_events, resolve, room_layout, suggestions
from app.insights import build_facts, categorise, parse_chf_amount
from app.llm import keyword_interpretation, numbers_are_grounded, template_headline
from app.profile import apply_answers, mode_of, new_profile, suggested_from_data

TODAY = date(2026, 11, 27)


def booking(i, day, amount, name, ttype="debit_card", account="ACC-PRIV", text=None, iban=None, balance=1000.0):
    return {"booking_id": f"BK-{i:05d}", "account_id": account, "booking_date": day.isoformat(), "amount": amount,
            "counterparty_name": name, "counterparty_iban": iban, "transaction_type": ttype,
            "booking_text": text or name, "balance_after": balance}


def raw_customer(tight=True):
    """Six months of a small household: salary, child support (missing this month), rent, groceries."""
    bookings, i, bal = [], 0, 1500.0
    for back in range(6, 0, -1):
        first = (TODAY.replace(day=1) - timedelta(days=30 * back)).replace(day=1)
        for d, amount, name, ttype, text in [
            (25, 3000.0, "Apotheke AG", "salary", "Lohn"),
            (5, 1050.0, "Patrick R", "incoming_transfer", "Unterhalt"),
            (1, -1640.0, "Wohnbau Talgut", "standing_order", "Miete"),
            (10, -900.0 if tight else -300.0, "Migros", "debit_card", "Migros Winterthur"),
            (15, -600.0, "Coop", "debit_card", "Coop"),
        ]:
            bal += amount
            i += 1
            bookings.append(booking(i, first.replace(day=d), amount, name, ttype, text=text, balance=bal))
    i += 1
    bookings.append(booking(i, TODAY.replace(day=25), 3000.0, "Apotheke AG", "salary", text="Lohn", balance=bal + 3000))
    accounts = [
        {"account_id": "ACC-PRIV", "name": "Privatkonto", "type": "current", "iban": "CH01", "current_balance": 2000.0,
         "current_balance_chf": 2000.0, "opening_balance": 1500.0, "savings_goal": None, "purpose": ""},
        {"account_id": "ACC-SAV", "name": "Notgroschen", "type": "savings", "iban": "CH02", "current_balance": 300.0,
         "current_balance_chf": 300.0, "opening_balance": 300.0, "savings_goal": "Notgroschen CHF 3'000", "purpose": ""},
    ]
    upcoming = [
        {"due_date": "2026-11-30", "debit_account_id": "ACC-PRIV", "type": "qr_bill", "payee_name": "Zahnarzt",
         "amount": 440.0, "currency": "CHF", "amount_chf": 440.0, "description": "Rechnung – 2. Mahnung", "source_id": "PAY-1"},
        {"due_date": "2026-12-07", "debit_account_id": "ACC-PRIV", "type": "direct_debit", "payee_name": "Ratenwerk Finanz AG",
         "amount": 77.8, "currency": "CHF", "amount_chf": 77.8, "description": "Ratenvertrag, Rate 21/24", "source_id": "PAY-2"},
    ]
    return {
        "customer": {"customer_id": "CUST-T", "first_name": "Test", "last_name": "Person"},
        "accounts": {"items": accounts}, "bookings": bookings, "upcoming": {"items": upcoming},
        "portfolio": {"total_value_chf": 0.0, "allocation": {}}, "performance": {"points": []},
        "loans": {"items": [], "total_balance_chf": 0.0}, "system": {"today": TODAY.isoformat()},
    }


class Facts(unittest.TestCase):
    def setUp(self):
        self.f = build_facts(raw_customer(), TODAY)

    def test_categorise(self):
        self.assertEqual(categorise({"counterparty_name": "Migros Take Away", "transaction_type": "debit_card"}), "Eating out")
        self.assertEqual(categorise({"counterparty_name": "Migros", "transaction_type": "debit_card"}), "Groceries")
        self.assertEqual(categorise({"counterparty_name": "x", "transaction_type": "atm"}), "Cash withdrawals")
        self.assertEqual(parse_chf_amount("Notgroschen CHF 3'000 aufbauen"), 3000.0)

    def test_reminder_is_urgent_and_traceable(self):
        reminder = next(a for a in self.f["alerts"] if a["id"].startswith("reminder"))
        self.assertEqual(reminder["severity"], "urgent")
        self.assertEqual(self.f["status"], "urgent")
        self.assertTrue(reminder["action"]["path"].startswith("/payments"))

    def test_money_left_is_balance_minus_bills(self):
        ml = self.f["money_left"]
        self.assertEqual(ml["until"], "2026-12-25")
        self.assertAlmostEqual(ml["after_bills"], 2000.0 - 440.0 - 77.8, places=2)

    def test_missing_regular_income(self):
        self.assertEqual([m["payer"] for m in self.f["missing_income"]], ["Patrick R"])

    def test_category_rows_link_to_bookings(self):
        rows = self.f["categories"]["last_month"]["rows"]
        groceries = next(r for r in rows if r["category"] == "Groceries")
        self.assertEqual(groceries["total"], 1500.0)
        self.assertEqual(len(groceries["booking_ids"]), 2)
        self.assertIn("/movements?ids=", groceries["path"])

    def test_tight_budget_and_suggestions(self):
        self.assertTrue(self.f["flags"]["tight_budget"])
        s = suggested_from_data(self.f)
        self.assertEqual(s["view"], "calm")
        self.assertIn("month", s["focus"])


class LayoutAndAdaptation(unittest.TestCase):
    def setUp(self):
        self.f = build_facts(raw_customer(), TODAY)
        self.p = new_profile("CUST-T")
        apply_answers(self.p, {"view": "calm", "focus": ["month"], "tone": "reassuring"}, None)

    def test_simple_layout(self):
        layout = room_layout(self.p, self.f)
        ids = [m["id"] for m in layout["modules"]]
        self.assertEqual(layout["mode"], "simple")
        self.assertEqual(ids[0], "status")
        self.assertIn("support", ids)  # free counselling stays visible when money is tight
        self.assertNotIn("cashflow", ids)  # too detailed for the simple view, offered under "more"
        self.assertIn("cashflow", [m["id"] for m in layout["unavailable"]])

    def test_detail_requests_lead_to_suggestion_then_change(self):
        apply_events(self.p, [{"kind": "expand", "module": "money_left", "detail": True}] * 3)
        self.assertEqual([s["id"] for s in suggestions(self.p)], ["more-detail"])
        resolve(self.p, "more-detail", True)
        self.assertEqual(mode_of(self.p["detail"]), "balanced")
        self.assertEqual(self.p["log"][0]["kind"], "learned")

    def test_declined_suggestion_is_not_repeated(self):
        apply_events(self.p, [{"kind": "expand", "module": "money_left", "detail": True}] * 3)
        resolve(self.p, "more-detail", False)
        apply_events(self.p, [{"kind": "expand", "module": "money_left", "detail": True}] * 3)
        self.assertEqual(suggestions(self.p), [])
        self.assertEqual(mode_of(self.p["detail"]), "simple")

    def test_used_modules_move_up_with_reason(self):
        before = room_layout(self.p, self.f)
        self.assertNotIn("goals", [m["id"] for m in before["modules"]])  # starts under "more"
        apply_events(self.p, [{"kind": "trace", "module": "goals"}] * 6)
        layout = room_layout(self.p, self.f)
        self.assertIn("goals", [m["id"] for m in layout["modules"]])  # frequent use earns a visible slot
        goals = next(m for m in layout["modules"] if m["id"] == "goals")
        self.assertIn("often", goals["reason"])

    def test_hide(self):
        apply_events(self.p, [{"kind": "hide", "module": "upcoming"}])
        self.assertNotIn("upcoming", [m["id"] for m in room_layout(self.p, self.f)["modules"]])


class Language(unittest.TestCase):
    def test_number_guard(self):
        source = '{"after_bills_chf": 125, "payday": "Fri 25 Dec", "days": 28}'
        self.assertTrue(numbers_are_grounded("You have CHF 125 left for 28 days, until 25 Dec.", source))
        self.assertFalse(numbers_are_grounded("You have CHF 1'250 left.", source))
        self.assertFalse(numbers_are_grounded("Save 10% more.", source))

    def test_template_headline_uses_facts(self):
        f = build_facts(raw_customer(), TODAY)
        text = template_headline(f, "reassuring")
        self.assertIn("Zahnarzt", text)
        self.assertTrue(numbers_are_grounded(text, text))

    def test_keyword_interpretation(self):
        i = keyword_interpretation("Numbers stress me out, I just want to get through the month")
        self.assertEqual(i["detail"], "simpler")


if __name__ == "__main__":
    unittest.main()
