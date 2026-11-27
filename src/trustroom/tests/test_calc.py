"""Calculations Apertus writes ({= a + b}) and the bank computes: the evaluator, its rules, and the whole chat path.

A simulated Apertus (FakeModel) stands in for the real one. Run (in the container):
    docker compose run --rm trustroom python -m unittest discover -s tests -v
"""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from app import calc, chat, llm
from app import slots as number_slots
from app.insights import build_facts
from app.profile import new_profile

from test_core import TODAY, raw_customer  # same folder (unittest discover -s tests)

Slot = number_slots.Slot


def values(**kw):
    return {k: calc.value_of(v) for k, v in kw.items()}


class Evaluate(unittest.TestCase):
    V = values(a=calc.chf(1000.40), b=calc.chf(2000.35), c=calc.chf(-500), n=calc.Amount("3", 3, ""),
               p=calc.pct(0.137), d="Fri 25 Dec", t="Pay the dentist bill", asked="200")

    def ok(self, expression):
        return calc.evaluate(expression, self.V)

    def bad(self, expression, reason):
        with self.assertRaises(calc.CalcError) as ctx:
            calc.evaluate(expression, self.V)
        self.assertIn(reason, str(ctx.exception), expression)

    def test_uses_the_exact_values_not_the_rounded_text(self):
        self.assertEqual(str(calc.chf(1000.40)), "CHF 1'000")  # shown rounded …
        x, unit, used = self.ok("= a + b")
        self.assertAlmostEqual(x, 3000.75)  # … computed exactly
        self.assertEqual((unit, used), ("CHF", ["a", "b"]))

    def test_arithmetic(self):
        cases = {"a + b + c": 2500.75, "a - c": 1500.40, "(a + b) / 2": 1500.375, "a * 12": 12004.8, "12 * a": 12004.8,
                 "a * 80 / 100": 800.32, "a * (100 - 20) / 100": 800.32, "-c": 500.0, "+a": 1000.40,
                 "a / n": 333.4666666, "a × 2": 2000.8, "b ÷ 5": 400.07, "a − c": 1500.40, "((a))": 1000.40}
        for expression, expected in cases.items():
            self.assertAlmostEqual(self.ok(expression)[0], expected, places=4, msg=expression)

    def test_units(self):
        self.assertEqual(self.ok("a / b")[1], "")  # a ratio
        self.assertEqual(self.ok("n * 2")[1], "")
        self.assertEqual(self.ok("p * 2")[1], "%")
        self.assertEqual(self.ok("p - p")[1], "%")
        self.assertEqual(self.ok("asked * 12")[1], "")

    def test_rules(self):
        self.bad("a + 3155", "bare number")  # would smuggle a figure into a total
        self.bad("a * 0 + 3155", "bare number")
        self.bad("3155 + a * 0", "bare number")
        self.bad("a + n", "same unit")  # CHF + count
        self.bad("a + p", "same unit")
        self.bad("a * b", "multiplied")
        self.bad("n / a", "divided")
        self.bad("a / p", "divided")
        self.bad("a / 0", "division by zero")
        self.bad("a / (c - c)", "division by zero")
        self.bad("2400", "at least one placeholder")
        self.bad("200 * 12", "at least one placeholder")
        self.bad("(100 - 20) / 100", "at least one placeholder")
        self.bad("zzz + a", "not in the list")
        self.bad("d + a", "not a figure")
        self.bad("t", "not a figure")

    def test_only_plain_arithmetic_is_parsed(self):
        for expression in ["a ** 2", "a // 2", "a % 2", "abs(a)", "a.real", "a[0]", "a if n else b", "a > b",
                           "__import__('os')", "lambda: a", "a; b", "a, b", "True * a", "'x' * a", "a +", "",
                           "{a}", "a" + " + a" * 100, "1e400 * a", "99999999999 * a"]:
            with self.assertRaises(calc.CalcError, msg=expression):
                calc.evaluate(expression, self.V)

    def test_format(self):
        self.assertEqual(calc.fmt(3000.75, "CHF"), "CHF 3'001")
        self.assertEqual(calc.fmt(57.934, "CHF"), "CHF 57.93")
        self.assertEqual(calc.fmt(-775.04, "CHF"), "CHF -775")
        self.assertEqual(calc.fmt(2400, ""), "2'400")
        self.assertEqual(calc.fmt(4.88, ""), "4.9")
        self.assertEqual(calc.fmt(-0.01, ""), "0")
        self.assertEqual(calc.fmt(1234567.25, ""), "1'234'567.2")
        self.assertEqual(calc.fmt(13.7, "%"), "14%")
        self.assertEqual(calc.fmt(2.45, "%"), "2.5%")
        self.assertEqual(calc.fmt(3000.75, "CHF").exact, 3000.75)

    def test_value_of(self):
        self.assertEqual(calc.value_of("CHF 1'234"), (1234.0, "CHF"))
        self.assertEqual(calc.value_of("CHF -278"), (-278.0, "CHF"))
        self.assertEqual(calc.value_of("CHF 57.93"), (57.93, "CHF"))
        self.assertEqual(calc.value_of("14%"), (14.0, "%"))
        self.assertEqual(calc.value_of("1'200"), (1200.0, ""))
        self.assertEqual(calc.value_of(calc.Amount("200", 200, "CHF")), (200.0, "CHF"))
        for text in ["Fri 25 Dec", "Pay the dentist bill", "Wed 31 Mar 2027", "CHF", "", "2 months"]:
            self.assertIsNone(calc.value_of(text), text)

    def test_per_unit(self):
        means = {"m1": "Money in, August 2026 (3 full months ago)", "m2": "Money in, September 2026 (2 full months ago)",
                 "m3": "Money in, October 2026 (the last full month)", "d1": "Usual everyday spending per day",
                 "d2": "AFTER the purchase of 900: left per day until payday", "pm": "Usual spending per month",
                 "tot": "Balance of Privatkonto today"}
        self.assertEqual(calc.per_unit("(m1 + m2 + m3) / 3", means), "month")
        self.assertIsNone(calc.per_unit("(m1 + m2 + m3) / 2", means))  # not an average of its terms
        self.assertIsNone(calc.per_unit("m1 + m2 + m3", means))  # a total, not per month
        self.assertEqual(calc.per_unit("d1 - d2", means), "day")
        self.assertIsNone(calc.per_unit("d1 * 30", means))  # ×30 is no longer per day
        self.assertEqual(calc.per_unit("pm * 12", means), "year")  # a monthly amount × 12 is yearly
        self.assertEqual(calc.per_unit("12 * ((m1 + m2 + m3) / 3)", means), "year")
        self.assertIsNone(calc.per_unit("(m1 + m2 + m3) * 12", means))  # a 3-month total × 12 is not a year
        self.assertEqual(calc.per_unit("pm", means), "month")
        self.assertIsNone(calc.per_unit("tot / 28", means))  # unknown: not claimed


