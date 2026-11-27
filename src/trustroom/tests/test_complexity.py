"""One style choice: there is no tone setting of its own.

The view comes from the customer's answers (detail, time, knowledge), and the wording follows the answers about
financial terms and about losses (spec §3a). `set_view` is the design system's calm / overview / deep choice,
stored as a stated depth.
"""

import unittest

from app import profile as profiles


def answered(interpretation=None, **answers):
    p = profiles.new_profile("CUST-X")
    profiles.apply_answers(p, {"focus": [], **answers}, interpretation)
    return p


class ComplexityAndTone(unittest.TestCase):
    def test_tone_follows_knowledge_and_losses(self):
        self.assertEqual(profiles.tone_of(answered(literacy="low")), "reassuring")
        self.assertEqual(profiles.tone_of(answered(literacy="mid", losses="calm")), "factual")
        self.assertEqual(profiles.tone_of(answered(literacy="high", losses="all")), "expert")
        # Losses that stress the customer keep the wording gentle, even with a lot of knowledge.
        self.assertEqual(profiles.tone_of(answered(literacy="high", losses="stress")), "reassuring")

    def test_old_style_profiles_fall_back_to_the_view(self):
        self.assertEqual(profiles.tone_of({"detail": 0.1}), "reassuring")
        self.assertEqual(profiles.tone_of({"detail": 0.9}), "expert")

    def test_set_view_is_a_stated_depth(self):
        p = answered(depth="overview", time="mid", literacy="mid")
        self.assertEqual(profiles.mode_of(p["detail"]), "balanced")
        self.assertTrue(profiles.set_view(p, "deep"))
        self.assertEqual(profiles.mode_of(p["detail"]), "detailed")
        self.assertEqual(p["dimensions"]["depth"]["source"], "stated")
        self.assertFalse(profiles.set_view(p, "deep"))  # unchanged
        self.assertFalse(profiles.set_view(p, "loud"))  # unknown view

    def test_onboarding_ignores_a_tone_answer(self):
        p = answered(interpretation={"tone": "expert"}, view="calm", tone="expert", literacy="low")
        self.assertEqual(p["tone"], "reassuring")
        self.assertNotIn("tone", p["answers"])



class PieceLevels(unittest.TestCase):
    def test_every_piece_has_a_known_level(self):
        from app.pieces import LEVELS, PIECES
        for piece_id, piece in PIECES.items():
            self.assertIn(piece.level, LEVELS, piece_id)

    def test_advanced_pieces_only_in_the_detailed_view(self):
        from app.pieces import fits_mode
        self.assertFalse(fits_mode("spending_heatmap", "simple"))
        self.assertFalse(fits_mode("spending_heatmap", "balanced"))
        self.assertTrue(fits_mode("spending_heatmap", "detailed"))
        self.assertTrue(fits_mode("balance_forecast", "simple"))  # one level above the view is fine
        self.assertFalse(fits_mode("bills_calendar", "simple"))


if __name__ == "__main__":
    unittest.main()
