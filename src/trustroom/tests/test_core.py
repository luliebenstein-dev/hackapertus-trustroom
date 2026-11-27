"""Tests for the deterministic core: facts, alerts, layout, adaptation and the LLM number guard.

Run (in the container, which has all dependencies):
    docker compose run --rm trustroom python -m unittest discover -s tests -v
"""

import asyncio
import json
import math
import unittest
from datetime import date, timedelta

from app import adapt, chat, llm, memory, profile as profiles
from app import slots as number_slots
from app.adapt import apply_events, resolve, room_layout, suggestions
from app.insights import GOAL_LEVERS, _add_months, build_facts, categorise, parse_chf_amount, plan_goal, status_of, target_alerts
from app.layout import build_layout
from app.llm import keyword_interpretation, numbers_are_grounded, template_headline
from app.profile import STANDARD, apply_answers, clean_goal, mode_of, new_profile, suggested_from_data

TODAY = date(2026, 11, 27)


def booking(i, day, amount, name, ttype="debit_card", account="ACC-PRIV", text=None, iban=None, balance=1000.0):
    return {"booking_id": f"BK-{i:05d}", "account_id": account, "booking_date": day.isoformat(), "amount": amount,
            "counterparty_name": name, "counterparty_iban": iban, "transaction_type": ttype,
            "booking_text": text or name, "balance_after": balance}


def raw_customer(tight=True, reminder=True, extra_spend=0.0):
    """Six months of a small household: salary, child support (missing this month), rent, groceries, a little
    shopping and eating out, and CHF 250 a month into pillar 3a."""
    bookings, i, bal = [], 0, 1500.0
    for back in range(6, 0, -1):
        first = (TODAY.replace(day=1) - timedelta(days=30 * back)).replace(day=1)
        for d, amount, name, ttype, text, account, iban in [
            (25, 3000.0, "Apotheke AG", "salary", "Lohn", "ACC-PRIV", None),
            (5, 1050.0, "Patrick R", "incoming_transfer", "Unterhalt", "ACC-PRIV", None),
            (1, -1640.0, "Wohnbau Talgut", "standing_order", "Miete", "ACC-PRIV", None),
            (10, -900.0 - extra_spend if tight else -300.0 - extra_spend, "Migros", "debit_card", "Migros Winterthur", "ACC-PRIV", None),
            (15, -600.0, "Coop", "debit_card", "Coop", "ACC-PRIV", None),
            (12, -100.0, "Zalando", "debit_card", "Zalando", "ACC-PRIV", None),        # shopping: 40% = 40 → a lever
            (13, -60.0, "Restaurant Engel", "debit_card", "Restaurant", "ACC-PRIV", None),  # eating out: 30% = 18 → too small
            (26, -250.0, "Vorsorgekonto Säule 3a", "standing_order", "Übertrag 3a", "ACC-PRIV", "CH03"),
            (26, 250.0, "Privatkonto", "account_transfer", "Einzahlung 3a", "ACC-3A", "CH01"),
        ]:
            bal += amount if account == "ACC-PRIV" else 0
            i += 1
            bookings.append(booking(i, first.replace(day=d), amount, name, ttype, account=account, text=text, iban=iban, balance=bal))
    i += 1
    bookings.append(booking(i, TODAY.replace(day=25), 3000.0, "Apotheke AG", "salary", text="Lohn", balance=bal + 3000))
    bookings.sort(key=lambda b: (b["booking_date"], b["booking_id"]))
    accounts = [
        {"account_id": "ACC-PRIV", "name": "Privatkonto", "type": "current", "iban": "CH01", "current_balance": 2000.0,
         "current_balance_chf": 2000.0, "opening_balance": 1500.0, "savings_goal": None, "purpose": ""},
        {"account_id": "ACC-SAV", "name": "Notgroschen", "type": "savings", "iban": "CH02", "current_balance": 300.0,
         "current_balance_chf": 300.0, "opening_balance": 300.0, "savings_goal": "Notgroschen CHF 3'000", "purpose": ""},
        {"account_id": "ACC-3A", "name": "Säule 3a", "type": "pillar3a", "iban": "CH03", "current_balance": 1500.0,
         "current_balance_chf": 1500.0, "opening_balance": 0.0, "savings_goal": None, "purpose": ""},
    ]
    upcoming = [
        {"due_date": "2026-12-07", "debit_account_id": "ACC-PRIV", "type": "direct_debit", "payee_name": "Ratenwerk Finanz AG",
         "amount": 77.8, "currency": "CHF", "amount_chf": 77.8, "description": "Ratenvertrag, Rate 21/24", "source_id": "PAY-2"},
    ]
    if reminder:
        upcoming.insert(0, {"due_date": "2026-11-30", "debit_account_id": "ACC-PRIV", "type": "qr_bill", "payee_name": "Zahnarzt",
                            "amount": 440.0, "currency": "CHF", "amount_chf": 440.0, "description": "Rechnung – 2. Mahnung",
                            "source_id": "PAY-1"})
    return {
        "customer": {"customer_id": "CUST-T", "first_name": "Test", "last_name": "Person"},
        "accounts": {"items": accounts}, "bookings": bookings, "upcoming": {"items": upcoming},
        "portfolio": {"total_value_chf": 0.0, "allocation": {}}, "performance": {"points": []},
        "loans": {"items": [], "total_balance_chf": 0.0}, "system": {"today": TODAY.isoformat()},
    }


