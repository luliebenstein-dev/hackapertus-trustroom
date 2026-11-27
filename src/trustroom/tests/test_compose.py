"""Tests for the puzzle: the piece catalogue, the rule-based composer and the checks on Apertus' arrangement.

Run (in the container):
    docker compose run --rm trustroom python -m unittest discover -s tests -v
"""

import asyncio
import unittest

from app import compose, llm
from app.insights import build_facts, plan_goal
from app.layout import MODULES
from app.pieces import PIECES, ROLES, available
from app.profile import apply_answers, clean_goal, new_profile

from test_core import TODAY, raw_customer  # same folder (unittest discover -s tests)

DESIGNS = [{"id": "default", "label": "Default"}, {"id": "story", "label": "Story"}, {"id": "calm", "label": "Calm"}]


def facts_with_goal(**raw):
    base = build_facts(raw_customer(**raw), TODAY)
    goal = clean_goal({"name": "Japan trip", "kind": "trip", "target": 3000, "account_id": "ACC-SAV"}, {"ACC-SAV"})
    return {**base, "dream": plan_goal(goal, base, TODAY)}


def profile(view="overview", focus=("spending",)):
    p = new_profile("CUST-T")
    apply_answers(p, {"view": view, "focus": list(focus), "tone": "factual"}, None)
    return p


class Catalogue(unittest.TestCase):
    def test_every_module_is_a_piece(self):
        self.assertTrue(set(MODULES) <= set(PIECES))

    def test_pieces_are_complete(self):
        for piece_id, piece in PIECES.items():
            self.assertIn(piece.role, ROLES, piece_id)
            self.assertTrue(piece.about and piece.lead, piece_id)
            self.assertTrue(set(piece.links) <= set(PIECES), piece_id)
            self.assertFalse(any(ch.isdigit() for ch in piece.lead), f"{piece_id}: leads must not contain numbers")

    def test_available_follows_the_data(self):
        f = build_facts(raw_customer(), TODAY)
        ids = available(f)
        self.assertNotIn("dream", ids)  # no goal set
        self.assertNotIn("mortgage", ids)  # no mortgage
        self.assertIn("support", ids)  # tight budget
        self.assertEqual(available(f, ["spending", "unknown"]), ["spending"])


