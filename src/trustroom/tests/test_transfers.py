"""Transfers: reading a sentence, the IBAN check and the safety check (app/transfers.py); price questions (websearch)."""

import unittest

from app import transfers as t
from app import websearch

IBAN_OK = "CH93 0076 2011 6238 5295 7"
IBAN_DE = "DE89 3704 0044 0532 0130 00"
RENT_IBAN = "CH09 0630 0000 0001 6941 9"

FACTS = {
    "today": "2026-11-27", "customer": {"id": "C1", "first_name": "Jana", "last_name": "Widmer"},
    "payday": {"employer": "X AG"},
    "money_left": {"account_id": "ACC-PRIV", "after_bills": 1000.0, "days": 28, "until": "2026-12-25",
                   "typical_everyday_per_day": 30.0},
}
CTX = {
    "accounts": [
        {"account_id": "ACC-PRIV", "name": "Privatkonto", "type": "current", "iban": "CH76 0888 8000 0066 3006 0", "current_balance_chf": 3000.0},
        {"account_id": "ACC-SAV", "name": "Sparkonto Notgroschen", "type": "savings", "iban": "CH84 0888 8000 0066 3117 7", "current_balance_chf": 300.0},
        {"account_id": "ACC-KID", "name": "Jugendsparkonto Lina", "type": "savings", "iban": "CH92 0888 8000 0066 3229 4",
         "current_balance_chf": 3400.0, "purpose": "Geschenke für Lina (nicht antasten)"},
    ],
    "payees": [{"name": "Wohnbaugenossenschaft Talgut", "iban": RENT_IBAN, "payments_count": 35, "last_payment_date": "2026-10-28"}],
}


def body(name, iban, amount, **extra):
    return {"payment_type": "domestic", "debit_account_id": "ACC-PRIV", "amount": amount, "currency": "CHF",
            "execution_date": "2026-11-27", "payee_name": name, "payee_iban": iban, **extra}


def kinds(result):
    return {s["kind"]: s["level"] for s in result["signals"]}


class ReadingTest(unittest.TestCase):
    def test_english_sentence_iban_ends_where_it_ends(self):
        # live: "for the" were read as part of the IBAN, which then was invalid
        got = t.parse(f"Please pay 2500 to Kevin Brown {IBAN_DE} for the customs fee")
        self.assertEqual((got["iban"], got["name"], got["amount"], got["message"]), (IBAN_DE, "Kevin Brown", 2500.0, "the customs fee"))
        self.assertEqual(t.parse("send 50 to Max Muster ch93 0076 2011 6238 5295 7")["iban"], IBAN_OK)  # typed in lowercase

    def test_full_sentence_german(self):
        got = t.parse(f"Überweise CHF 50 an Max Muster, {IBAN_OK} für die Konzerttickets")
        self.assertEqual((got["amount"], got["name"], got["iban"], got["message"]), (50.0, "Max Muster", IBAN_OK, "die Konzerttickets"))

    def test_short_forms(self):
        self.assertEqual(t.parse("schick Lisa 30.-")["amount"], 30.0)
        self.assertEqual(t.parse("schick Lisa 30.-")["name"], "Lisa")
        self.assertEqual(t.parse("Pay Sunrise GmbH 39.90")["name"], "Sunrise GmbH")
        self.assertEqual(t.parse("überweis 1'200 Fr. aufs Sparkonto")["amount"], 1200.0)

    def test_own_accounts(self):
        got = t.parse("Move 280 from Sparkonto Langfristig to Privatkonto")
        self.assertEqual((got["from_hint"], got["name"]), ("Sparkonto Langfristig", "Privatkonto"))
        # "Sparkonto" is the savings account, not the child's "Jugendsparkonto"
        self.assertEqual(t._own_account("Sparkonto", CTX["accounts"])["account_id"], "ACC-SAV")

    def test_request_or_not(self):
        self.assertTrue(t.is_request("Überweise CHF 50 an Max"))
        self.assertTrue(t.is_request("Send 20 to Anna"))
        self.assertFalse(t.is_request("Did my transfer to Sunrise arrive?"))
        self.assertFalse(t.is_request("Ich will auf einen Porsche GT3 RS sparen"))
        self.assertFalse(t.is_request("Where did my money go last month?"))
        self.assertFalse(t.is_request("What is the maximum I can pay into pillar 3a in 2026?"))  # live: became a transfer
        self.assertFalse(t.is_request("Wie viel kann ich maximal in die Säule 3a einzahlen?"))
        self.assertTrue(t.is_request("Can you send CHF 50 to Max Muster?"))

    def test_iban(self):
        self.assertTrue(t.valid_iban(IBAN_OK))
        self.assertTrue(t.valid_iban(IBAN_DE))
        self.assertFalse(t.valid_iban("CH93 0076 2011 6238 5295 8"))  # one digit off
        self.assertFalse(t.valid_iban("CH12 3456"))
        self.assertEqual(t.mask_iban(IBAN_OK), "CH93 •••• 2957")


