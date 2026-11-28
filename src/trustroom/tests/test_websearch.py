"""Web search for general questions: no customer data in the query, web figures only with their cited source.

A simulated Apertus and a simulated search stand in for the real ones. Run (in the container):
    docker compose run --rm trustroom python -m unittest discover -s tests -v
"""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from app import chat, llm, websearch
from app import slots as number_slots
from app.insights import build_facts
from app.profile import new_profile

from test_core import TODAY, raw_customer  # same folder (unittest discover -s tests)

RESULTS = [
    {"n": 1, "title": "Höchstabzüge Säule 3a 2026", "url": "https://www.admin.ch/x", "domain": "admin.ch",
     "snippet": "Der Steuerabzug bleibt für 2026 unverändert: maximal CHF 7'258 für Erwerbstätige mit Pensionskasse."},
    {"n": 2, "title": "Car leasing in Switzerland", "url": "https://example.ch/lease", "domain": "example.ch",
     "snippet": "A lease usually runs between 24 and 48 months, four years at most."},
]


class FakeModel:
    def __init__(self, *contents):
        self.contents, self.calls = list(contents), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        content = self.contents.pop(0) if self.contents else ""
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


class Sanitize(unittest.TestCase):
    def setUp(self):
        self.f = build_facts(raw_customer(), TODAY)  # customer "Test Person", accounts Privatkonto, Notgroschen, …

    def test_removes_everything_personal(self):
        cases = {
            "Säule 3a Maximalbetrag 2026": "Säule 3a Maximalbetrag 2026",  # years and "3a" stay
            "Test Person Notgroschen Faustregel Schweiz": "Notgroschen Faustregel Schweiz",  # a generic account name stays
            "Leasing CHF 900 Monatsrate Schweiz": "Leasing Monatsrate Schweiz",
            "Zahnarzt Rechnung Ratenzahlung Schweiz": "Rechnung Ratenzahlung Schweiz",  # a payee from the data
            "IBAN CH93 0076 2011 6238 5295 7 Bank Schweiz": "IBAN Bank Schweiz",
            "pillar 3a limit 7'258 francs 2026": "pillar 3a limit 2026",
            "Fr. 450 Franken Prämie fr 30": "Franken Prämie",  # the amounts go, the word alone is no amount
            "francais francs suisse": "francais francs suisse",  # words alone are no amounts
            '"emergency fund size rule"': "emergency fund size rule",
            "<think>hmm</think>health insurance premium reduction": "health insurance premium reduction",
        }
        for query, expected in cases.items():
            self.assertEqual(websearch.sanitize(query, self.f), expected, query)

    def test_nothing_sensible_left_means_no_search(self):
        for query in ["NONE", "none.", "", None, "Test Person", "CHF 1'482", "Patrick R Apotheke AG"]:
            self.assertIsNone(websearch.sanitize(query, self.f), query)

    def test_personal_terms_cover_the_data(self):
        terms = websearch.personal_terms(self.f)
        for t in ("Test", "Person", "Zahnarzt", "Apotheke AG", "Patrick R"):
            self.assertIn(t, terms)
        for t in ("Privatkonto", "Notgroschen", "Säule 3a"):  # generic product names
            self.assertNotIn(t, terms)

    def test_personal_account_names_and_children(self):
        f = {**self.f, "accounts": self.f["accounts"] + [{"account_id": "X", "name": "Jugendsparkonto Lina", "type": "savings", "balance": 1}],
             "customer": {**self.f["customer"], "children": [{"name": "Lina", "age": 6}]}}
        self.assertEqual(websearch.sanitize("Jugendsparkonto Lina Zins Schweiz", f), "Zins Schweiz")
        self.assertEqual(websearch.sanitize("Kinderzulage Lina Kanton Zürich", f), "Kinderzulage Kanton Zürich")