class Facts(unittest.TestCase):
    def setUp(self):
        self.f = build_facts(raw_customer(), TODAY)

    def test_categorise(self):
        self.assertEqual(categorise({"counterparty_name": "Migros Take Away", "transaction_type": "debit_card"}), "Eating out")
        self.assertEqual(categorise({"counterparty_name": "Migros", "transaction_type": "debit_card"}), "Groceries")
        self.assertEqual(categorise({"counterparty_name": "x", "transaction_type": "atm"}), "Cash withdrawals")
        self.assertEqual(parse_chf_amount("Notgroschen CHF 3'000 aufbauen"), 3000.0)

    def test_reminder_is_urgent_and_traceable(self):
        reminder = next(a for a in self.f["alerts"] if a["id"].startswith("reminder"))
        self.assertEqual(reminder["severity"], "urgent")
        self.assertEqual(self.f["status"], "urgent")
        self.assertTrue(reminder["action"]["path"].startswith("/payments"))

    def test_money_left_is_balance_minus_bills(self):
        ml = self.f["money_left"]
        self.assertEqual(ml["until"], "2026-12-25")
        self.assertAlmostEqual(ml["after_bills"], 2000.0 - 440.0 - 77.8, places=2)

    def test_missing_regular_income(self):
        self.assertEqual([m["payer"] for m in self.f["missing_income"]], ["Patrick R"])

    def test_category_rows_link_to_bookings(self):
        rows = self.f["categories"]["last_month"]["rows"]
        groceries = next(r for r in rows if r["category"] == "Groceries")
        self.assertEqual(groceries["total"], 1500.0)
        self.assertEqual(len(groceries["booking_ids"]), 2)
        self.assertIn("/movements?ids=", groceries["path"])

    def test_tight_budget_and_suggestions(self):
        self.assertTrue(self.f["flags"]["tight_budget"])
        s = suggested_from_data(self.f)
        self.assertEqual(s["depth"], "ok")
        self.assertEqual(s["contact"], "on_demand")
        self.assertIn("month", s["focus"])
        self.assertNotIn("literacy", s)  # Q2 and Q4 are never suggested from data
        self.assertNotIn("losses", s)

    def test_every_alarm_has_one_step_and_an_effort(self):
        for a in self.f["alerts"]:
            if a["severity"] in ("urgent", "attention"):
                self.assertTrue(a["why"] and a["step"] and a["effort"], a["id"])
                self.assertTrue(a["action"].get("path") or a["action"].get("url"), a["id"])


class FastAdaptation:
    """Mixin: the demo time spans (ADAPT_FAST) so adaptation can be tested without waiting days."""

    def setUp(self):
        self._saved = {k: getattr(adapt, k) for k in ("ETA", "MAX_DRIFT", "ASK_SESSIONS", "ASK_DAYS", "EVAL_EVERY_SECONDS", "COOLDOWN_DAYS")}
        adapt.ETA, adapt.MAX_DRIFT, adapt.ASK_SESSIONS, adapt.ASK_DAYS, adapt.EVAL_EVERY_SECONDS, adapt.COOLDOWN_DAYS = 0.5, 1.0, 1, 0, 0, 30
        self.f = build_facts(raw_customer(), TODAY)
        self.p = new_profile("CUST-T")
        apply_answers(self.p, {"depth": "ok", "literacy": "low", "time": "low", "losses": "stress",
                               "focus": ["month"], "contact": "on_demand", "consent": True}, None)

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(adapt, k, v)


