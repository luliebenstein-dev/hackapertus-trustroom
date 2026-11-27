"""Tests for the number slots: Apertus writes placeholders, the code fills in the figures.

A simulated Apertus (FakeModel) stands in for the real one, so the whole path is tested without an API key.
Run (in the container):
    docker compose run --rm trustroom python -m unittest discover -s tests -v
"""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from app import compose, llm, slots
from app.insights import build_facts, plan_goal
from app.pieces import PIECES
from app.profile import apply_answers, clean_goal, new_profile

from test_core import TODAY, raw_customer  # same folder (unittest discover -s tests)

DESIGNS = [{"id": "default", "label": "Default"}, {"id": "story", "label": "Story"}, {"id": "calm", "label": "Calm"}]


def facts(goal=True, **raw):
    base = build_facts(raw_customer(**raw), TODAY)
    if not goal:
        return {**base, "dream": None}
    g = clean_goal({"name": "Japan trip", "kind": "trip", "target": 3000, "account_id": "ACC-SAV"}, {"ACC-SAV"})
    return {**base, "dream": plan_goal(g, base, TODAY)}


class FakeModel:
    """Answers every request with the given content and remembers what it was asked."""

    def __init__(self, content=None, error=None):
        self.content, self.error, self.calls = content, error, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))])


def with_model(fake):
    return mock.patch.multiple(llm, ENABLED=True, _client=fake, LLM_NAME="test-model")


class Fill(unittest.TestCase):
    S = {"left": slots.Slot("CHF 125", "left"), "payday": slots.Slot("Fri 25 Dec", "payday"),
         "name": slots.Slot("Daniela", "name")}

    def test_placeholders_are_filled(self):
        self.assertEqual(slots.fill("Hi {name}, {left} left until {payday}.", self.S, 200),
                         "Hi Daniela, CHF 125 left until Fri 25 Dec.")
        self.assertEqual(slots.fill('  "No figures needed here."  ', self.S, 200), "No figures needed here.")

    def test_any_figure_of_its_own_is_rejected(self):
        for text in ["You have CHF 125 left.", "{left} left for 28 days.", "Up 5%.", "Up five percent.",
                     "About half is gone.", "Two bills are due.", "Zwei Rechnungen.", "A hundred francs.",
                     "Twice as much.", "Spent ３ times.", "Saved 1’250."]:
            self.assertIsNone(slots.fill(text, self.S, 200), text)

    def test_unknown_or_malformed_placeholders_are_rejected(self):
        for text in ["{unknown} left.", "{Left} left.", "{left left.", "left} left.", "{ left } left.", "{{left}}"]:
            self.assertIsNone(slots.fill(text, self.S, 200), text)

    def test_chf_written_after_an_amount(self):
        self.assertEqual(slots.fill("You kept {left} CHF less.", self.S, 200), "You kept CHF 125 less.")

    def test_shape(self):
        self.assertIsNone(slots.fill(None, self.S, 200))
        self.assertIsNone(slots.fill(42, self.S, 200))
        self.assertIsNone(slots.fill("   ", self.S, 200))
        self.assertIsNone(slots.fill("x" * 201, self.S, 200))
        self.assertEqual(slots.fill("Often, the tenth of it is often fine.", self.S, 200),
                         "Often, the tenth of it is often fine.")  # "ten" inside a word is not a number word

    def test_values_come_only_from_the_slot(self):
        evil = {"x": slots.Slot("{payday}", "a value that looks like a placeholder")}
        self.assertEqual(slots.fill("See {x}.", evil, 200), "See {payday}.")  # filled once, never re-read


class PerPiece(unittest.TestCase):
    def test_catalogue_matches_pieces(self):
        self.assertTrue(set(slots.PIECE_SLOTS) <= set(PIECES), set(slots.PIECE_SLOTS) - set(PIECES))

    def test_every_piece_works_with_and_without_data(self):
        for f in (facts(), facts(goal=False), facts(reminder=False)):
            for piece_id in PIECES:
                for name, s in slots.for_piece(piece_id, f).items():
                    self.assertRegex(name, r"^[a-z0-9_]+$")
                    self.assertTrue(s.value and isinstance(s.value, str), (piece_id, name))
                    self.assertTrue(s.means, (piece_id, name))

    def test_values_are_the_computed_facts(self):
        f = facts()
        ml = slots.for_piece("money_left", f)
        self.assertEqual(ml["left_until_payday"].value, "CHF 1'482")  # 2000 − 440 − 77.80, rounded
        self.assertEqual(ml["payday"].value, "Fri 25 Dec")
        goal = slots.for_piece("dream", f)
        self.assertEqual((goal["goal_saved"].value, goal["goal_target"].value, goal["goal_progress"].value),
                         ("CHF 300", "CHF 3'000", "10%"))
        self.assertEqual(slots.for_piece("dream", facts(goal=False)), {})
        self.assertEqual(slots.for_piece("mortgage", f), {})  # no mortgage
        self.assertEqual(slots.for_piece("support", f), {})  # no figures on purpose
        self.assertEqual(slots.for_piece("no_such_piece", f), {})

    def test_shared_slots_show_the_same_data(self):
        f = facts()
        self.assertEqual(slots.for_piece("month_end", f), slots.for_piece("money_left", f))
        self.assertEqual(slots.for_piece("goal_ring", f), slots.for_piece("dream", f))
        self.assertEqual(slots.for_piece("top_spend", f), {})  # leaves fixed costs out: no shared slot

    def test_last_month_and_last_12_months(self):
        f = facts()
        flow = slots.for_piece("cashflow_waterfall", f)
        last = [m for m in f["months"] if not m["partial"]][-1]
        self.assertEqual(flow["flow_in"].value, slots._chf(last["income"]))
        self.assertEqual(flow["flow_left"].value, slots._chf(last["income"] - last["spending"]))
        year = slots.for_piece("year_summary", f)
        self.assertEqual(year["kept_12m"].value, slots._chf(f["kpis"]["income_12m"] - f["kpis"]["spending_12m"]))

    def test_current_year_fees_say_so_far(self):
        f = facts()
        f["fees"] = [{"year": "2025", "total": 80.0}, {"year": TODAY.strftime("%Y"), "total": 12.5}]
        fees = slots.for_piece("fees", f)
        self.assertEqual(fees["fees_total"].value, "CHF 12.50")
        self.assertIn("so far", fees["fees_total"].means)
        f["fees"] = f["fees"][:1]
        self.assertNotIn("so far", slots.for_piece("fees", f)["fees_total"].means)

    def test_pieces_do_not_share_unrelated_figures(self):
        f = facts()
        self.assertFalse(set(slots.for_piece("spending", f)) & set(slots.for_piece("dream", f)))
        self.assertFalse(set(slots.for_piece("money_left", f)) & set(slots.for_piece("goals", f)))


