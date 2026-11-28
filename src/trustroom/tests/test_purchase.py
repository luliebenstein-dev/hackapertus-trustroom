"""What a thing costs, whether the customer can afford it, how to save for it (app/purchase.py)."""

import unittest
from unittest import mock

from app import purchase as p

PANAMERA = [
    {"url": "https://configurator.porsche.com/de-CH/model-start/dealer/16", "title": "Model Overview Panamera | Porsche Car Configurator",
     "text": "Panamera 4 E-Hybrid Ab CHF 151’200.00 inkl. MwSt."},
    {"url": "https://www.autouncle.ch/de-ch/gebrauchtwagen/Porsche/Panamera", "title": "Porsche Panamera Occasion | Preise ab 17.000 CHF - AutoUncle",
     "text": "Finde 99 geprüfte Porsche Panamera Occasionen mit Preisen von 17.000 CHF bis 175.130 CHF."},
    {"url": "https://cars.konstantin.swiss/marke/porsche/panamera", "title": "Porsche Panamera kaufen oder leasen ab CHF 59’700",
     "text": "Leasing ab CHF 1’290 / Monat. Aktuell 6 Porsche Panamera an Lager."},
    {"url": "https://www.example.ch/porsche-911", "title": "Porsche 911 ab CHF 140’000", "text": "Der Elfer."},
]

FACTS = {
    "today": "2026-11-27",
    "kpis": {"liquidity": 13439.0, "avg_monthly_spending_3m": 5400.0},
    "accounts": [{"account_id": "ACC-SAV", "name": "Sparkonto", "type": "savings", "balance": 4919.0}],
}


class ExtractTest(unittest.TestCase):
    def test_prices_of_the_product(self):
        got = {(x["kind"], x["value"], x["domain"]) for x in p.extract("Porsche Panamera", PANAMERA)}
        self.assertIn(("new", 151200.0, "configurator.porsche.com"), got)   # the maker's configurator: a new price
        self.assertIn(("used", 17000.0, "autouncle.ch"), got)
        self.assertIn(("?", 59700.0, "cars.konstantin.swiss"), got)
        values = {v for _, v, _ in got}
        self.assertNotIn(1290.0, values)      # a leasing rate per month is not a price
        self.assertNotIn(140000.0, values)    # a page about a different model

    def test_quote_is_the_sentence_with_the_price(self):
        new = next(x for x in p.extract("Porsche Panamera", PANAMERA) if x["kind"] == "new")
        self.assertIn("151’200", new["text"])

    def test_discounts_are_not_prices(self):
        results = [{"url": "https://www.apple.com/chde/iphone/", "title": "iPhone 17 kaufen - Apple (CH)",
                    "text": "Erhalte CHF 30.– bis CHF 835.– Rabatt auf ein neues iPhone 17 Pro, wenn du eintauschst."},
                   {"url": "https://www.toppreise.ch/x", "title": "Apple iPhone 17 Pro 256 GB", "text": "Bester Preis: 1'249.– bei Digitec."}]
        values = [x["value"] for x in p.extract("iPhone 17 Pro", results)]
        self.assertEqual(values, [1249.0])    # Swiss shop notation "1'249.–"; the trade-in credits are dropped

    def test_model_number_must_match(self):
        results = [{"url": "https://shop.example.ch/a", "title": "iPhone 16 Pro", "text": "Jetzt CHF 999.–"}]
        self.assertEqual(p.extract("iPhone 17 Pro", results), [])


class AffordTest(unittest.TestCase):
    def test_verdicts(self):
        self.assertEqual(p.afford(151200, FACTS)["verdict"], "no")
        self.assertEqual(round(p.afford(151200, FACTS)["missing"]), 151200 + 16200 - 13439)
        self.assertEqual(p.afford(5000, FACTS)["verdict"], "tight")       # payable, but the reserve would be gone
        rich = {**FACTS, "kpis": {"liquidity": 200000.0, "avg_monthly_spending_3m": 5400.0}}
        self.assertEqual(p.afford(151200, rich)["verdict"], "yes")


