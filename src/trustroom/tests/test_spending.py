"""Spending and income questions, answered exactly from the bookings (app/spending.py)."""

import unittest

from app import spending as s


def month(ym, spending, income, by_cat, partial=False):
    return {"month": ym, "spending": spending, "income": income, "net": income - spending, "by_cat": by_cat,
            "partial": partial, "movements_path": f"/movements?from={ym}-01"}


MONTHS = [month(f"2025-{m:02d}", 4000, 5000, {"Eating out": 300, "Groceries": 800, "Housing & energy": 1500}) for m in range(1, 13)]
MONTHS += [month(f"2026-{m:02d}", 5000, 5800, {"Eating out": 600, "Groceries": 900, "Housing & energy": 1500, "Shopping": 500})
           for m in range(1, 11)]
MONTHS += [month("2026-11", 3000, 5800, {"Eating out": 200, "Groceries": 700}, partial=True)]
ROWS = [{"category": "Eating out", "total": 600, "monthly_avg": 600, "path": "/movements?ids=E"},
        {"category": "Shopping", "total": 500, "monthly_avg": 500, "path": "/movements?ids=S"}]
FACTS = {"today": "2026-11-27", "months": MONTHS, "fixed_monthly": 2500.0,
         "kpis": {"spending_mtd": 3000.0, "spending_mtd_baseline": 2600.0, "spending_mtd_path": "/movements?mtd"},
         "categories": {k: {"label": "2026-10", "rows": ROWS} for k in ("last_month", "last_3_months", "last_12_months")}}


class RecogniseTest(unittest.TestCase):
    def test_wanted(self):
        for q in ["Wie viel habe ich diesen Monat ausgegeben?", "Wofür gebe ich am meisten aus?", "Was kostet mich die Kita?",
                  "How much did I spend on eating out?", "Wie hoch sind meine Fixkosten?", "Wo kann ich sparen?"]:
            self.assertTrue(s.wanted(q), q)
        for q in ["Was kostet ein Porsche Panamera?", "Wie lange bis zu meinem Ziel?", "Überweise CHF 50 an Max"]:
            self.assertFalse(s.wanted(q), q)


class AnswerTest(unittest.TestCase):
    def ask(self, q):
        return s.answer(q, FACTS)

    def test_periods(self):
        self.assertEqual(self.ask("Wie viel habe ich diesen Monat ausgegeben?")["key"], "Ausgegeben im November 2026 bis heute: CHF 3'000.")
        self.assertEqual(self.ask("Wie viel habe ich letzten Monat ausgegeben?")["key"], "Ausgegeben im Oktober 2026: CHF 5'000.")
        self.assertEqual(self.ask("Wie viel habe ich im März 2025 ausgegeben?")["key"], "Ausgegeben im März 2025: CHF 4'000.")
        self.assertIn("CHF 15'000", self.ask("Wie viel habe ich in den letzten 3 Monaten ausgegeben?")["key"])
        self.assertIn("CHF 48'000", self.ask("How much did I spend last year?")["key"])

    def test_category_plural_and_usual(self):
        r = self.ask("Was gebe ich im Schnitt für Restaurants aus?")  # "Restaurants": the category, live it was missed
        self.assertTrue(r["key"].startswith("Auswärts essen in den letzten 12 Monaten"), r["key"])
        self.assertIn("CHF 6'600", r["key"])                         # Nov–Dec 2025 at 300 + Jan–Oct 2026 at 600

    def test_biggest_uses_twelve_months_for_habits(self):
        r = self.ask("Wofür gebe ich am meisten aus?")
        self.assertIn("in den letzten 12 Monaten", r["key"])
        self.assertIn("Wohnen & Energie", r["key"])

    def test_compare_this_month(self):
        r = self.ask("Habe ich diesen Monat mehr ausgegeben als sonst?")
        self.assertEqual(r["key"], "Diesen Monat bisher CHF 3'000: CHF 400 mehr als sonst bis zu diesem Tag.")

    def test_more_out_than_in(self):
        facts = {**FACTS, "months": MONTHS[:-2] + [month("2026-10", 6000, 5800, {"Groceries": 6000}), MONTHS[-1]]}
        self.assertIn("CHF 200 mehr ausgegeben als eingenommen", s.answer("Wie viel habe ich letzten Monat ausgegeben?", facts)["text"])

    def test_fixed_costs_and_saving(self):
        self.assertEqual(self.ask("Wie hoch sind meine Fixkosten?")["key"], "Deine Fixkosten: rund CHF 2'500 im Monat.")
        r = self.ask("Wo kann ich sparen?")
        self.assertIn("CHF 380", r["key"])                           # 30% of 600 + 40% of 500
        self.assertTrue(r["links"])

    def test_income(self):
        self.assertEqual(self.ask("Wie viel habe ich letztes Jahr eingenommen?")["key"], "Eingenommen im Jahr 2025: CHF 60'000.")


if __name__ == "__main__":
    unittest.main()
