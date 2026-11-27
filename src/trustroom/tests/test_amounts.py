"""Amounts the way people write them (app/amounts.py)."""

import unittest

from app import amounts as a


class ParseTest(unittest.TestCase):
    def check(self, text, value, currency="CHF", rest=None):
        got = a.parse(text)
        self.assertIsNotNone(got, text)
        self.assertEqual((got.value, got.currency), (value, currency), text)
        if rest is not None:
            self.assertEqual(a.strip(text, got), rest, text)

    def test_number_words(self):
        self.check("Ich will eine zwanzigtausend Euro Kreuzfahrt", 20000, "EUR", "Ich will eine Kreuzfahrt")
        self.check("fünfundzwanzigtausend Franken", 25000)
        self.check("eine Weltreise für zweihundertfünfzigtausend", 250000, rest="eine Weltreise")
        self.check("eineinhalb Millionen Franken für ein Haus", 1500000)
        self.check("eine Million", 1000000)
        self.check("a twenty thousand euro cruise", 20000, "EUR", "a cruise")
        self.check("two hundred fifty thousand dollars", 250000, "USD")
        self.check("fünfzehnhundert Franken", 1500)
        self.check("dreitausendfünfhundert", 3500)

    def test_digits_and_currencies(self):
        self.check("eine 5000 Franken Uhr", 5000, rest="eine Uhr")
        self.check("a 5,000 dollar watch", 5000, "USD", "a watch")
        self.check("€ 20.000 für ein Auto", 20000, "EUR")
        self.check("$1,200", 1200, "USD")
        self.check("£300 shoes", 300, "GBP")
        self.check("CHF 129.90", 129.9)
        self.check("20'000.-", 20000)
        self.check("Segelboot um 80k", 80000, rest="Segelboot")
        self.check("Haus für 1,5 Mio", 1500000)
        self.check("Ziel: E-Bike, kostet etwa 3500", 3500)
        self.check("Porsche für 150000", 150000, rest="Porsche")

    def test_not_amounts(self):
        for text in ["Porsche 911 GT3 RS", "für 3 Monate", "in 12 Monaten", "10000 Bigmacs", "eine Kreuzfahrt",
                     "Ich will ein E-Bike", "iPhone 17 Pro", "Achtung", "Ich habe elf Elfen"]:
            got = a.parse(text)
            self.assertTrue(got is None or not got.explicit and text in ("Ich habe elf Elfen",), f"{text}: {got}")

    def test_counts_without_currency_are_not_explicit(self):
        got = a.parse("zehntausend Bigmacs")
        self.assertEqual(got.value, 10000)
        self.assertFalse(got.explicit)  # a count: the goal module multiplies it with the price of one

    def test_rates(self):
        a.set_rates([{"month": "2026-10", "currency": "EUR", "rate": 0.93}, {"month": "2026-11", "currency": "EUR", "rate": 0.94},
                     {"month": "2026-11", "currency": "USD", "rate": 0.79}])
        self.assertEqual(a.to_chf(20000, "EUR"), 18800.0)  # the bank's latest monthly rate
        self.assertEqual(a.rate_source(), "2026-11")
        self.assertEqual(a.to_chf(100, "CHF"), 100)


if __name__ == "__main__":
    unittest.main()