class Expand(unittest.TestCase):
    S = {"in_a": Slot(calc.chf(5774.2), "Money in, August 2026 (3 full months ago)"),
         "in_b": Slot(calc.chf(5764.1), "Money in, September 2026 (2 full months ago)"),
         "in_c": Slot(calc.chf(5721.95), "Money in, October 2026 (the last full month)"),
         "asked_1": Slot(calc.Amount("200", 200, "CHF"), "A figure the customer wrote in their message (an amount in CHF)"),
         "asked_2": Slot(calc.Amount("12", 12, ""), "A figure the customer wrote in their message"),
         "payday": Slot("Fri 25 Dec", "Next payday (date)")}

    def expand(self, key, body="", step=None):
        return chat.expand_calcs({"key": key, "body": body, "step": step, "memories_used": [], "remember": []}, self.S)

    def test_result_becomes_a_placeholder_and_is_filled_exactly(self):
        msg, slots, errors = self.expand("You took in {= in_a + in_b + in_c} in three months.")
        self.assertEqual(errors, [])
        self.assertEqual(msg["key"], "You took in {calc_1} in three months.")
        self.assertEqual(slots["calc_1"].value, "CHF 17'260")  # 17'260.25, not the sum of the rounded 5'774+5'764+5'722
        self.assertIn("Money in, August 2026", slots["calc_1"].means)
        self.assertEqual(chat._fill(msg | {"key": msg["key"].replace(" in three months", "")}, slots)["key"],
                         "You took in CHF 17'260.")

    def test_chf_prefix(self):
        msg, slots, _ = self.expand("That is CHF {= asked_1 * 12}.")
        self.assertEqual(msg["key"], "That is {calc_1}.")  # the result already says CHF
        self.assertEqual(slots["calc_1"].value, "CHF 2'400")
        msg, slots, _ = self.expand("That is CHF {= asked_2 * 2}.")  # a plain result keeps the CHF the model wrote
        self.assertEqual((msg["key"], slots["calc_1"].value), ("That is CHF {calc_1}.", "24"))

    def test_plain_placeholders_untouched_and_same_calculation_once(self):
        msg, slots, _ = self.expand("{payday}: {= in_a + in_b}", "Again {=in_a+in_b}.")
        self.assertEqual((msg["key"], msg["body"]), ("{payday}: {calc_1}", "Again {calc_1}."))
        self.assertEqual(sum(k.startswith("calc_") for k in slots), 1)

    def test_without_equals_sign_and_odd_spacing(self):
        msg, slots, errors = self.expand("About {in_c * 12} a year.")  # as Apertus wrote it in the live test
        self.assertEqual((msg["key"], errors), ("About {calc_1} a year.", []))
        self.assertEqual(slots["calc_1"].value, calc.fmt(5721.95 * 12, "CHF"))

    def test_rejected_calculation_can_never_be_shown(self):
        msg, slots, errors = self.expand("Total {= in_a + 3155}.", "Date math {= payday + 1}.", "Also {= 2 + 2}.")
        self.assertEqual(len(errors), 3)
        self.assertIn("bare number", errors[0])
        for text in (msg["key"], msg["body"], msg["step"]):
            name = number_slots.PLACEHOLDER.search(text).group(1)
            self.assertTrue(name.startswith("calc_rejected_"))
            self.assertNotIn(name, slots)
        self.assertIsNone(chat._fill(msg, slots))  # every later check rejects it
        self.assertIsNone(chat._copies_only(msg, slots, ""))
        lenient, _ = chat._fill_lenient(msg, slots, "")
        self.assertFalse(any("{" in (lenient[k] or "") for k in ("key", "body", "step")), lenient)

    def test_unit_of_a_calculated_figure(self):
        msg, slots, _ = self.expand("{= (in_a + in_b + in_c) / 3} a month on average.")
        self.assertIsNone(chat.unit_mismatch(msg, slots))
        msg, slots, _ = self.expand("You took in {= in_a + in_b + in_c} a month.")  # a total sold as monthly
        self.assertIn("not an amount per month", chat.unit_mismatch(msg, slots))

    def test_strip_raw(self):
        msg = {"key": "Fine.", "body": "One. Two {x}. Three.", "step": "Do {= a}", "memories_used": [], "remember": []}
        self.assertEqual(chat._strip_raw(msg) | {}, msg | {"body": "One. Three.", "step": None})
        self.assertIsNone(chat._strip_raw(msg | {"key": "Total {kept * 12}"}))