class Rules(unittest.TestCase):
    def setUp(self):
        self.f = facts_with_goal(reminder=False)
        self.p = profile()

    def ids(self, c):
        return [p["id"] for p in c["pieces"]]

    def test_clicked_piece_comes_first_then_a_story(self):
        c = compose.compose("dream", self.f, self.p, designs=DESIGNS)
        ids = self.ids(c)
        self.assertEqual(ids[0], "dream")
        self.assertLessEqual(len(ids), compose.MAX_PIECES)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[1:3], [p for p in PIECES["dream"].links if p in ids][:2])  # curated order
        roles = [PIECES[i].role for i in ids]
        tail = [r for r in roles if r in ("overview", "help")]
        self.assertEqual(roles[len(roles) - len(tail):], tail)  # the bigger picture and help close the page
        self.assertEqual(c["title"], "Japan trip")
        self.assertEqual(c["theme"], "trip")
        self.assertEqual(c["source"], "rules")

    def test_one_level_deeper_for_what_was_clicked(self):
        c = compose.compose("spending", self.f, self.p, designs=DESIGNS)
        self.assertEqual(c["mode"], "balanced")
        self.assertEqual(c["pieces"][0]["variant"], "detailed")
        self.assertTrue(all(p["variant"] == "balanced" for p in c["pieces"][1:]))
        self.assertIsNone(c["pieces"][0]["lead"])
        self.assertTrue(all(p["lead"] for p in c["pieces"][1:]))

    def test_tight_budget_always_includes_help_and_calm_design(self):
        c = compose.compose("money_left", self.f, self.p, designs=DESIGNS)
        self.assertIn("support", self.ids(c))
        self.assertEqual(c["design"], "calm")

    def test_hidden_pieces_stay_hidden(self):
        self.p["hidden"] = ["spending"]
        self.assertNotIn("spending", self.ids(compose.compose("dream", self.f, self.p, designs=DESIGNS)))
        # …but not in the standard view, which is the same for everyone
        c = compose.compose("cashflow", self.f, self.p, designs=DESIGNS, standard=True)
        self.assertIn("spending", self.ids(c))

    def test_status_is_never_added_only_clicked(self):
        for anchor in available(self.f):
            ids = self.ids(compose.compose(anchor, self.f, self.p, designs=DESIGNS))
            self.assertEqual(ids.count("status"), 1 if anchor == "status" else 0, anchor)

    def test_every_available_piece_can_be_composed(self):
        for anchor in available(self.f):
            c = compose.compose(anchor, self.f, self.p, designs=DESIGNS)
            self.assertEqual(c["pieces"][0]["id"], anchor)
            self.assertIn(c["design"], {"default", "story", "calm"})

    def test_unavailable_or_unknown_anchor(self):
        with self.assertRaises(ValueError):
            compose.compose("mortgage", self.f, self.p)
        with self.assertRaises(ValueError):
            compose.compose("nonsense", self.f, self.p)
        with self.assertRaises(ValueError):  # the browser can't render it
            compose.compose("spending", self.f, self.p, client_pieces=["status"])

    def test_only_pieces_the_browser_can_render(self):
        c = compose.compose("dream", self.f, self.p, client_pieces=["dream", "cashflow"], designs=DESIGNS)
        self.assertEqual(self.ids(c), ["dream", "cashflow"])

    def test_open_point_is_explained_by_its_topic(self):
        f = facts_with_goal(reminder=True)
        alert = next(a for a in f["alerts"] if a["id"].startswith("reminder"))
        c = compose.compose("actions", f, self.p, alert_id=alert["id"], designs=DESIGNS)
        self.assertEqual(c["anchor"], "money_left")  # topic "month"
        self.assertEqual(c["title"], alert["title"])
        self.assertEqual(c["intro"], alert["simple"])
        self.assertEqual(c["action"], alert["action"])
        self.assertEqual(self.ids(c)[1], "upcoming")  # the bills come right after the money left
        self.assertEqual(self.ids(c)[-1], "support")  # help closes the page

    def test_unknown_alert_is_ignored(self):
        c = compose.compose("actions", self.f, self.p, alert_id="nope", designs=DESIGNS)
        self.assertEqual(c["anchor"], "actions")
        self.assertIsNone(c["alert"])

    def test_a_design_made_for_a_piece_wins(self):
        designs = DESIGNS + [{"id": "travel-poster", "label": "Travel poster", "fits": ["dream"]}]
        f = {**self.f, "flags": {**self.f["flags"], "tight_budget": False}}
        self.assertEqual(compose.compose("dream", f, self.p, designs=designs)["design"], "travel-poster")
        self.assertEqual(compose.compose("dream", f, self.p, designs=DESIGNS)["design"], "story")

    def test_designs_are_validated(self):
        clean = compose.clean_designs([{"id": "Bad Id!"}, "x", {"id": "ok", "label": "L" * 99, "fits": ["dream", 5]}, {"id": "ok"}])
        self.assertEqual([d["id"] for d in clean], ["default", "ok"])
        self.assertEqual((len(clean[1]["label"]), clean[1]["fits"]), (40, ["dream"]))

    def test_a_new_piece_joins_in(self):
        """The path in web/js/pieces/README.md: a new piece with links is composed like any other."""
        from app import pieces
        extra = pieces.Piece("Trip budget", about="What the trip costs.", lead="What your trip costs, step by step.",
                             role="plan", topics=("goal",), links=("dream", "spending"),
                             requires=lambda f: bool(f.get("dream")))
        pieces.PIECES["trip_budget"] = extra
        try:
            c = compose.compose("trip_budget", self.f, self.p, designs=DESIGNS)
            self.assertEqual([p["id"] for p in c["pieces"]][:3], ["trip_budget", "dream", "spending"])  # its curated links, in order
            self.assertIn("trip_budget", available(self.f))
            self.assertNotIn("trip_budget", available({**self.f, "dream": None}))
        finally:
            del pieces.PIECES["trip_budget"]

    def test_internal_fields_do_not_leave_the_server(self):
        c = compose.public(compose.compose("dream", self.f, self.p, designs=DESIGNS))
        self.assertFalse(any(k.startswith("_") for k in c))