class LayoutAndAdaptation(FastAdaptation, unittest.TestCase):
    def test_answers_to_dimensions_and_view(self):
        d = self.p["dimensions"]
        self.assertEqual(d["depth"]["source"], "stated")
        self.assertAlmostEqual(d["loss_sensitivity"]["value"], 0.85)
        self.assertEqual(d["complexity"]["source"], "default")  # set from data by the API (set_complexity)
        self.assertEqual(mode_of(self.p["detail"]), "simple")
        self.assertEqual(self.p["tone"], "reassuring")
        self.assertTrue(self.p["consent"]["behavioural_profiling"]["granted"])

    def test_skipped_question_is_default_with_low_confidence(self):
        p = new_profile("X")
        apply_answers(p, {"depth": "all", "focus": []}, None)
        self.assertEqual(p["dimensions"]["literacy"]["source"], "default")
        self.assertLessEqual(p["dimensions"]["literacy"]["confidence"], 0.2)

    def test_simple_layout(self):
        layout = room_layout(self.p, self.f)
        ids = [m["id"] for m in layout["modules"]]
        self.assertEqual(layout["mode"], "simple")
        self.assertEqual(ids[0], "status")
        self.assertIn("support", ids)  # free counselling stays visible when money is tight
        self.assertNotIn("cashflow", ids)
        self.assertIn("cashflow", [m["id"] for m in layout["unavailable"]])

    def test_inferred_never_overwrites_stated_but_suggests(self):
        apply_events(self.p, [{"kind": "trace", "module": "money_left"}] * 8)
        depth = self.p["dimensions"]["depth"]
        self.assertGreater(depth["inferred_value"], depth["value"])  # learned: wants more
        self.assertEqual(depth["value"], depth["stated_value"])      # but the stated value is untouched
        apply_events(self.p, [{"kind": "session", "visible": ["status"]}])
        ids = [s["id"] for s in suggestions(self.p)]
        self.assertIn("dim-depth", ids)
        resolve(self.p, "dim-depth", True)
        self.assertEqual(self.p["dimensions"]["depth"]["source"], "stated")
        self.assertNotEqual(mode_of(self.p["detail"]), "simple")
        self.assertEqual(self.p["log"][0]["kind"], "learned")

    def test_declined_suggestion_cools_down(self):
        apply_events(self.p, [{"kind": "trace", "module": "money_left"}] * 8)
        apply_events(self.p, [{"kind": "session", "visible": ["status"]}])
        resolve(self.p, "dim-depth", False)
        apply_events(self.p, [{"kind": "trace", "module": "money_left"}] * 8)
        self.assertNotIn("dim-depth", [s["id"] for s in suggestions(self.p)])
        self.assertEqual(mode_of(self.p["detail"]), "simple")

    def test_no_learning_without_consent(self):
        p = new_profile("X")
        apply_answers(p, {"depth": "ok", "focus": ["month"], "consent": False}, None)
        apply_events(p, [{"kind": "trace", "module": "money_left"}] * 8 + [{"kind": "session", "visible": ["status"]}])
        self.assertEqual(p["engagement"], {})
        self.assertEqual(p["dimensions"]["depth"]["evidence"], [])
        apply_events(p, [{"kind": "hide", "module": "cashflow"}])  # explicit actions still work
        self.assertIn("cashflow", p["hidden"])

    def test_locked_view_and_dimension(self):
        self.p["ui"]["view_locked"] = True
        apply_events(self.p, [{"kind": "trace", "module": "money_left"}] * 8)
        self.assertIsNone(self.p["dimensions"]["depth"]["inferred_value"])
        self.assertEqual(suggestions(self.p), [])
        self.p["ui"]["view_locked"] = False
        self.p["dimensions"]["depth"]["locked"] = True
        adapt.feedback(self.p, "more")
        self.assertEqual(mode_of(self.p["detail"]), "simple")

    def test_explicit_feedback_moves_one_step(self):
        adapt.feedback(self.p, "more")
        self.assertEqual(mode_of(self.p["detail"]), "balanced")
        adapt.feedback(self.p, "more")
        self.assertEqual(mode_of(self.p["detail"]), "detailed")
        adapt.feedback(self.p, "less")
        self.assertEqual(mode_of(self.p["detail"]), "balanced")
        self.assertEqual(self.p["dimensions"]["depth"]["source"], "stated")

    def test_used_modules_move_up_with_reason(self):
        before = room_layout(self.p, self.f)
        self.assertNotIn("goals", [m["id"] for m in before["modules"]])  # starts under "more"
        apply_events(self.p, [{"kind": "trace", "module": "goals"}] * 6)
        layout = room_layout(self.p, self.f)
        self.assertIn("goals", [m["id"] for m in layout["modules"]])  # frequent use earns a visible slot
        self.assertIn("often", next(m for m in layout["modules"] if m["id"] == "goals")["reason"])

    def test_hide_and_safety_floor(self):
        p = new_profile("X")
        apply_answers(p, {"depth": "overview", "time": "mid", "literacy": "mid", "focus": ["spending"]}, None)
        apply_events(p, [{"kind": "hide", "module": "kpis"}, {"kind": "hide", "module": "upcoming"},
                         {"kind": "hide", "module": "actions"}])
        ids = [m["id"] for m in room_layout(p, self.f)["modules"]]
        self.assertNotIn("kpis", ids)    # no open alert → hidden as asked
        self.assertIn("upcoming", ids)   # open 🔴 (payment reminder) → comes back
        self.assertIn("actions", ids)    # can never be hidden
        upcoming = next(m for m in room_layout(p, self.f)["modules"] if m["id"] == "upcoming")
        self.assertIn("attention", upcoming["reason"])


class Language(unittest.TestCase):
    def test_number_guard(self):
        source = '{"after_bills_chf": 125, "payday": "Fri 25 Dec", "days": 28}'
        self.assertTrue(numbers_are_grounded("You have CHF 125 left for 28 days, until 25 Dec.", source))
        self.assertFalse(numbers_are_grounded("You have CHF 1'250 left.", source))
        self.assertFalse(numbers_are_grounded("Save 10% more.", source))

    def test_template_headline_uses_facts(self):
        f = build_facts(raw_customer(), TODAY)
        text = template_headline(f, "reassuring")
        self.assertIn("Zahnarzt", text)
        self.assertTrue(numbers_are_grounded(text, text))

    def test_keyword_interpretation(self):
        i = keyword_interpretation("Numbers stress me out, I just want to get through the month")
        self.assertEqual(i["detail"], "simpler")