class Echo(unittest.TestCase):
    S = {"in_2026_10": Slot(calc.chf(5721.95), "Money in, October 2026 (the last full month)")}

    def echo(self, key, question, body=""):
        msg = {"key": key, "body": body, "step": None, "memories_used": [], "remember": []}
        return chat.echo_question(msg, question, self.S)

    def test_customer_words_may_be_repeated(self):
        msg, slots = self.echo("Over the last three months: {in_2026_10}.", "What came in over the last three months?")
        self.assertEqual(chat._fill(msg, slots)["key"], "Over the last three months: CHF 5'722.")
        msg, slots = self.echo("Three months, 12 payments of CHF 200.", "Three months, 12 payments of CHF 200?")
        self.assertEqual(chat._fill(msg, slots)["key"], "Three months, 12 payments of CHF 200.")

    def test_other_figures_and_words_still_rejected(self):
        for key in ["Over the last six months.", "That is 13 payments.", "CHF 1'200 in total.", "About 2006 francs."]:
            msg, slots = self.echo(key, "Over the last three months, 12 payments of CHF 200?")
            self.assertIsNone(chat._fill(msg, slots), key)

    def test_placeholders_are_never_touched(self):
        msg, _ = self.echo("{in_2026_10} in 2026 and {calc_1}.", "What about 2026 and 1?")
        self.assertEqual(msg["key"], "{in_2026_10} in {echo_1} and {calc_1}.")

    def test_no_unit_check_on_the_customers_own_figure(self):
        msg, slots = self.echo("You save CHF 200 a month.", "If I save CHF 200 a month?")
        self.assertIsNone(chat.unit_mismatch(msg, slots))


class FakeModel:
    """Answers the requests in turn with the given contents, and remembers what it was asked."""

    def __init__(self, *contents):
        self.contents, self.calls = list(contents), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        content = self.contents.pop(0) if self.contents else ""
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