class RecogniseTest(unittest.TestCase):
    def test_wanted(self):
        with mock.patch.object(p.websearch, "ENABLED", True), mock.patch.object(p.llm, "ENABLED", True):
            self.assertTrue(p.wanted("suche raus wie viel ein orsche panamera kostet und ob ich ihn mir leisten kann", FACTS))
            self.assertTrue(p.wanted("Kann ich mir einen Porsche Macan leisten?", FACTS))
            self.assertFalse(p.wanted("Where did my money go?", FACTS))
            self.assertFalse(p.wanted("If I put aside CHF 200 every month, how much is that after a year?", FACTS))
        # a price they name themselves: worked out by the bank, also without search or Apertus
        self.assertTrue(p.wanted("Can I afford a CHF 80 dinner?", FACTS))
        self.assertEqual(p.given_price("Kann ich mir einen Fernseher für 2'500 Franken leisten?"), 2500.0)
        self.assertEqual(p.given_price("Can I afford a CHF 80 dinner?"), 80.0)
        self.assertEqual(p.given_price("Schuhe für CHF 129.90?"), 129.9)
        self.assertEqual(p.given_price("CHF 25000.0"), 25000.0)
        self.assertEqual(p.given_price("17.000 CHF"), 17000.0)

    def test_small_things_count_against_the_month(self):
        facts = {**FACTS, "payday": {"employer": "X"}, "money_left": {"after_bills": 5364.0, "until": "2026-12-25", "days": 28,
                                                                        "typical_everyday_per_day": 88.0}}
        a = p.afford(80, facts)
        self.assertEqual((a["mode"], a["verdict"]), ("month", "yes"))  # live, Apertus said "no" to this dinner
        tight = {**facts, "money_left": {**facts["money_left"], "after_bills": 125.0}}
        self.assertEqual(p.afford(120, tight)["verdict"], "tight")
        self.assertEqual(p.afford(949, tight)["verdict"], "no")
        self.assertEqual(p.afford(151200, facts)["mode"], "assets")   # big things: savings and a reserve

    def test_product_from_the_query(self):
        q = "suche raus wie viel ein orsche panamera kostet"
        self.assertEqual(p.product_of("Porsche Panamera Preis Schweiz", q), "Porsche Panamera")  # Apertus fixed the typo
        self.assertIsNone(p.product_of("Tesla Model Y Preis Schweiz", q))                       # not what they asked about
        self.assertIsNone(p.product_of(None, q))


class TextRepairTest(unittest.TestCase):
    def test_wrongly_decoded_snippets_are_repaired(self):
        # live: quotes in the chat read "MÃ¶glichkeit" and "Â·"
        self.assertEqual(p.websearch.fix_text("Leasing bietet eine MÃ¶glichkeit, ein Auto zu nutzen"), "Leasing bietet eine Möglichkeit, ein Auto zu nutzen")
        self.assertEqual(p.websearch.fix_text("Â· In diesem Artikel erfahren Sie alles Ã¼ber Leasing"), "· In diesem Artikel erfahren Sie alles über Leasing")
        self.assertEqual(p.websearch.fix_text("Die Ratenhöhe hängt ab"), "Die Ratenhöhe hängt ab")  # fine text stays


class GoalAccountTest(unittest.TestCase):
    def test_never_a_childs_account_nor_the_emergency_fund(self):
        # live: Daniela's goal counted her daughter's "nicht antasten" account
        facts = {"accounts": [{"account_id": "ACC-KID", "name": "Jugendsparkonto Lina", "type": "savings", "balance": 3470.0},
                              {"account_id": "ACC-SAV", "name": "Sparkonto Notgroschen", "type": "savings", "balance": 284.0}]}
        self.assertIsNone(p._goal_account(facts, {}))
        facts["accounts"].append({"account_id": "ACC-LT", "name": "Sparkonto Langfristig", "type": "savings", "balance": 100.0})
        self.assertEqual(p._goal_account(facts, {}), "ACC-LT")


class FastTest(unittest.TestCase):
    """Without Apertus: the product from the question, the amount the customer names, the name as the sources write it."""

    def test_product_from_the_question(self):
        cases = {"Was kostet ein BMW X5?": "BMW X5",  # live 90 s via Apertus, because "BMW" was too short a word
                 "suche raus wie viel ein orsche panamera kostet und ob ich ihn mir leisten kann": "Orsche Panamera",
                 "Kann ich mir einen Porsche Macan leisten?": "Porsche Macan",
                 "Was kostet ein iPhone 17 Pro und kann ich es mir leisten?": "iPhone 17 Pro",
                 "How much is a Rolex Submariner?": "Rolex Submariner",
                 "Ich will auf eine Vespa sparen": "Vespa"}
        for question, product in cases.items():
            self.assertEqual(p.product_from_question(question), product, question)
        self.assertIsNone(p.product_from_question("Wie viel habe ich diesen Monat ausgegeben?"))

    def test_typos_are_fixed_from_the_sources(self):
        results = [{"title": "Porsche Panamera kaufen - AutoScout24", "text": "", "url": "https://x"},
                   {"title": "Model Overview Panamera | Porsche", "text": "", "url": "https://y"}]
        self.assertEqual(p.canonical("Orsche Panamera", results), "Porsche Panamera")
        self.assertEqual(p.canonical("Bmw X5", [{"title": "BMW X5 Neuwagen", "text": "", "url": "https://z"}]), "BMW X5")

    def test_named_amounts_without_chf(self):
        cases = {"Ändere mein Ziel auf einen Porsche für 150000": 150000, "Neues Ziel: Segelboot um 80k": 80000,
                 "Kann ich mir ein Auto für 30'000 leisten?": 30000, "Preis: 2500": 2500, "eine Weltreise für 1.5 Mio": 1500000,
                 "Ziel: E-Bike, kostet etwa 3500": 3500}
        for text, value in cases.items():
            self.assertEqual(p.given_price(text), value, text)
        for text in ["Porsche 911 GT3 RS", "für 3 Monate", "in 12 Monaten", "Mein Ziel sind 10000 Bigmacs"]:
            self.assertIsNone(p.given_price(text), text)  # model numbers, durations and counts aren't prices


if __name__ == "__main__":
    unittest.main()
