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
        for text in ["Ich will mein Ziel auf einen Porsche Panamera ändern", "Kannst du mein Ziel auf eine Rolex ändern?",
                     "Mach die Weltreise zu meinem Ziel", "Vespa als neues Ziel", "Ziel: E-Bike für 3500 CHF",
                     "Mein Ziel sind 10000 Bigmacs, geht das?", "Kannst du mein Ziel ändern?"]:
            self.assertTrue(g.wants_change(text), text)
        for text in ["Wie lange bis zu meinem Ziel?", "Was kostet ein Porsche Panamera?", "Wo ging mein Geld hin?",
                     "Überweise CHF 50 an Max", "Wann erreiche ich mein Ziel?", "Wie viel fehlt noch bis zum Ziel?"]:
            self.assertFalse(g.wants_change(text), text)

    def test_name_amount_date(self):
        pick = lambda d: {k: d[k] for k in ("name", "amount", "target_date")}  # noqa: E731
        self.assertEqual(pick(g.parse("Ändere mein Ziel auf einen Porsche Panamera")),
                         {"name": "Porsche Panamera", "amount": None, "target_date": None})
        self.assertEqual(pick(g.parse("Neues Ziel: Weltreise für CHF 20'000 bis Juni 2028")),
                         {"name": "Weltreise", "amount": 20000.0, "target_date": "2028-06"})
        # live: the whole sentence had become the name ("Sind 10000 Bigmacs, geht das")
        big = g.parse("Mein Ziel sind 10000 Bigmacs, geht das?")
        self.assertEqual((big["name"], big["quantity"], big["item"]), ("10'000 Bigmacs", 10000, "Bigmacs"))
        self.assertEqual(g.parse("Ich will mein Ziel auf einen Porsche Panamera ändern")["name"], "Porsche Panamera")
        self.assertEqual(g.parse("Mach die Weltreise zu meinem Ziel")["name"], "Weltreise")
        self.assertEqual(g.parse("Vespa als neues Ziel")["name"], "Vespa")
        self.assertEqual(g.parse("Ich will jetzt lieber auf ein Motorrad sparen statt auf den Tesla")["name"], "Motorrad")
        self.assertIsNone(g.parse("Kannst du mein Ziel ändern?")["name"])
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