class ChatPath(unittest.TestCase):
    """The whole chat path with a simulated Apertus, on the test customer's real computed facts."""

    def setUp(self):
        self.f = build_facts(raw_customer(), TODAY) | {"dream": None}
        full = [m for m in self.f["months"] if not m["partial"]]
        self.last3 = full[-3:]
        self.names = ["in_m3", "in_m2", "in_m1"]  # the last three full months, oldest first
        self.true_sum = sum(m["income"] for m in self.last3)

    def ask(self, question, *answers):
        fake = FakeModel(*[json.dumps(a) if isinstance(a, dict) else a for a in answers])
        with mock.patch.multiple(llm, ENABLED=True, _client=fake, LLM_NAME="test-model"):
            out = asyncio.run(chat.answer([{"role": "user", "content": question}], self.f, new_profile("CUST-T")))
        return out, fake

    def msg(self, key, body="", step=None):
        return {"key": key, "body": body, "step": step, "memories_used": [], "remember": []}

    def test_prompt_marks_the_most_recent_months(self):
        slots = chat.chat_slots(self.f, "")
        self.assertIn("(the last full month)", slots[self.names[-1]].means)
        self.assertIn("(3 full months ago)", slots[self.names[0]].means)
        months = [k for k in slots if k.startswith("in_m")]
        self.assertEqual(months[-3:], ["in_m3", "in_m2", "in_m1"])  # oldest first (picked the right months more often live)

    def test_sum_is_computed_by_the_bank(self):
        out, fake = self.ask("How much came in over the last three full months together?",
                             self.msg("{= " + " + ".join(self.names) + "} came in over the last three full months."))
        self.assertEqual(out["source"], "apertus")
        self.assertTrue(out["checked"])
        self.assertFalse(out["corrected"])
        self.assertEqual(out["key"], f"{calc.fmt(self.true_sum, 'CHF')} came in over the last three full months.")
        self.assertIn("Calculated by the bank", json.dumps(out["figures"]))
        self.assertEqual(len(fake.calls), 1)

    def test_wrong_calculation_gets_one_correction_round(self):
        out, fake = self.ask("How much came in over the last three full months together?",
                             self.msg("{= " + self.names[0] + " + 3155} came in."),  # smuggled figure
                             self.msg("{= " + " + ".join(self.names) + "} came in."))
        self.assertTrue(out["corrected"] and out["checked"])
        self.assertEqual(out["key"], f"{calc.fmt(self.true_sum, 'CHF')} came in.")
        correction = fake.calls[1]["messages"][-1]["content"]
        self.assertIn("can't be used", correction)
        self.assertIn("bare number", correction)

    def test_head_arithmetic_is_never_accepted_as_checked(self):
        """A total computed in the model's head is never accepted as checked. NOTE: if the model insists twice, the
        existing last-resort path still shows it, marked as unchecked (unchanged here; see the PR description)."""
        wrong = calc.fmt(self.true_sum + 500, "CHF")
        out, fake = self.ask("How much came in over the last three full months together?",
                             self.msg(f"{wrong} came in."), self.msg(f"{wrong} came in, really."))
        self.assertFalse(out["checked"])
        self.assertIn("could not be checked", out.get("note", ""))
        self.assertIn("calculation of placeholders such as {= a + b}", fake.calls[1]["messages"][-1]["content"])

    def test_never_shows_braces_even_when_everything_fails(self):
        out, _ = self.ask("How much did I keep?", self.msg("Kept {kept * 12}.", "It is {= foo + 1}."),
                          self.msg("Kept {= 2 + 2}.", "Total {= in_x}."))
        self.assertFalse(any("{" in (out.get(k) or "") or "}" in (out.get(k) or "") for k in ("key", "text", "step")), out)

    def test_total_sold_as_monthly_is_corrected(self):
        out, fake = self.ask("What did I take in per month?",
                             self.msg("You took in {= " + " + ".join(self.names) + "} a month."),
                             self.msg("You took in {= (" + " + ".join(self.names) + ") / 3} a month on average."))
        self.assertIn("not an amount per month", fake.calls[1]["messages"][-1]["content"])
        self.assertEqual(out["key"], f"You took in {calc.fmt(self.true_sum / 3, 'CHF')} a month on average.")

    def test_monthly_average_sold_as_yearly_is_corrected(self):
        avg = "(" + " + ".join(self.names) + ") / 3"
        out, fake = self.ask("How much do I take in per year?",
                             self.msg("You take in {= " + avg + "} per year."),
                             self.msg("You take in {= " + avg + " * 12} per year."))
        self.assertIn("not an amount per year", fake.calls[1]["messages"][-1]["content"])
        self.assertEqual(out["key"], f"You take in {calc.fmt(self.true_sum / 3 * 12, 'CHF')} per year.")

    def test_chf_written_twice_around_a_result(self):
        out, _ = self.ask("How much came in?", self.msg("CHF {= in_m1 + in_m2} CHF came in."))
        self.assertEqual(out["key"].count("CHF"), 1)

    def test_customer_figure_in_a_calculation(self):
        out, _ = self.ask("If I put aside CHF 200 every month, how much is that after a year?",
                          self.msg("That is CHF {= asked_1 * 12} after a year."))
        self.assertEqual(out["key"], "That is CHF 2'400 after a year.")


if __name__ == "__main__":
    unittest.main()