class ModelAnswer(unittest.TestCase):
    """Whatever Apertus proposes is checked; anything that fails falls back to the rules."""

    def setUp(self):
        self.f = facts_with_goal(reminder=False)
        self.f["flags"] = {**self.f["flags"], "tight_budget": False}
        self.p = profile()
        self.base = compose.compose("dream", self.f, self.p, designs=DESIGNS)

    def merge(self, data):
        return compose.apply_model_answer(self.base, data, self.f, DESIGNS)

    def test_good_answer_is_used_and_placeholders_filled(self):
        c = self.merge({"pieces": ["dream", "cashflow", "spending"], "design": "default",
                        "intro": "Your {goal_name}: {goal_saved} of {goal_target} saved.",
                        "leads": {"cashflow": "On average {avg_left_over_per_month} is left over each month."}})
        self.assertEqual([p["id"] for p in c["pieces"]], ["dream", "cashflow", "spending"])
        self.assertEqual(c["design"], "default")
        self.assertEqual(c["intro"], "Your Japan trip: CHF 300 of CHF 3'000 saved.")
        self.assertRegex(c["pieces"][1]["lead"], r"^On average CHF -?[\d']+(\.\d\d)? is left over each month\.$")
        self.assertEqual(c["source"], "apertus")

    def test_figure_in_the_wrong_place_is_rejected(self):
        """The goal's figures may not appear above the spending piece, even though they are correct figures."""
        c = self.merge({"pieces": ["dream", "spending"], "leads": {"spending": "You saved {goal_saved} so far."},
                        "intro": "Next payday: {payday}."})  # a money_left slot, not the goal's
        self.assertEqual(c["pieces"][1]["lead"], PIECES["spending"].lead)
        self.assertEqual(c["intro"], self.base["intro"])

    def test_anchor_stays_first_and_unknown_pieces_are_dropped(self):
        c = self.merge({"pieces": ["spending", "hack", "status", "dream", "spending", "cashflow", "goals", "kpis", "networth"]})
        ids = [p["id"] for p in c["pieces"]]
        self.assertEqual(ids[0], "dream")
        self.assertNotIn("hack", ids)
        self.assertNotIn("status", ids)  # status is not in the pool
        self.assertEqual(len(ids), len(set(ids)))
        self.assertLessEqual(len(ids), compose.MAX_PIECES)

    def test_figures_outside_placeholders_are_rejected(self):
        """Even a correct figure written out by the model is rejected: only placeholders may carry figures."""
        for intro, lead in [("You have CHF 300 of {goal_target}.", "Cut 777 here."),
                            ("You are ten percent there.", "Cut it by half."),
                            ("{goal_saved} is 10% of it.", "About {top_category_amount} a month, two times."),
                            ("Saved: {Goal_Saved}.", "Spend {unknown_slot} less."),
                            ("Saved {goal_saved", "Stray } brace.")]:
            c = self.merge({"intro": intro, "leads": {"spending": lead}, "pieces": ["dream", "spending"]})
            self.assertEqual(c["intro"], self.base["intro"], intro)
            self.assertEqual(c["pieces"][1]["lead"], PIECES["spending"].lead, lead)

    def test_unknown_design_and_garbage(self):
        self.assertEqual(self.merge({"design": "<script>"})["design"], self.base["design"])
        self.assertEqual(self.merge(None), self.base)
        c = self.merge({"pieces": "dream", "leads": ["x"], "intro": 5})
        self.assertEqual([p["id"] for p in c["pieces"]], [p["id"] for p in self.base["pieces"]])
        self.assertEqual(c["intro"], self.base["intro"])

    def test_help_cannot_be_dropped_when_money_is_tight(self):
        f = facts_with_goal(reminder=False)  # tight budget
        base = compose.compose("money_left", f, self.p, designs=DESIGNS)
        self.assertIn("support", [p["id"] for p in base["pieces"]])
        c = compose.apply_model_answer(base, {"pieces": ["money_left", "upcoming", "spending", "cashflow"], "design": "story"},
                                       f, DESIGNS)
        self.assertIn("support", [p["id"] for p in c["pieces"]])
        self.assertLessEqual(len(c["pieces"]), compose.MAX_PIECES)
        self.assertEqual(c["design"], "calm")

    def test_parse_json(self):
        self.assertEqual(compose._parse_json('<think>{"a": 1}</think> Sure: {"pieces": ["x"]}'), {"pieces": ["x"]})
        self.assertIsNone(compose._parse_json("no json"))
        self.assertIsNone(compose._parse_json("{broken"))

    def test_refine_without_model_returns_rules(self):
        if llm.ENABLED:
            self.skipTest("Apertus is configured")
        self.assertIs(asyncio.run(compose.refine(self.base, self.f, self.p, DESIGNS)), self.base)


if __name__ == "__main__":
    unittest.main()
