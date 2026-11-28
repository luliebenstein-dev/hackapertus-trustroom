"""The chat answers found weak in a live check: language, savings rate, to-dos, mortgage, payments in, terms."""
import unittest

from app import basics_de, glossary, lang, money_facts, saved, todo


def _months():
    ms = []
    for i, ym in enumerate(["2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06",
                            "2026-07", "2026-08", "2026-09", "2026-10"]):
        inc, out = 5000.0, 4000.0 + (i % 3) * 600
        ms.append({"month": ym, "partial": False, "income": inc, "spending": out, "net": inc - out,
                   "by_cat": {"Housing & energy": 1500.0}, "movements_path": f"/movements?month={ym}"})
    ms.append({"month": "2026-11", "partial": True, "income": 0.0, "spending": 300.0, "net": -300.0, "by_cat": {}, "movements_path": "/m"})
    return ms


FACTS = {"today": "2026-11-27", "months": _months(), "accounts": [],
         "alerts": [{"id": "a", "severity": "urgent", "title": "Pay the dentist bill", "step": "Pay CHF 440 now.", "action": {"label": "Review", "path": "/p"}},
                    {"id": "b", "severity": "attention", "title": "Money could get tight", "step": "Check payments."}],
         "money_left": {"account_name": "Privatkonto", "balance": 3075.0, "after_bills": 125.0},
         "payday": {"next_date": "2026-12-25"},
         "loans": {"total": 862500, "annual_interest": 8425.0, "interest_last_year": 8673.38, "interest_last_year_ids": ["b1", "b2"],
                   "tranches": [{"product": "SARON-Hypothek", "balance": 112500, "rate": 1.2, "maturity_date": "2028-03-31", "path": "/l1"},
                                {"product": "Festhypothek 8 Jahre", "balance": 350000, "rate": 0.95, "maturity_date": "2027-03-31", "path": "/l2"}]},
         "upcoming_30": []}


class Language(unittest.TestCase):
    def test_english_with_was(self):
        self.assertFalse(lang.german("What was my savings rate last year?"))
        self.assertFalse(lang.german("Send 50 to Anna"))

    def test_german(self):
        for q in ("Was muss ich heute tun?", "Wann läuft meine Festhypothek aus?", "Wie viel habe ich gespart"):
            self.assertTrue(lang.german(q), q)

    def test_dates_in_german(self):
        self.assertEqual(lang.german_dates("am Wed 31 Mar 2027 und im December 2027."), "am Mi 31.3.2027 und im Dezember 2027.")
        self.assertEqual(lang.german_dates("bis Fri 25 Dec."), "bis Fr 25.12.")
        self.assertEqual(lang.german_dates("am 5 Mar"), "am 5 Mar")  # no weekday, no year: left alone


class SavingsRate(unittest.TestCase):
    def test_last_year_english(self):
        q = "What was my savings rate last year?"
        self.assertTrue(saved.wanted(q, FACTS))
        r = saved.answer(q, FACTS, de=False)
        self.assertIn("2025", r["key"])
        self.assertIn("savings rate", r["key"])

    def test_default_twelve_months(self):
        r = saved.answer("Wie hoch ist meine Sparquote?", FACTS, de=True)
        inc, out = 12 * 5000.0, sum(m["spending"] for m in FACTS["months"][:12])
        self.assertIn(f"{(inc - out) / inc * 100:.1f}%".replace(".0%", "%"), r["key"])

    def test_percent_question(self):
        self.assertTrue(saved.wanted("Wie viel Prozent meines Einkommens spare ich?", FACTS))


class Todo(unittest.TestCase):
    def test_today(self):
        for q in ("Was muss ich heute tun?", "Was steht diese Woche an?", "What do I need to do today?", "Was ist heute dringend?"):
            self.assertTrue(todo.wanted(q, FACTS), q)

    def test_urgent_first(self):
        r = todo.answer("Was muss ich heute tun?", FACTS, de=True)
        self.assertTrue(r["key"].startswith("Zuerst das Dringende"))
        self.assertTrue(r["text"].startswith("1. Pay CHF 440 now."))


class Mortgage(unittest.TestCase):
    def test_paid_last_year(self):
        r = basics_de.answer("Wie viel Hypothekarzins habe ich letztes Jahr bezahlt?", FACTS)
        self.assertIn("CHF 8'673.38", r["key"])

    def test_maturity(self):
        r = basics_de.answer("Wann läuft meine Festhypothek aus?", FACTS)
        self.assertIn("31.3.2027", r["key"])
        self.assertIn("Festhypothek 8 Jahre", r["key"])

    def test_explanation_is_not_their_figures(self):
        self.assertIsNone(basics_de.answer("Was ist der Unterschied zwischen SARON und Festhypothek?", FACTS))

    def test_minus(self):
        r = basics_de.answer("Bin ich im Minus?", FACTS)
        self.assertTrue(r["key"].startswith("Nein"))


class Glossary(unittest.TestCase):
    def test_saron_direction(self):
        q = "Was ist der Unterschied zwischen SARON und Festhypothek?"
        self.assertTrue(glossary.wanted(q))
        r = glossary.answer(q, de=True)
        self.assertIn("Steigt der SARON, wird die Hypothek teurer", r["text"])
        self.assertIn("Steigen die Zinsen, schützt dich die Festhypothek", r["text"])

    def test_own_balance_is_not_a_definition(self):
        self.assertFalse(glossary.wanted("Was ist in meiner Säule 3a?"))
        self.assertTrue(glossary.wanted("Erkläre mir die Säule 3a"))


class Questions(unittest.TestCase):
    def test_incoming(self):
        for q in ("Hat Patrick schon bezahlt?", "Ist das Geld von Patrick Rüegg gekommen?", "Did Patrick pay this month?"):
            self.assertTrue(money_facts.incoming_wanted(q), q)

    def test_subscriptions(self):
        for q in ("Welche Abos habe ich?", "What subscriptions do I have?"):
            self.assertTrue(money_facts.subs_wanted(q), q)

    def test_housing(self):
        r = money_facts.housing("Wie viel kostet mich das Haus im Monat?", FACTS, de=True)
        self.assertIn("CHF 2'202", r["key"])  # 1'500 + 8'425 / 12


if __name__ == "__main__":
    unittest.main()


class Meaning(unittest.TestCase):
    def test_balance_is_not_after_bills(self):
        from app import chat
        from app.slots import Slot
        slots = {"balance_privatkonto": Slot("CHF 3'075", "Balance of Privatkonto today"),
                 "left_until_payday": Slot("CHF 125", "Left on Privatkonto until payday, after the scheduled bills")}
        self.assertTrue(chat.meaning_mismatch("After bills you have {balance_privatkonto} left.", slots))
        self.assertFalse(chat.meaning_mismatch("After bills you have {left_until_payday} left.", slots))
        self.assertFalse(chat.meaning_mismatch("Your balance is {balance_privatkonto}.", slots))


class YearlyProjection(unittest.TestCase):
    def test_per_year_at_six_month_average(self):
        q = "How much would I keep per year at the average of the last six full months?"
        self.assertTrue(saved.wanted(q, FACTS))
        ms = FACTS["months"][6:12]
        per_month = sum(m["net"] for m in ms) / 6
        r = saved.answer(q, FACTS, de=False)
        from app.insights import _fmt_chf
        self.assertIn(_fmt_chf(per_month * 12), r["key"])
        self.assertIn("6 months", r["key"])
