"""Complexity is the one style choice: the tone follows it."""

import unittest

from app import profile as profiles


class ComplexityDrivesTone(unittest.TestCase):
    def test_tone_follows_detail(self):
        for view, tone in (("calm", "reassuring"), ("overview", "factual"), ("deep", "expert")):
            self.assertEqual(profiles.tone_of({"detail": profiles.VIEWS[view]}), tone)

    def test_set_view_changes_detail_and_tone(self):
        p = profiles.new_profile("CUST-X")
        self.assertTrue(profiles.set_view(p, "deep"))
        self.assertEqual(profiles.mode_of(p["detail"]), "detailed")
        self.assertEqual(p["tone"], "expert")
        self.assertFalse(profiles.set_view(p, "deep"))  # unchanged
        self.assertFalse(profiles.set_view(p, "loud"))  # unknown view

    def test_onboarding_ignores_a_tone_answer(self):
        p = profiles.new_profile("CUST-X")
        profiles.apply_answers(p, {"view": "calm", "focus": ["month"], "tone": "expert"}, {"tone": "expert"})
        self.assertEqual(p["tone"], "reassuring")


if __name__ == "__main__":
    unittest.main()