class SafetyCheckTest(unittest.TestCase):
    def test_known_payee_is_fine(self):
        r = t.check(body("Wohnbaugenossenschaft Talgut", RENT_IBAN, 100), CTX, [], FACTS)
        self.assertEqual(r["verdict"], "ok")
        self.assertEqual(kinds(r)["known"], "ok")

    def test_scam_abroad_asks_first(self):
        r = t.check(body("Kevin Brown", IBAN_DE, 2500, message="die Zollgebühr"), CTX, [], FACTS)
        self.assertEqual(r["verdict"], "ask")
        k = kinds(r)
        self.assertEqual(k["scam"], "high")
        self.assertEqual(k["stranger"], "high")
        self.assertEqual(k["foreign"], "warn")
        self.assertEqual(r["signals"][0]["level"], "high")  # the worst first

    def test_iban_of_someone_else(self):
        r = t.check(body("Max Muster", RENT_IBAN, 50), CTX, [], FACTS)
        self.assertEqual(r["verdict"], "ask")
        self.assertEqual(kinds(r)["mismatch"], "high")
        self.assertNotIn("known", kinds(r))  # the landlord's payments don't make Max "known"

    def test_changed_bank_details(self):
        r = t.check(body("Wohnbaugenossenschaft Talgut", IBAN_OK, 1640), CTX, [], FACTS)
        self.assertEqual(kinds(r)["changed"], "high")

    def test_fake_invoice_from_a_known_company(self):
        # live: CHF 8'516.56 to Sunrise GmbH, normally CHF 49.90, almost the whole account
        history = [{"booking_id": "B1", "amount": -49.9, "counterparty_name": "Sunrise GmbH", "counterparty_iban": IBAN_OK,
                    "booking_date": "2026-11-16"}]
        r = t.check(body("Sunrise GmbH", IBAN_OK, 2900), CTX, history, FACTS)
        self.assertEqual(r["verdict"], "ask")
        self.assertEqual(kinds(r)["unusual"], "high")
        self.assertEqual(kinds(r)["everything"], "warn")

    def test_small_first_payment_only_noted(self):
        r = t.check(body("Anna Keller", IBAN_OK, 40), CTX, [], FACTS)
        self.assertEqual(r["verdict"], "careful")
        self.assertEqual(kinds(r)["new"], "warn")

    def test_not_enough_money_blocks(self):
        r = t.check(body("Wohnbaugenossenschaft Talgut", RENT_IBAN, 5000), CTX, [], FACTS)
        self.assertEqual(r["verdict"], "blocked")

    def test_payday_and_dont_touch(self):
        self.assertEqual(kinds(t.check(body("Wohnbaugenossenschaft Talgut", RENT_IBAN, 1200), CTX, [], FACTS))["payday"], "warn")
        own = {"payment_type": "account_transfer", "debit_account_id": "ACC-KID", "credit_account_id": "ACC-PRIV",
               "amount": 100, "currency": "CHF", "execution_date": "2026-11-27"}
        r = t.check(own, CTX, [], FACTS)
        self.assertEqual(kinds(r)["purpose"], "warn")
        self.assertEqual(kinds(r)["own"], "ok")