class Goal(unittest.TestCase):
    """The customer's own goal (e.g. a sports car): validation and the savings plan."""

    IDS = {"ACC-PRIV", "ACC-SAV", "ACC-3A"}

    def setUp(self):
        self.f = build_facts(raw_customer(), TODAY)

    def plan(self, f=None, **goal):
        return plan_goal(clean_goal({"name": "Sports car", "kind": "car", "target": 3000, "account_id": "ACC-SAV", **goal}, self.IDS),
                         f or self.f, TODAY)

    def test_clean_goal(self):
        self.assertIsNone(clean_goal({"target": "abc"}, self.IDS))
        self.assertIsNone(clean_goal({"target": 0}, self.IDS))
        self.assertIsNone(clean_goal({"target": "nan"}, self.IDS))
        self.assertIsNone(clean_goal({"target": "inf"}, self.IDS))
        self.assertIsNone(clean_goal(None, self.IDS))
        g = clean_goal({"name": "x" * 99, "kind": "boat", "target": "40000", "target_date": "2029-13", "account_id": "ACC-XYZ"}, self.IDS)
        self.assertEqual((len(g["name"]), g["kind"], g["target"], g["target_date"], g["account_id"]), (60, "other", 40000.0, None, None))
        self.assertIsNone(clean_goal({"target": 1, "target_date": "1999-01"}, self.IDS)["target_date"])
        self.assertEqual(clean_goal({"target": 1, "target_date": "2029-12", "account_id": "ACC-SAV"}, self.IDS)["account_id"], "ACC-SAV")

    def test_progress_and_capacity(self):
        d = self.plan()
        self.assertEqual((d["saved"], d["remaining"], d["progress"]), (300.0, 2700.0, 0.1))
        full = [m for m in self.f["months"] if not m["partial"]][-12:]
        self.assertEqual(self.f["kpis"]["pillar3a_in_12m"], 1500.0)
        expected = sum(m["net"] for m in full) / len(full) - 1500.0 / len(full)
        self.assertAlmostEqual(d["capacity"], round(expected, 2), places=2)
        self.assertGreater(d["capacity"], 0)

    def test_levers(self):
        d = self.plan()
        self.assertTrue(all(l["category"] in dict(GOAL_LEVERS) and l["saving"] >= 20 for l in d["levers"]))
        cats = [l["category"] for l in d["levers"]]
        self.assertIn("Shopping", cats)
        self.assertNotIn("Eating out", cats)  # 30% of CHF 60 = 18, below the threshold
        self.assertEqual(d["plan_capacity"], round(d["capacity"] + sum(l["saving"] for l in d["levers"]), 2))

    def test_eta_with_and_without_plan(self):
        d = self.plan()
        months_now = math.ceil(d["remaining"] / d["capacity"])
        months_plan = math.ceil(d["remaining"] / d["plan_capacity"])
        self.assertEqual((d["months_at_current_pace"], d["eta_current"]), (months_now, _add_months(TODAY, months_now)))
        self.assertEqual((d["months_with_plan"], d["eta_plan"]), (months_plan, _add_months(TODAY, months_plan)))
        self.assertLessEqual(d["eta_plan"], d["eta_current"])
        self.assertIsNone(d["required_per_month"])
        self.assertGreaterEqual(len(d["projection"]), months_plan)
        self.assertEqual(d["milestones"][-1]["plan_month"], d["eta_plan"])

    def test_target_date(self):
        d = self.plan(target_date="2027-11")
        self.assertEqual(d["months_to_target_date"], 12)
        self.assertEqual(d["required_per_month"], 225.0)
        for past in ("2026-11", "2025-01"):  # this month or already past: no "per month needed"
            self.assertIsNone(self.plan(target_date=past)["required_per_month"])

    def test_already_reached(self):
        d = self.plan(target=200)
        self.assertEqual((d["remaining"], d["progress"], d["months_at_current_pace"], d["eta_plan"]), (0.0, 1.0, 0, "2026-11"))
        self.assertTrue(all(m["reached"] for m in d["milestones"]))

    def test_nothing_left_over(self):
        f = build_facts(raw_customer(extra_spend=2000.0), TODAY)
        d = self.plan(f)
        self.assertLessEqual(d["capacity"], 0)
        self.assertIsNone(d["eta_current"])
        self.assertIsNone(d["months_at_current_pace"])
        self.assertEqual(d["plan_capacity"], sum(l["saving"] for l in d["levers"]))
        self.assertIsNotNone(d["eta_plan"])  # the levers alone still make it reachable
        self.assertTrue(all(p["current"] == d["saved"] for p in d["projection"]))

    def test_without_account_starts_from_zero(self):
        d = plan_goal(clean_goal({"target": 1000, "account_id": "GONE"}, self.IDS), self.f, TODAY)
        self.assertEqual((d["saved"], d["account_id"], d["account_path"]), (0.0, None, None))
        json.dumps(d)

    def test_no_goal(self):
        self.assertIsNone(plan_goal(None, self.f, TODAY))


class GoalLayout(unittest.TestCase):
    def setUp(self):
        base = build_facts(raw_customer(reminder=False), TODAY)
        self.goal = clean_goal({"name": "Sports car", "kind": "car", "target": 3000, "account_id": "ACC-SAV"}, {"ACC-SAV"})
        self.f = {**base, "dream": plan_goal(self.goal, base, TODAY)}

    def test_dream_comes_right_after_status(self):
        p = new_profile("CUST-T")
        apply_answers(p, {"view": "overview", "focus": ["goal", "spending"], "tone": "factual", "goal": self.goal}, None, {"ACC-SAV"})
        self.assertEqual(p["goal"]["name"], "Sports car")
        modules = build_layout(p, self.f)["modules"]
        self.assertEqual([m["id"] for m in modules[:2]], ["status", "dream"])
        self.assertEqual(modules[1]["title"], "Sports car")

    def test_goal_ignored_without_goal_topic(self):
        p = new_profile("CUST-T")
        apply_answers(p, {"view": "overview", "focus": ["spending"], "tone": "factual", "goal": self.goal}, None, {"ACC-SAV"})
        self.assertIsNone(p["goal"])

    def test_standard_view_is_the_same_for_everyone(self):
        layout = build_layout(new_profile("CUST-T") | STANDARD, {**self.f, "dream": None})
        self.assertEqual(layout["mode"], "balanced")
        self.assertNotIn("dream", [m["id"] for m in layout["modules"] + layout["more"]])