class EchoWeb(unittest.TestCase):
    """Facts from the web only as exact quotes (live, Apertus combined correct figures into wrong statements)."""

    def echo(self, key, body="", results=RESULTS):
        msg = {"key": key, "body": body, "step": None, "memories_used": [], "remember": []}
        return chat.echo_web(msg | {"key": chat._unwrap(key)}, results, {})

    def fill(self, key, body="", results=RESULTS):
        msg, slots = self.echo(key, body, results)
        return chat._fill(msg, slots)

    def test_exact_quote_carries_the_figure_and_gets_its_source(self):
        out = self.fill("The limit: «maximal CHF 7'258 für Erwerbstätige mit Pensionskasse» [2].")
        self.assertEqual(out["key"], "The limit: «maximal CHF 7'258 für Erwerbstätige mit Pensionskasse» [1].")  # the right source
        out = self.fill('A lease: "usually runs between 24 and 48 months".')
        self.assertEqual(out["key"], 'A lease: «usually runs between 24 and 48 months» [2].')
        self.assertIsNotNone(self.fill("„A lease usually runs between 24 and 48 months, four years at most“ says the source."))

    def test_quote_matching_ignores_case_marks_and_spaces(self):
        self.assertIsNotNone(self.fill("«Der steuerabzug bleibt für 2026  unverändert»."))
        self.assertIsNotNone(self.fill("«maximal CHF 7’258 für Erwerbstätige»."))

    def test_figures_outside_a_quote_are_not_taken_from_the_web(self):
        for key in ["The maximum for 2026 is CHF 7'258 [1].",            # true, but not quoted: context unknown
                    "It is CHF 7'258 or 20% of income, whichever is lower.",  # live: a wrong combination
                    "Electric cars pay zero road tax.",                    # live: "zero road tax", the source said CHF 120
                    "A lease runs four years at most."]:
            self.assertIsNone(self.fill(key), key)

    def test_made_up_or_changed_quote_is_rejected(self):
        for key in ["«maximal CHF 7'300 für Erwerbstätige» [1].",          # changed figure
                    "«Employed persons may pay up to CHF 7'258 or 20%» [1].",  # not in any source
                    "«A lease runs up to 60 months» [2]."]:
            msg, slots = self.echo(key)
            self.assertIsNone(chat._fill(msg, slots), key)
            self.assertIn("quote you wrote is not word for word", chat._problem(msg, slots, [], "", True))

    def test_citation_without_figures_stays(self):
        self.assertEqual(self.fill("Leasing is common in Switzerland [2].")["key"], "Leasing is common in Switzerland [2].")

    def test_customer_slots_untouched(self):
        msg, slots = chat.echo_web({"key": "«maximal CHF 7'258 für Erwerbstätige» and you have {left_until_payday}.",
                                    "body": "", "step": None, "memories_used": [], "remember": []}, RESULTS, {})
        self.assertIn("{left_until_payday}", msg["key"])


class QuoteOptions(unittest.TestCase):
    def test_sources_become_numbered_sentences(self):
        results = [{"n": 1, "title": "t", "url": "https://a.ch", "domain": "a.ch",
                    "snippet": "Nov 17, 2026 ... Der Steuerabzug bleibt für 2026 unverändert. Maximal CHF 7'258 für Erwerbstätige mit Pensionskasse. Kurz."},
                   {"n": 2, "title": "u", "url": "https://b.ch", "domain": "b.ch",
                    "snippet": "17.11.2025 — Selbständige ohne Pensionskasse zahlen bis CHF 36'288 ein ... weitere Details folgen hier"}]
        options = websearch.quote_options(results)
        self.assertEqual(options["1.1"]["text"], "Der Steuerabzug bleibt für 2026 unverändert.")
        self.assertEqual(options["1.2"]["text"], "Maximal CHF 7'258 für Erwerbstätige mit Pensionskasse.")
        self.assertNotIn("1.3", options)  # "Kurz." is too short to be a fact
        self.assertEqual(options["2.1"]["text"], "Selbständige ohne Pensionskasse zahlen bis CHF 36'288 ein")
        self.assertIn("[1.2] Maximal CHF 7'258", websearch.prompt_block("q", results))


