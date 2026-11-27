"""German everyday answers, written by the code (app/basics_de.py)."""

import unittest

from app import basics_de as b

FACTS = {
    "today": "2026-11-27",
    "payday": {"next_date": "2026-12-25", "days": 28, "last_date": "2026-11-25", "last_amount": 3002.0,
               "last_booking_id": "BK-1", "employer": "Apotheke Lindenplatz AG"},
    "money_left": {"after_bills": 125.0, "per_day": 4.46, "typical_everyday_per_day": 57.93, "projected_buffer": -1500.0,
                   "bills_total": 2950.0, "until": "2026-12-25", "days": 28, "account_name": "Privatkonto"},
    "upcoming_30": [{"due_date": "2026-11-27", "payee": "Wohnbaugenossenschaft Talgut", "amount": 1640.0},
                    {"due_date": "2026-11-30", "payee": "Zahnarztpraxis Neuwiesen", "amount": 440.0},
                    {"due_date": "2026-12-23", "payee": "Assura-Basis SA", "amount": 290.0}],
    "alerts": [{"severity": "urgent", "title": "Pay the dentist", "action": {"label": "Review payment", "path": "/payments"}}],
    "months": [{"month": "2026-03", "income": 4000, "spending": 3000, "net": 1000, "partial": False, "movements_path": "/m3"},
               {"month": "2026-08", "income": 4000, "spending": 4800, "net": -800, "partial": False, "movements_path": "/m8"},
               {"month": "2026-11", "income": 3000, "spending": 2000, "net": 1000, "partial": True, "movements_path": "/m11"}],
    "goals": [], "dream": None, "portfolio": None, "loans": None,
}


class GermanTest(unittest.TestCase):
    def test_payday(self):
        r = b.answer("Wie viel bleibt mir bis zum Zahltag?", FACTS)
        self.assertEqual(r["key"], "Bis zum Zahltag am Fr 25.12. bleiben dir CHF 125 auf dem Privatkonto (28 Tage), nach allen geplanten Rechnungen.")
        self.assertIn("knapp", r["text"])
        short = {**FACTS, "money_left": {**FACTS["money_left"], "after_bills": -3353.0}}
        self.assertIn("fehlen dir auf dem Privatkonto CHF 3'353", b.answer("Wie viel bleibt mir bis zum Zahltag?", short)["key"])

    def test_bills_this_week(self):
        r = b.answer("Was ist diese Woche fällig?", FACTS)
        self.assertEqual(r["key"], "Fällig in den nächsten 7 Tagen: 2 Zahlungen, zusammen CHF 2'080.")
        self.assertIn("heute: Wohnbaugenossenschaft Talgut", r["text"])

    def test_status_is_an_answer_not_the_question(self):
        r = b.answer("Bin ich okay diesen Monat?", FACTS)  # live, Apertus returned "Bin ich diesen Monat okay?"
        self.assertEqual(r["key"], "Eine Sache braucht jetzt deine Aufmerksamkeit.")

    def test_help_before_bills(self):
        self.assertEqual(b.answer("Ich kann meine Rechnungen nicht mehr zahlen", FACTS)["intent"], "help")

    def test_salary(self):
        r = b.answer("Wann kommt mein Lohn?", FACTS)
        self.assertEqual(r["key"], "Dein nächster Lohn kommt voraussichtlich am Fr 25.12., in 28 Tagen.")

    def test_months(self):
        self.assertEqual(b.answer("In welchem Monat habe ich am meisten ausgegeben?", FACTS)["key"],
                         "2026 war der August am teuersten: CHF 4'800 ausgegeben.")
        self.assertEqual(b.answer("Was war mein bester Sparmonat?", FACTS)["key"], "2026 hast du im März am meisten gespart: CHF 1'000.")

    def test_english_and_unknown_are_left_alone(self):
        self.assertIsNone(b.answer("How much is left until payday?", FACTS))
        self.assertIsNone(b.answer("Erzähl mir einen Witz", FACTS))
        self.assertIsNone(b.answer("Wie viel habe ich für Rechnungen bezahlt?", FACTS))  # a spending question


if __name__ == "__main__":
    unittest.main()