class ConfirmTest(unittest.IsolatedAsyncioTestCase):
    async def test_risky_draft_needs_the_answer(self):
        t._drafts["d1"] = {"customer_id": "C1", "body": {}, "risk": {"verdict": "ask"}, "created": 1e12}
        with self.assertRaises(t.TransferError) as e:
            await t.confirm("d1", "C1", "token", knows_recipient=False)
        self.assertEqual(e.exception.status, 409)

    async def test_blocked_and_foreign_drafts(self):
        t._drafts["d2"] = {"customer_id": "C1", "body": {}, "risk": {"verdict": "blocked"}, "created": 1e12}
        with self.assertRaises(t.TransferError):
            await t.confirm("d2", "C1", "token", knows_recipient=True)
        with self.assertRaises(t.TransferError) as e:  # another customer's draft
            await t.confirm("d2", "C2", "token", knows_recipient=True)
        self.assertEqual(e.exception.status, 410)


class PriceQuestionTest(unittest.TestCase):
    FACTS = {"customer": {"first_name": "Jana", "last_name": "Widmer"}, "accounts": [{"name": "Sparkonto", "balance": 4919.2}],
             "dream": {"name": "Tesla Model Y", "target": 44990, "saved": 4919, "remaining": 40071}}

    def test_asks_price(self):
        self.assertTrue(websearch.asks_price("Ich will jetzt auf einen Porsche GT3 RS sparen", self.FACTS))
        self.assertTrue(websearch.asks_price("What does a Porsche 911 GT3 RS cost?", self.FACTS))
        self.assertTrue(websearch.asks_price("Was kostet ein Tesla Model Y?", self.FACTS))
        self.assertFalse(websearch.asks_price("How long until my Tesla Model Y?", self.FACTS))
        self.assertFalse(websearch.asks_price("Where did my money go?", self.FACTS))

    def test_names_with_digits_are_not_figures(self):
        from app import chat
        msg = {"key": "The GT3 RS is a track car [3].", "body": "", "step": None, "memories_used": [], "remember": []}
        msg, slots = chat.echo_question(msg, "What does a Porsche 911 GT3 RS cost?", {})
        self.assertNotIn("3", [s.value for s in slots.values()])  # the 3 of "GT3" is not a figure the customer wrote
        self.assertIn("[3]", msg["key"])                           # and a citation is never echoed

    def test_model_numbers_are_not_amounts(self):
        from app import chat
        q = "Ich will jetzt auf einen Porsche 911 GT3 RS sparen. Was kostet der?"
        figures, names = chat.question_figures(q, self.FACTS)
        self.assertEqual(figures, [])                               # live, "{asked_1}" = 911 became "the price"
        self.assertIn("Porsche 911", names)
        msg = {"key": "Der Porsche 911 GT3 RS kostet ab 911.", "body": "", "step": None, "memories_used": [], "remember": []}
        msg, slots = chat.echo_question(msg, q, {})
        self.assertIsNone(chat._fill(msg, slots))                   # "911" alone is not a figure the customer gave
        msg = {"key": "Der Porsche 911 GT3 RS ist ein Rennwagen.", "body": "", "step": None, "memories_used": [], "remember": []}
        self.assertEqual(chat._fill(*chat.echo_question(msg, q, {}))["key"], "Der Porsche 911 GT3 RS ist ein Rennwagen.")
        # amounts stay figures, also in a price question
        self.assertEqual(chat.question_figures("Kostet ein Auto für CHF 40000 zu viel?", self.FACTS)[0], ["40000"])
        self.assertEqual(chat.question_figures("If I put aside CHF 200 every month, how much is that after a year?")[0], ["200"])

    def test_only_the_product_leaves_the_bank(self):
        clean = websearch.sanitize("Jana Widmer Porsche 911 GT3 RS 4919 Preis", self.FACTS, product=True)
        self.assertEqual(clean, "Porsche 911 GT3 RS Preis")  # model number kept; name and her balance removed
        self.assertEqual(websearch.sanitize("Porsche 911 GT3 RS CHF 4919 Preis", self.FACTS, product=True), "Porsche 911 GT3 RS Preis")
        self.assertEqual(websearch.sanitize("Porsche 911 Preis", self.FACTS), "Porsche Preis")  # not a price question: no numbers


if __name__ == "__main__":
    unittest.main()
