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
    def echo(self, key, body=""):
        msg = {"key": key, "body": body, "step": None, "memories_used": [], "remember": []}
        return chat.echo_web(msg, RESULTS, {})

    def test_cited_figure_from_its_source_is_accepted(self):
        msg, slots = self.echo("The maximum for 2026 is CHF 7'258 [1].")
        filled = chat._fill(msg, slots)
        self.assertEqual(filled["key"], "The maximum for 2026 is CHF 7'258 [1].")
        msg, slots = self.echo("A lease runs between 24 and 48 months, four years at most [2].")
        self.assertIsNotNone(chat._fill(msg, slots))

    def test_figure_without_citation_or_not_in_the_source_is_rejected(self):
        for key in ["The maximum for 2026 is CHF 7'300 [1].",        # not what the source says
                    "The maximum for 2026 is CHF 7'300.",            # in no source at all
                    "A lease runs up to 60 months [2].",
                    "The maximum is CHF 7'258 [2].",                 # cites the wrong source
                    "The maximum is CHF 7'258 [9]."]:                # no such source
            msg, slots = self.echo(key)
            self.assertIsNone(chat._fill(msg, slots), key)

    def test_percent_with_a_space(self):
        results = RESULTS + [{"n": 3, "title": "SNB", "url": "https://www.snb.ch/x", "domain": "snb.ch",
                              "snippet": "The SNB policy rate is 0% since June."}]
        msg, slots = chat.echo_web({"key": "The policy rate is 0 % right now.", "body": "", "step": None,
                                    "memories_used": [], "remember": []}, results, {})
        self.assertEqual(chat._fill(msg, slots)["key"], "The policy rate is 0 % right now [3].")
        self.assertIn("%", chat.direct_figures({"key": "It is low %.", "body": "", "step": None}))

    def test_uncited_figure_gets_its_source_added(self):
        """Live, Apertus never wrote citations: the source is added where its figures come from."""
        msg, slots = self.echo("The maximum for 2026 is CHF 7'258.", "A lease runs four years at most.")
        filled = chat._fill(msg, slots)
        self.assertEqual(filled["key"], "The maximum for 2026 is CHF 7'258 [1].")
        self.assertEqual(filled["body"], "A lease runs four years at most [2].")

    def test_number_word_in_a_sentence_about_own_figures_cites_nothing(self):
        own = {"out_last_3m_avg": number_slots.Slot("CHF 5'396", "Money out, average per month over the last 3 full months")}
        msg, slots = chat.echo_web({"key": "A lease runs four years at most.", "body": "Over the last four months you spent {out_last_3m_avg}.",
                                    "step": None, "memories_used": [], "remember": []}, RESULTS, own)
        filled = chat._fill(msg, slots)
        self.assertEqual(filled["key"], "A lease runs four years at most [2].")
        self.assertEqual(filled["body"], "Over the last four months you spent CHF 5'396.")

    def test_separators_and_customer_slots_untouched(self):
        msg, slots = self.echo("Up to CHF 7’258 [1], you have {left_until_payday}.")
        self.assertIn("{left_until_payday}", msg["key"])
        self.assertTrue(any(s.value == "CHF 7’258" for s in slots.values()))


class ChatWithWeb(unittest.TestCase):
    def setUp(self):
        self.f = build_facts(raw_customer(), TODAY) | {"dream": None}

    def ask(self, question, answers, profile=None, results=RESULTS, query="Säule 3a Maximalbetrag 2026"):
        fake = FakeModel(*[json.dumps(a) if isinstance(a, dict) else a for a in answers])
        searched = []

        async def fake_search(q, language="en"):
            searched.append((q, language))
            return results

        with mock.patch.multiple(llm, ENABLED=True, _client=fake, LLM_NAME="test-model"), \
                mock.patch.multiple(websearch, ENABLED=True, search=fake_search):
            out = asyncio.run(chat.answer([{"role": "user", "content": question}], self.f, profile or new_profile("CUST-T")))
        return out, fake, searched

    def msg(self, key, body=""):
        return {"key": key, "body": body, "step": None, "memories_used": [], "remember": []}

    def test_general_question_is_answered_from_the_web_with_sources(self):
        out, fake, searched = self.ask("Wie hoch ist der Maximalbetrag für die Säule 3a 2026?",
                                       ["Säule 3a Maximalbetrag 2026", self.msg("Für 2026 sind es maximal CHF 7'258 [1].")])
        self.assertEqual(searched, [("Säule 3a Maximalbetrag 2026", "de")])
        self.assertEqual(out["key"], "Für 2026 sind es maximal CHF 7'258 [1].")
        self.assertTrue(out["checked"])
        self.assertEqual(out["web"]["query"], "Säule 3a Maximalbetrag 2026")
        self.assertEqual([s["domain"] for s in out["web"]["sources"]], ["admin.ch", "example.ch"])
        system = fake.calls[1]["messages"][0]["content"]
        self.assertIn("<web>", system)

    def test_the_query_that_leaves_the_bank_is_cleaned(self):
        out, _, searched = self.ask("What is the pillar 3a maximum?",
                                    ["pillar 3a maximum Test Person CHF 1'482 Privatkonto", self.msg("It is CHF 7'258 [1].")])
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

    def test_general_question_on_a_fixed_topic_gets_the_general_answer(self):
        out, _, _ = self.ask("How big should an emergency fund be in Switzerland?",
                             ["emergency fund size Switzerland", self.msg("Experts suggest three to six months of costs.")],
                             results=[{"n": 1, "title": "Notgroschen", "url": "https://www.budgetberatung.ch/n", "domain": "budgetberatung.ch",
                                       "snippet": "Ein Notgroschen sollte drei bis sechs Monatsausgaben decken."}])
        self.assertEqual(out["source"], "apertus")
        self.assertIsNotNone(out["web"])


if __name__ == "__main__":
    unittest.main()