class Chat(unittest.TestCase):
    def setUp(self):
        base = build_facts(raw_customer(), TODAY)
        goal = clean_goal({"name": "Sports car", "kind": "car", "target": 3000, "account_id": "ACC-SAV"}, {"ACC-SAV"})
        self.f = {**base, "dream": plan_goal(goal, base, TODAY)}
        self.plain = {**base, "dream": None}

    def test_detect_intent(self):
        cases = {
            "Will my money last until payday?": "payday", "What's due next week?": "bills",
            "Where did my money go last month?": "spending", "How long until my sports car?": "dream",
            "Am I okay this month?": "status", "I have debts I can't pay": "help",
            "When is my credit card bill due?": "bills",  # "card" must not trigger the car goal
        }
        for question, intent in cases.items():
            self.assertEqual(chat.detect_intent(question, self.f), intent, question)
        self.assertNotEqual(chat.detect_intent("How long until my sports car?", self.plain), "dream")
        self.assertIsNone(chat.detect_intent("How did my portfolio do?", self.plain))  # no portfolio → no answer

    def test_exact_answers_come_from_the_facts(self):
        ml = self.f["money_left"]
        payday = chat.exact_answer("payday", self.f)
        self.assertTrue(numbers_are_grounded(payday["text"], json.dumps(ml) + " 25 Dec"))
        self.assertEqual("tight" in payday["text"], ml["projected_buffer"] < 0)
        squeezed = build_facts(raw_customer(extra_spend=2000.0), TODAY)
        self.assertIn("tight", chat.exact_answer("payday", squeezed)["text"])
        bills = chat.exact_answer("bills", self.f)
        self.assertIn("Zahnarzt", bills["text"])
        self.assertEqual(bills["links"][0]["path"], "/payments?tab=pending")
        spending = chat.exact_answer("spending", self.f)
        self.assertIn("Groceries", spending["text"])
        self.assertTrue(any(l["path"].startswith("/movements?") for l in spending["links"]))
        dream = chat.exact_answer("dream", self.f)
        self.assertIn("Sports car", dream["text"])
        self.assertIn("/accounts/ACC-SAV", dream["links"][0]["path"])
        self.assertIn("This needs your attention now", chat.exact_answer("status", self.f)["text"])
        self.assertIn("schulden.ch", chat.exact_answer("help", self.f)["text"])
        self.assertIsNone(chat.exact_answer(None, self.f)["text"])
        levers = [{"category": "Eating out", "saving": 50.0}, {"category": "Shopping", "saving": 200.0}]
        self.assertIn("shopping, CHF 200", chat.exact_answer("dream", {**self.f, "dream": {**self.f["dream"], "levers": levers}})["text"])
        reached = {**self.f, "dream": {**self.f["dream"], "remaining": 0.0}}
        self.assertIn("already saved enough", chat.exact_answer("dream", reached)["text"])

    @unittest.skipIf(llm.ENABLED, "runs without a model")
    def test_answer_without_model(self):
        r = asyncio.run(chat.answer([{"role": "user", "content": "What's due next week?"}], self.f, {"tone": "factual"}))
        # The message format: the exact answer's first line is the bold key, the rest explains it.
        key, body = chat.split_key(chat.exact_answer("bills", self.f)["text"])
        self.assertEqual((r["source"], r["intent"], r["key"], r["text"]), ("facts", "bills", key, body))
        self.assertTrue(key.startswith("Coming up in the next 30 days"))
        r = asyncio.run(chat.answer([{"role": "user", "content": "Tell me a joke"}], self.f, {"tone": "factual"}))
        self.assertEqual((r["source"], r["intent"]), ("facts", None))
        self.assertTrue(r["suggestions"])
        json.dumps(r)

    def test_number_guard_allows_small_counts(self):
        self.assertFalse(numbers_are_grounded("You have 3 bills.", "{}"))
        self.assertTrue(numbers_are_grounded("You have 3 bills.", "{}", allow_small=12))
        self.assertFalse(numbers_are_grounded("Save 13 francs.", "{}", allow_small=12))