class ChatWithWeb(unittest.TestCase):
    def setUp(self):
        self.f = build_facts(raw_customer(), TODAY) | {"dream": None}

    def ask(self, question, answers, profile=None, results=RESULTS, query="Säule 3a Maximalbetrag 2026", consent=True):
        """The whole way, as main.chat_endpoint runs it: the bank offers a search (nothing sent), the customer says yes
        (consent=True) for the words shown, the bank searches exactly those, Apertus answers from the results."""
        fake = FakeModel(*[json.dumps(a) if isinstance(a, dict) else a for a in answers])
        searched = []

        async def fake_search(q, language="en"):
            searched.append((q, language))
            return results

        p = profile or new_profile("CUST-T")
        offer, german = p["ui"].get("web_search", True), bool(chat.NON_ENGLISH.search(question))
        with mock.patch.multiple(llm, ENABLED=True, _client=fake, LLM_NAME="test-model"), \
                mock.patch.multiple(websearch, ENABLED=True, search=fake_search):
            first = asyncio.run(websearch.step(question, self.f, None, offer, german))
            self.assertEqual(searched, [])  # nothing leaves the bank before the customer's yes
            step = first
            if consent and first.get("consent"):
                step = asyncio.run(websearch.step(question, self.f, first["consent"]["query"], offer, german))
            out = asyncio.run(chat.answer([{"role": "user", "content": question}], self.f, p, web_step=step))
            if first.get("consent") and not out.get("web"):
                out["consent"] = first["consent"]
        return out, fake, searched

    def test_nothing_is_searched_without_a_yes(self):
        out, fake, searched = self.ask("Wie hoch ist der Maximalbetrag für die Säule 3a 2026?",
                                       ["Säule 3a Maximalbetrag 2026", self.msg("Den genauen Betrag kann ich unten im Internet nachschlagen lassen.")],
                                       consent=False)
        self.assertEqual(searched, [])
        self.assertEqual(out["consent"], {"query": "Säule 3a Maximalbetrag 2026", "kind": "web"})  # the exact words shown
        self.assertIsNone(out.get("web"))
        self.assertIn("NOT searched", fake.calls[1]["messages"][0]["content"])  # Apertus knows, and never claims a search

    def test_only_the_approved_words_are_searched_cleaned_again(self):
        f = self.f
        with mock.patch.multiple(llm, ENABLED=True), mock.patch.multiple(websearch, ENABLED=True):
            searched = []

            async def fake_search(q, language="en"):
                searched.append(q)
                return RESULTS
            with mock.patch.object(websearch, "search", fake_search):
                step = asyncio.run(websearch.step("pillar 3a?", f, "pillar 3a maximum Test Person CHF 1'482", True, False))
        self.assertEqual(searched, ["pillar 3a maximum"])  # a tampered approval loses the personal parts too
        self.assertEqual(step["web"]["query"], "pillar 3a maximum")

    def msg(self, key, body=""):
        return {"key": key, "body": body, "step": None, "memories_used": [], "remember": []}

    def test_general_question_is_answered_from_the_web_with_sources(self):
        out, fake, searched = self.ask("Wie hoch ist der Maximalbetrag für die Säule 3a 2026?",
                                       ["Säule 3a Maximalbetrag 2026", self.msg("Laut Bund gilt: «maximal CHF 7'258 für Erwerbstätige mit Pensionskasse» [1].")])
        self.assertEqual(searched, [("Säule 3a Maximalbetrag 2026", "de")])
        self.assertEqual(out["key"], "Laut Bund gilt: «maximal CHF 7'258 für Erwerbstätige mit Pensionskasse» [1].")
        self.assertTrue(out["checked"])
        self.assertEqual(out["web"]["query"], "Säule 3a Maximalbetrag 2026")
        self.assertEqual([s["domain"] for s in out["web"]["sources"]], ["admin.ch", "example.ch"])
        system = fake.calls[1]["messages"][0]["content"]
        self.assertIn("<web>", system)

    def test_picked_sentences_are_shown_word_for_word(self):
        reply = self.msg("Für Angestellte mit Pensionskasse hat sich der Betrag nicht geändert.") | {"quotes": ["1.1", "9.9", "1.1"]}
        out, _, _ = self.ask("Wie hoch ist der Maximalbetrag für die Säule 3a 2026?", ["Säule 3a Maximalbetrag 2026", reply])
        self.assertTrue(out["checked"])
        self.assertEqual([q["text"] for q in out["quotes"]], [websearch.quote_options(RESULTS)["1.1"]["text"]])  # 9.9 ignored, no repeat
        self.assertIn("7'258", out["quotes"][0]["text"])
        self.assertNotIn("7'258", out["key"])

    def test_own_words_fail_but_the_picks_are_shown(self):
        bad = self.msg("It is CHF 7'300.") | {"quotes": ["1.1"]}
        out, _, _ = self.ask("What is the pillar 3a maximum for 2026?", ["pillar 3a maximum 2026", bad, bad, bad])
        self.assertEqual(out["key"], "Here is what the sources say.")
        self.assertEqual(len(out["quotes"]), 1)
        self.assertNotIn("7'300", json.dumps(out))

    def test_the_query_that_leaves_the_bank_is_cleaned(self):
        out, _, searched = self.ask("What is the pillar 3a maximum?",
                                    ["pillar 3a maximum Test Person CHF 1'482 Privatkonto", self.msg("«maximal CHF 7'258 für Erwerbstätige» [1].")])
        self.assertEqual(searched[0][0], "pillar 3a maximum Privatkonto")  # the generic account word may stay
        self.assertEqual(out["web"]["query"], "pillar 3a maximum Privatkonto")

    def test_made_up_web_figure_is_not_shown(self):
        out, _, _ = self.ask("What is the pillar 3a maximum for 2026?",
                             ["pillar 3a maximum 2026", self.msg("It is CHF 7'500 [1]."), self.msg("It is CHF 7'500 [1]."),
                              self.msg("It is CHF 7'500 [1].")])
        self.assertNotIn("7'500", json.dumps(out))

    def test_no_search_when_switched_off_or_not_general(self):
        p = new_profile("CUST-T")
        p["ui"]["web_search"] = False
        _, fake, searched = self.ask("What is the pillar 3a maximum?", [self.msg("I can't look that up.")], profile=p)
        self.assertEqual(searched, [])
        self.assertNotIn("<web>", fake.calls[0]["messages"][0]["content"])
        out, fake, searched = self.ask("How much is left until payday?", [])  # an exact answer: no model, no search
        self.assertEqual((searched, fake.calls, out["source"]), ([], [], "facts"))

    def test_router_says_none(self):
        out, fake, searched = self.ask("Explain my spending in Shopping last month", ["NONE", self.msg("Fine.")])
        self.assertEqual(searched, [])
        self.assertIsNone(out.get("web"))

    def test_search_wins_over_a_fixed_answer(self):
        """Live: "Steuern … mit 84500 Lohn" got the fixed payday answer because of the word "Lohn"."""
        q = "Wie viel Steuern zahle ich ungefähr in Bern mit 84500 Lohn?"
        self.assertEqual(chat.detect_intent(q, self.f), "payday")
        out, fake, searched = self.ask(q, ["Steuern Bern Einkommen 84500 Franken", self.msg("Das hängt vom Einkommen und der Gemeinde ab [1].")])
        self.assertEqual(out["source"], "apertus")
        self.assertEqual(searched[0][0], "Steuern Bern Einkommen")  # the salary never leaves the bank
        self.assertNotIn("84500", json.dumps(fake.calls[0]["messages"][0]))  # the router's instructions carry no data either

    def test_price_question_is_searched(self):
        self.assertTrue(websearch.worth_asking("Was kostet ein Tesla Model Y in der Schweiz?"))
        self.assertTrue(websearch.worth_asking("Search the web: best savings account interest rates Switzerland"))
        self.assertTrue(websearch.worth_asking("Kannst du im Internet nachschauen?"))
        for own in ["How much is left until payday?", "What do I spend on average per month over the last three months?",
                    "Can I afford a CHF 900 weekend trip this month?", "Wie viel habe ich im Oktober gespart?",
                    "If I put aside CHF 200 every month, how much is that after a year?", "Which was my best month?",
                    "Was war mein bester Monat?", "How much did I spend at online shops last month?",
                    "Show me such things as rent"]:
            self.assertFalse(websearch.worth_asking(own), own)  # no extra model call for questions about own data

    def test_explicit_search_wish_reaches_the_router(self):
        _, fake, searched = self.ask("Search the web: best savings account interest rates Switzerland",
                                     ["savings account interest rates Switzerland", self.msg("Rates differ by bank [1].")])
        self.assertIn("explicitly asked for a web search", fake.calls[0]["messages"][0]["content"])
        self.assertEqual(searched[0][0], "savings account interest rates Switzerland")

    def test_apertus_always_knows_the_search_status(self):
        p = new_profile("CUST-T")
        p["ui"]["web_search"] = False
        _, fake, _ = self.ask("Can you look up the SARON rate on the internet?", [self.msg("Switch it on in the settings.")], profile=p)
        self.assertIn("switched web search off", fake.calls[0]["messages"][0]["content"])
        _, fake, _ = self.ask("Explain my shopping last month", ["NONE", self.msg("Fine.")])
        self.assertIn("Never say that you cannot search the web", fake.calls[1]["messages"][0]["content"])
        _, fake, _ = self.ask("What is the SARON rate today?", ["SARON rate today", self.msg("I found nothing.")], results=[])
        self.assertIn('searched the web for "SARON rate today" and found nothing usable', fake.calls[1]["messages"][0]["content"])

    def test_claim_of_no_web_access_is_corrected(self):
        """Live: "I can't search the web myself, but …" while the bank had searched."""
        out, fake, _ = self.ask("Can you google the pillar 3a maximum?",
                                ["pillar 3a maximum", self.msg("I can't search the web myself, but «maximal CHF 7'258 für Erwerbstätige» [1]."),
                                 self.msg("The source says «maximal CHF 7'258 für Erwerbstätige» [1].")])
        self.assertIn("the bank DID search the web for you", fake.calls[2]["messages"][-1]["content"])
        self.assertEqual(out["key"], "The source says «maximal CHF 7'258 für Erwerbstätige» [1].")
        for claim in ["I cannot search the web.", "I don't have internet access.", "Ich kann keine Internet-Suche durchführen.",
                      "Ich habe keinen Zugriff aufs Internet.", "Ich kann nicht im Internet nachschauen."]:
            self.assertTrue(chat.NO_WEB_CLAIM.search(claim), claim)
        for meta in ["I cannot provide figures myself.", "Ich kann dir keine Zahlen nennen.", "The placeholder shows it.",
                     "Ich kann keine aktuellen Preise aus dem Internet holen.", "No figures were written; the answer uses ranges."]:
            self.assertTrue(chat.NO_WEB_CLAIM.search(meta), meta)
        for fine in ["You can look up your rate in the account details.", "Rates are not set by the SNB.", "No fees apply.",
                     "You can't change the figures of last year.", "Numbers don't lie."]:
            self.assertFalse(chat.NO_WEB_CLAIM.search(fine), fine)

    def test_sources_without_checkable_figures_get_an_honest_answer(self):
        out, _, _ = self.ask("How much tax do I pay in Bern?", ["income tax Bern", self.msg("About CHF 9'999 [1]."),
                             self.msg("About CHF 9'999 [1]."), self.msg("About CHF 9'999 [1].")])
        self.assertTrue(out["key"].startswith("I found sources"))  # an English question, an English answer
        self.assertEqual(len(out["web"]["sources"]), 2)
        self.assertNotIn("9'999", json.dumps(out))

    def test_citation_digit_is_never_taken_for_a_figure(self):
        """Live: "… 150,000 km 4 [2] [4]" — the 4 of a citation had become a figure."""
        results = RESULTS + [{"n": 3, "title": "x", "url": "https://x.ch", "domain": "x.ch", "snippet": "8 years or 4 checks."},
                             {"n": 4, "title": "y", "url": "https://y.ch", "domain": "y.ch", "snippet": "Up to 150,000 km."}]
        msg, slots = chat.echo_web({"key": "Warranty: «Up to 150,000 km» [4] [2].", "body": "", "step": None,
                                    "memories_used": [], "remember": []}, results, {})
        self.assertEqual(chat._fill(msg, slots)["key"], "Warranty: «Up to 150,000 km» [4].")

    def test_results_are_cached_on_disk(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d, mock.patch.object(websearch, "CACHE_FILE", Path(d) / "c.json"):
            websearch._cache.clear()
            websearch._cache[("q", "de")] = (__import__("time").time(), RESULTS)
            websearch._save_cache()
            websearch._cache.clear()
            websearch._load_cache()
            self.assertEqual(websearch._cache[("q", "de")][1], RESULTS)
            websearch._cache.clear()

    def test_general_question_on_a_fixed_topic_gets_the_general_answer(self):
        out, _, _ = self.ask("How big should an emergency fund be in Switzerland?",
                             ["emergency fund size Switzerland", self.msg("«Ein Notgroschen sollte drei bis sechs Monatsausgaben decken» [1].")],
                             results=[{"n": 1, "title": "Notgroschen", "url": "https://www.budgetberatung.ch/n", "domain": "budgetberatung.ch",
                                       "snippet": "Ein Notgroschen sollte drei bis sechs Monatsausgaben decken."}])
        self.assertEqual(out["source"], "apertus")
        self.assertIsNotNone(out["web"])


if __name__ == "__main__":
    unittest.main()