class Headline(unittest.TestCase):
    def setUp(self):
        self.f = facts()

    def narrate(self, fake):
        with with_model(fake):
            return asyncio.run(llm.narrate(self.f, "reassuring"))

    def test_placeholders_become_the_figures(self):
        out = self.narrate(FakeModel("<think>hmm 42</think>Hi {first_name}. First: {first_point}. "
                                     "After your bills, {left_until_payday} remain until {payday}."))
        self.assertEqual(out["source"], "apertus")
        self.assertIn("CHF 1'482 remain until Fri 25 Dec.", out["text"])
        self.assertTrue(out["text"].startswith("First: "))  # a greeting is removed: the headline never greets

    def test_figure_written_by_the_model_falls_back(self):
        template = llm.template_headline(self.f, "reassuring")
        for content in ["You have CHF 1'482 left.", "You have {left_until_payday} for 28 days.",
                        "Your goal is at {goal_progress}.", "Two things to check."]:  # goal slot isn't offered here
            out = self.narrate(FakeModel(content))
            self.assertEqual((out["text"], out["source"], out.get("rejected")), (template, "template", True), content)

    def test_model_failure_falls_back(self):
        out = self.narrate(FakeModel(error=TimeoutError("slow")))
        self.assertEqual(out["source"], "template")

    def test_prompt_offers_placeholders_not_raw_facts(self):
        fake = FakeModel("Fine.")
        self.narrate(fake)
        prompt = " ".join(m["content"] for m in fake.calls[0]["messages"])
        self.assertIn("{left_until_payday}", prompt)
        self.assertNotIn("booking", prompt.lower())


class Composition(unittest.TestCase):
    def setUp(self):
        self.f = facts(reminder=False)
        self.f["flags"] = {**self.f["flags"], "tight_budget": False}
        self.p = new_profile("CUST-T")
        apply_answers(self.p, {"view": "overview", "focus": ["goal"], "tone": "factual"}, None)
        self.base = compose.compose("dream", self.f, self.p, designs=DESIGNS)

    def refine(self, answer):
        fake = FakeModel(json.dumps(answer))
        with with_model(fake):
            return asyncio.run(compose.refine(self.base, self.f, self.p, DESIGNS)), fake

    def test_end_to_end(self):
        c, fake = self.refine({"pieces": ["dream", "spending", "cashflow"], "design": "story",
                               "intro": "{goal_saved} of {goal_target} saved for your {goal_name}.",
                               "leads": {"spending": "In {spending_month}, {top_category} came first.",
                                         "cashflow": "You keep {goal_saved} a month."}})  # wrong piece's figure
        self.assertEqual(c["source"], "apertus")
        self.assertEqual(c["intro"], "CHF 300 of CHF 3'000 saved for your Japan trip.")
        leads = {p["id"]: p["lead"] for p in c["pieces"]}
        self.assertTrue(leads["spending"].startswith("In ") and "{" not in leads["spending"])
        self.assertEqual(leads["cashflow"], PIECES["cashflow"].lead)
        prompt = fake.calls[0]["messages"][1]["content"]
        self.assertNotIn("Facts (JSON)", prompt)
        spending = next(b for b in json.loads(prompt.split("Other blocks (JSON): ")[1].split("\n")[0]) if b["id"] == "spending")
        self.assertEqual({x["placeholder"] for x in spending["placeholders_for_its_lead"]},
                         {"{" + k + "}" for k in slots.for_piece("spending", self.f)})

    def test_open_point_intro_can_use_its_own_text(self):
        f = facts(reminder=True)
        alert = next(a for a in f["alerts"] if a["id"].startswith("reminder"))
        base = compose.compose("actions", f, self.p, alert_id=alert["id"], designs=DESIGNS)
        c = compose.apply_model_answer(base, {"intro": "First this: {point}. {left_until_payday} remain after it."}, f, DESIGNS)
        self.assertEqual(c["intro"], f"First this: {alert['title']}. CHF 1'482 remain after it.")

    def test_garbage_from_the_model_keeps_the_rules(self):
        fake = FakeModel("Sorry, I can't do JSON.")
        with with_model(fake):
            c = asyncio.run(compose.refine(self.base, self.f, self.p, DESIGNS))
        self.assertIs(c, self.base)


if __name__ == "__main__":
    unittest.main()