class Memories(unittest.TestCase):
    def setUp(self):
        self.f = build_facts(raw_customer(), TODAY)
        self.p = new_profile("CUST-T")
        apply_answers(self.p, {"view": "calm", "focus": ["month"], "tone": "reassuring"}, None)

    def ids(self):
        return [m["id"] for m in memory.all_memories(self.f, self.p)]

    def test_derived_from_data_and_profile(self):
        items = memory.all_memories(self.f, self.p)
        sources = {m["source"] for m in items}
        self.assertIn("data", sources)
        self.assertIn("you", sources)
        salary = next(m for m in items if m["id"] == "data:salary")
        self.assertIn("25th", salary["text"])
        self.assertTrue(salary["path"].startswith("/movements?ids="))
        json.dumps(items)

    def test_edit_delete_restore_derived(self):
        self.assertTrue(memory.edit(self.p, "data:salary", "My salary comes on the 20th.", self.f))
        salary = next(m for m in memory.all_memories(self.f, self.p) if m["id"] == "data:salary")
        self.assertEqual(salary["text"], "My salary comes on the 20th.")
        self.assertTrue(salary["edited"])
        self.assertTrue(memory.delete(self.p, "data:salary", self.f))
        self.assertNotIn("data:salary", self.ids())
        self.assertEqual(memory.deleted_count(self.f, self.p), 1)
        memory.restore(self.p)
        self.assertIn("data:salary", self.ids())

    def test_own_memories(self):
        item = memory.add(self.p, "  I want to retire at 60  ")
        self.assertEqual(item["text"], "I want to retire at 60")
        self.assertIn(item["id"], self.ids())
        self.assertTrue(memory.edit(self.p, item["id"], "Retire at 62", self.f))
        self.assertTrue(memory.delete(self.p, item["id"], self.f))
        self.assertNotIn(item["id"], self.ids())
        self.assertIsNone(memory.add(self.p, "   "))
        self.assertFalse(memory.edit(self.p, "nope", "x y z", self.f))
        self.assertFalse(memory.delete(self.p, "nope", self.f))

    def test_import_text_bullets(self):
        text = "# ChatGPT memory\n- Lives in Zurich with partner\n* Prefers Python\n1. Wants to buy a sports car\n\n---\n- Lives in Zurich with partner\n"
        r = memory.preview(text, "memories.md")
        self.assertEqual(r["origin"], "ChatGPT")
        self.assertEqual([i["text"] for i in r["items"]], ["Lives in Zurich with partner", "Prefers Python", "Wants to buy a sports car"])
        self.assertTrue(r["items"][2]["relevant"])
        self.assertFalse(r["items"][1]["relevant"])

    def test_import_json_shapes(self):
        self.assertEqual(memory.parse_import('["Has two kids", "Likes jazz"]'), ["Has two kids", "Likes jazz"])
        self.assertEqual(memory.parse_import('{"memories": [{"content": "Saves for a house"}, {"text": "Rents a flat"}]}'),
                         ["Saves for a house", "Rents a flat"])
        self.assertEqual(memory.guess_origin("", "claude_export.json"), "Claude")
        self.assertEqual(memory.parse_import("42"), [])  # a bare number is no memory
        self.assertEqual(memory.parse_import(""), [])
        self.assertEqual(memory.parse_import("ChatGPT memory:\n- Plans to renovate the kitchen"), ["Plans to renovate the kitchen"])
        self.assertTrue(memory.is_relevant("Plans to renovate the kitchen"))

    def test_import_adds_with_origin(self):
        for text in ["Has two kids", "Saves for a house"]:
            memory.add(self.p, text, source="import", origin="Gemini")
        imported = [m for m in memory.all_memories(self.f, self.p) if m["source"] == "import"]
        self.assertEqual(len(imported), 2)
        self.assertEqual(imported[0]["origin"], "Gemini")

    def test_chat_background(self):
        memory.add(self.p, "Partner pays half the rent")
        notes = memory.for_chat(self.f, self.p)
        self.assertTrue(any("Partner pays half the rent" in n for n in notes))


class Sections(unittest.TestCase):
    def test_detailed_view_opens_with_the_charts(self):
        p = new_profile("CUST-T")
        apply_answers(p, {"view": "deep", "focus": ["spending"], "tone": "expert"}, None)
        layout = build_layout(p, build_facts(raw_customer(), TODAY))
        sections = {m["id"]: m["section"] for m in layout["modules"]}
        self.assertEqual(layout["mode"], "detailed")
        self.assertEqual((sections.get("networth"), sections.get("cashflow")), ("overview", "overview"))
        p = new_profile("CUST-T")
        apply_answers(p, {"view": "overview", "focus": ["spending"], "tone": "factual"}, None)
        sections = {m["id"]: m["section"] for m in build_layout(p, build_facts(raw_customer(), TODAY))["modules"]}
        self.assertNotEqual(sections.get("cashflow"), "overview")

    def test_sections_and_sizes(self):
        f = build_facts(raw_customer(), TODAY)
        p = new_profile("CUST-T")
        apply_answers(p, {"view": "overview", "focus": ["spending"], "tone": "factual"}, None)
        layout = build_layout(p, {**f, "dream": None})
        self.assertEqual(layout["sections"][0]["id"], "overview")
        for m in layout["modules"]:
            self.assertIn(m["section"], ("top", "overview", "goal", "spending", "wealth"))
            self.assertTrue(1 <= m["size"] <= 12)
        self.assertEqual(len({s["id"] for s in layout["sections"]}), len(layout["sections"]))


