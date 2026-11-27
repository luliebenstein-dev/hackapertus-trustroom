"""Changing the savings goal in the chat (app/goalchat.py)."""

import asyncio
import unittest
from unittest import mock

from app import goalchat as g


class ParseTest(unittest.TestCase):
    def test_recognised(self):
        for text in ["Ändere mein Ziel auf einen Porsche Panamera", "Neues Ziel: Weltreise für CHF 20'000",
                     "Ab jetzt spare ich auf eine Rolex", "Mein Ziel ist jetzt ein E-Bike", "Change my goal to a Rolex",
                     "Setz mein Sparziel auf 30'000 Franken", "Lösch mein Ziel", "Mein neues Sparziel ist ein Haus"]:
            self.assertTrue(g.wants_change(text), text)
        for text in ["Wie lange bis zu meinem Ziel?", "Was kostet ein Porsche Panamera?", "Wo ging mein Geld hin?",
                     "Überweise CHF 50 an Max"]:
            self.assertFalse(g.wants_change(text), text)

    def test_name_amount_date(self):
        self.assertEqual(g.parse("Ändere mein Ziel auf einen Porsche Panamera"),
                         {"name": "Porsche Panamera", "amount": None, "target_date": None})
        self.assertEqual(g.parse("Neues Ziel: Weltreise für CHF 20'000 bis Juni 2028"),
                         {"name": "Weltreise", "amount": 20000.0, "target_date": "2028-06"})
        self.assertEqual(g.parse("Ab jetzt spare ich auf eine Rolex Submariner.")["name"], "Rolex Submariner")
        self.assertEqual(g.parse("Change my goal to a new e-bike for 3000 CHF")["name"], "E-bike")
        only_amount = g.parse("Setz mein Sparziel auf 30'000 Franken")
        self.assertEqual((only_amount["name"], only_amount["amount"]), (None, 30000.0))
        self.assertEqual(g.parse("Lösch mein Ziel"), {"remove": True})


FACTS = {"today": "2026-11-27", "accounts": [{"account_id": "ACC-SAV", "name": "Sparkonto", "type": "savings", "balance": 4919.0,
                                              "path": "/accounts/ACC-SAV", "savings_goal": None}],
         "months": [], "kpis": {"pillar3a_in_12m": 0}, "categories": {"last_3_months": {"rows": []}}}


class ChangeTest(unittest.TestCase):
    def run_change(self, text, goal):
        profile = {"goal": goal, "focus": [], "log": []}
        with mock.patch.object(g, "look_up", mock.AsyncMock(return_value=None)), mock.patch.object(g.profiles, "log"):
            out = asyncio.run(g.change(text, FACTS, profile, {"ACC-SAV"}))
        return out, profile

    def test_replaces_the_old_goal_keeps_icon_and_account(self):
        old = {"name": "Tesla Model Y", "kind": "car", "target": 44990, "target_date": "2030-01", "account_id": "ACC-SAV"}
        out, profile = self.run_change("Neues Ziel: Weltreise für CHF 20'000", old)
        self.assertEqual(profile["goal"], {"name": "Weltreise", "kind": "car", "target": 20000.0, "target_date": None, "account_id": "ACC-SAV"})
        self.assertTrue(out["room_changed"])
        self.assertIn("«Tesla Model Y» ist entfernt", out["text"])

    def test_without_a_price_the_old_amount_stays(self):
        old = {"name": "Tesla Model Y", "kind": "car", "target": 44990, "target_date": None, "account_id": "ACC-SAV"}
        _, profile = self.run_change("Ändere mein Ziel auf ein Segelboot", old)
        self.assertEqual((profile["goal"]["name"], profile["goal"]["target"]), ("Segelboot", 44990.0))

    def test_no_amount_no_old_goal_asks(self):
        out, profile = self.run_change("Neues Ziel: Segelboot", None)
        self.assertIsNone(profile["goal"])
        self.assertFalse(out.get("room_changed"))

    def test_remove(self):
        out, profile = self.run_change("Lösch mein Ziel", {"name": "Tesla Model Y", "kind": "car", "target": 1, "account_id": None})
        self.assertIsNone(profile["goal"])
        self.assertTrue(out["room_changed"])


if __name__ == "__main__":
    unittest.main()