class RulesAndAnalyst(unittest.TestCase):
    """The new alert rules (R1, R3, R7, R9, R11) and the analyst metrics."""

    def test_overdraft_names_the_date_and_a_step(self):
        raw = raw_customer()
        raw["upcoming"]["items"].append({"due_date": "2026-12-15", "debit_account_id": "ACC-PRIV", "type": "qr_bill",
                                         "payee_name": "Steueramt", "amount": 2000.0, "currency": "CHF", "amount_chf": 2000.0,
                                         "description": "Steuern", "source_id": "PAY-9"})
        f = build_facts(raw, TODAY)
        a = next(x for x in f["alerts"] if x["id"] == "shortfall-bills")
        self.assertEqual(a["severity"], "urgent")
        self.assertIn("15 Dec", a["title"])
        self.assertTrue(a["step"].startswith("Ask ") or a["step"].startswith("Move "))

    def test_duplicate_charge_is_urgent(self):
        raw = raw_customer()
        for n in (1, 2):
            raw["bookings"].append(booking(900 + n, TODAY - timedelta(days=1), -129.0, "Digitec", "debit_card"))
        f = build_facts(raw, TODAY)
        a = next(x for x in f["alerts"] if x["id"].startswith("suspicious"))
        self.assertEqual(a["severity"], "urgent")
        self.assertEqual(len(a["booking_ids"]), 2)

    def test_price_increase_only_for_fixed_amounts(self):
        raw = raw_customer()
        for k, amount in enumerate([49.0, 49.0, 49.0, 59.0]):
            raw["bookings"].append(booking(800 + k, TODAY - timedelta(days=95 - 30 * k), -amount, "Fitness AG", "direct_debit"))
        for k, amount in enumerate([118.0, 95.0, 101.0, 141.0]):  # usage-based bill: no alert
            raw["bookings"].append(booking(850 + k, TODAY - timedelta(days=96 - 30 * k), -amount, "Stadtwerk", "direct_debit"))
        f = build_facts(raw, TODAY)
        ids = [a["id"] for a in f["alerts"]]
        self.assertIn("price-Fitness AG", ids)
        self.assertNotIn("price-Stadtwerk", ids)

    def test_target_alerts_only_with_own_target(self):
        f = {"portfolio": {"allocation": {"asset_class": [{"label": "Aktien", "value_chf": 93.0, "weight_pct": 93.0},
                                                          {"label": "Obligationen", "value_chf": 7.0, "weight_pct": 7.0}]}}}
        self.assertEqual(target_alerts(f, None), [])
        alerts = target_alerts(f, {"Aktien": 0.8, "Obligationen": 0.2})
        self.assertEqual(len(alerts), 2)
        self.assertIn("Equities", alerts[0]["title"])
        self.assertEqual(status_of(alerts), "attention")
        self.assertIsNone(profiles.clean_target({"Aktien": 0.5}))  # must add up to 100%

    def test_returns_and_drawdown(self):
        raw = raw_customer()
        # A tiny portfolio: 1000 at the start, +100 deposit, value 1150 a year later → about +4.8% money-weighted.
        months = sorted({b["booking_date"][:7] for b in raw["bookings"]})
        raw["portfolio"] = {"total_value_chf": 1150.0, "invested_chf": 1100.0, "allocation": {"asset_class": []}}
        points = [{"date": f"{m}-28", "value_chf": 1000.0 + 150.0 * i / (len(months) - 1)} for i, m in enumerate(months)]
        raw["performance"] = raw["performance_3y"] = {"points": points}
        raw["portfolio_transactions"] = {"items": [{"trade_date": f"{months[2]}-15", "side": "buy", "amount_chf": 100.0, "fees_chf": 1.0}]}
        f = build_facts(raw, TODAY)
        self.assertIsNotNone(f["drawdown"])
        self.assertLessEqual(f["drawdown"]["max_pct"], 0)
        self.assertEqual(f["fees"][-1]["trading"] + sum(x["trading"] for x in f["fees"][:-1]), 1.0)
        json.dumps(f)


class ChatGuardrails(unittest.TestCase):
    """Reliability first: exact answers for known questions, no investment advice, clean headlines."""

    def test_investment_advice_is_never_answered_by_the_model(self):
        for q in ("Sollte ich mehr Obligationen kaufen?", "Should I buy more ETFs?", "Lohnt es sich, Aktien zu verkaufen?"):
            self.assertTrue(chat.is_advice_request(q), q)
        for q in ("Kann ich Lina eine Winterjacke kaufen?", "How did my portfolio do?", "What's due next?"):
            self.assertFalse(chat.is_advice_request(q), q)
        f = build_facts(raw_customer(), TODAY)
        r = asyncio.run(chat.answer([{"role": "user", "content": "Should I buy more stocks?"}], f, new_profile("X")))
        self.assertEqual(r["intent"], "advice")
        self.assertIn("investment advice", r["key"])  # the bold key says it first

    def test_message_format_parsing(self):
        good = chat._parse('Sure! {"key": "Yes, but keep it small.", "body": "Little is left.", "step": null, '
                           '"memories_used": ["m-1"], "remember": ["Wants a jacket for Lina."]}')
        self.assertEqual((good["key"], good["step"], good["memories_used"]), ("Yes, but keep it small.", None, ["m-1"]))
        self.assertIsNone(chat._parse("Just plain text, no JSON."))
        self.assertIsNone(chat._parse('{"body": "no key"}'))
        self.assertEqual(chat.split_key("One. Two. Three."), ("One.", "Two. Three."))

    def test_chat_slots_put_the_right_figure_in(self):
        f = build_facts(raw_customer(), TODAY)
        slots = chat.chat_slots(f, "A jacket for 80 francs?")
        month = [m for m in f["months"] if not m["partial"]][-1]
        key = "kept_m1"  # named by recency: m1 = the last full month
        self.assertIn(key, slots)
        self.assertIn(number_slots._month(month["month"]), slots[key].means)
        filled = chat._fill({"key": f"You kept {{{key}}}.", "body": "Jacket: {asked_1}.", "step": None,
                             "memories_used": [], "remember": []}, slots)
        self.assertIn(slots[key].value, filled["key"])
        self.assertIn("80", filled["body"])
        # A figure written directly, or an unknown placeholder, is rejected (the correction round follows).
        self.assertIsNone(chat._fill({"key": "You kept CHF 999.", "body": "", "step": None}, slots))
        self.assertIsNone(chat._fill({"key": "You kept {made_up}.", "body": "", "step": None}, slots))

    def test_a_total_cannot_be_called_a_daily_amount(self):
        f = build_facts(raw_customer(), TODAY)
        slots = chat.chat_slots(f, "A jacket for 80 francs?")
        wrong = {"key": "Only {left_after_asked_1} per day.", "body": "", "step": None}
        right = {"key": "Only {per_day_after_asked_1} per day.", "body": "", "step": None}
        self.assertIsNotNone(chat.unit_mismatch(wrong, slots))
        self.assertIsNone(chat._fill(wrong, slots))
        self.assertIsNone(chat.unit_mismatch(right, slots))
        self.assertIsNotNone(chat._fill(right, slots))

    def test_parse_tolerates_line_breaks_and_broken_json(self):
        newline = chat._parse('{"key": "Ja, knapp.", "body": "Erste Zeile.\nZweite Zeile.", "step": null}')
        self.assertEqual(newline["body"], "Erste Zeile. Zweite Zeile.")
        broken = chat._parse('{"key": "Yes, it fits.", "body": "Well above "usual".", "step": "Enjoy it." "remember": []}')
        self.assertEqual(broken["key"], "Yes, it fits.")
        self.assertEqual(broken["step"], "Enjoy it.")

    def test_correction_names_the_loose_figures(self):
        loose = chat.direct_figures({"key": "About 3 to 4 months.", "body": "You'd need CHF 48'108 for four months.",
                                     "step": "Check {left_until_payday}."})
        self.assertIn("48'108", loose)
        self.assertIn("four", loose)

    def test_affordability_verdict_is_computed(self):
        f = build_facts(raw_customer(), TODAY)
        ml = f["money_left"]
        self.assertIn("does not fit", chat.affordability(f, f"Can I buy a sofa for {int(ml['after_bills']) + 500}?"))
        self.assertIn("fits", chat.affordability(f, "Can I afford a coffee for 1?"))
        self.assertIsNone(chat.affordability(f, "How am I doing?"))

    def test_best_and_worst_month_are_exact(self):
        f = build_facts(raw_customer(), TODAY)
        self.assertEqual(chat.detect_intent("Was war mein bester Monat beim Sparen?", f), "best_month")
        self.assertEqual(chat.detect_intent("Which was my most expensive month?", f), "worst_month")
        best = max([m for m in f["months"] if not m["partial"] and m["month"].startswith("2026")], key=lambda m: m["net"])
        self.assertIn(chat._fmt_chf(best["net"]), chat.exact_answer("best_month", f)["text"])

    def test_remember_suggestions_are_not_duplicates(self):
        self.assertTrue(chat._same_memory("Lina braucht eine Winterjacke vor Weihnachten.",
                                          ["Lina needs a winter jacket before Christmas."]))
        self.assertFalse(chat._same_memory("Wants to retire early in the mountains.",
                                           ["Lina needs a winter jacket before Christmas."]))

    def test_relevant_memories_and_usage(self):
        f = build_facts(raw_customer(), TODAY)
        p = new_profile("X")
        apply_answers(p, {"depth": "ok", "focus": ["month"]}, None)
        for i in range(12):
            memory.add(p, f"Filler note number {i} about nothing")
        memory.add(p, "Lina needs a winter jacket", source="chat")
        picked = memory.relevant(f, p, "Can I buy Lina a jacket?", k=5)
        self.assertEqual(picked[0]["text"], "Lina needs a winter jacket")
        memory.record_usage(p, [picked[0]["id"]])
        used = next(m for m in memory.all_memories(f, p) if m["id"] == picked[0]["id"])
        self.assertEqual((used["used"], used["source"], used["topic"]), (1, "chat", "From our chats"))

    def test_known_questions_get_the_exact_answer(self):
        f = build_facts(raw_customer(), TODAY)
        r = asyncio.run(chat.answer([{"role": "user", "content": "How much is left until payday?"}], f, new_profile("X")))
        self.assertEqual(r["source"], "facts")
        self.assertIn("CHF", r["text"])


class PersonalFacts(unittest.TestCase):
    def test_target_alerts_are_rebuilt_not_stacked(self):
        from app.main import _personal  # regression: setting a target twice used to duplicate its alerts
        f = build_facts(raw_customer(), TODAY)
        f["portfolio"] = {"allocation": {"asset_class": [{"label": "Aktien", "value_chf": 93.0, "weight_pct": 93.0}]}}
        p = new_profile("X")
        p["allocation_target"] = {"Aktien": 0.5}
        once = _personal(f, p)
        twice = _personal(once, p)
        self.assertEqual(sum(a["id"].startswith("target-") for a in twice["alerts"]), 1)
        p["allocation_target"] = None
        cleared = _personal(twice, p)
        self.assertEqual(sum(a["id"].startswith("target-") for a in cleared["alerts"]), 0)
        self.assertEqual(cleared["status"], f["status"])


class OnboardingAgain(unittest.TestCase):
    def test_answering_again_keeps_memories_and_log_types(self):
        """Regression: an empty log became a dict when the questions were answered again (500 error)."""
        old = {"log": [], "memories": [{"id": "m-1", "text": "x", "source": "you"}], "memory_edits": {},
               "memory_usage": {"m-1": {"count": 2, "last": None}}}
        fresh = profiles.carry_over(old, new_profile("X"))
        apply_answers(fresh, {"depth": "ok", "focus": []}, None)  # logs: needs a list
        self.assertIsInstance(fresh["log"], list)
        self.assertEqual(fresh["memories"][0]["id"], "m-1")
        self.assertEqual(fresh["memory_usage"]["m-1"]["count"], 2)
        self.assertEqual(profiles.carry_over({}, new_profile("Y"))["memory_edits"], {})


class Privacy(unittest.TestCase):
    def test_export_delete_and_migration(self):
        p = new_profile("CUST-PRIV")
        apply_answers(p, {"depth": "overview", "focus": ["spending"]}, None)
        exported = profiles.export(p)
        self.assertEqual(exported["profile"]["customer_id"], "CUST-PRIV")
        old = {"customer_id": "CUST-OLD", "onboarded": True, "detail": 0.88, "tone": "expert", "focus": ["invest"]}
        migrated = profiles.migrate({**new_profile("CUST-OLD"), **old, "schema_version": 1})
        self.assertEqual(migrated["schema_version"], 2)
        self.assertEqual(mode_of(migrated["detail"]), "detailed")
        self.assertEqual(migrated["tone"], "expert")
        public = profiles.public(p)
        self.assertNotIn("evidence", public["dimensions"]["depth"])


if __name__ == "__main__":
    unittest.main()
