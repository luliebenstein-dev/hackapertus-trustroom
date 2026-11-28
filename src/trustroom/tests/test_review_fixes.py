"""The review before the demo: web only with consent, the Japan question from the customer's own goal, widgets from the
chat (never a transfer), documents read inside the bank and checked by the code."""
import asyncio
import unittest
from unittest import mock

from app import afford, chat, documents, forecast, purchase, rent, transfers, websearch, whytight, widgets

LUKAS = {
    "customer": {"id": "CUST-001", "language": "de"},
    "kpis": {"liquidity": 58699.68, "avg_monthly_spending_3m": 12027.17},
    "goals": [{"account_id": "ACC-LT", "account_name": "Sparkonto Langfristig", "label": "Japanreise 2027: CHF 12'000",
               "target": 12000.0, "current": 37566.29, "progress": 1.0, "monthly_change_6m": 0, "eta_month": None,
               "path": "/accounts/ACC-LT"}],
    "dream": None,
    "payday": {"last_date": "2026-11-25", "last_amount": 8742.35, "last_booking_id": "BK-02330", "employer": "Limmatblau Versicherungen AG"},
    "loans": None, "portfolio": {"value": 1}, "accounts": [],
}

PAYSLIP = """## Lohnabrechnung November 2026

Meier Lukas Auszahlungsdatum

25.11.2026

| Lohnart                                            | Basis     | Ansatz   | Betrag CHF   | Jan-Nov CHF   |
|----------------------------------------------------|-----------|----------|--------------|---------------|
| 1000 Monatslohn                                    |           |          | 10'269.23    | 112'961.53    |
| Bruttolohn                                         |           |          | 10'269.23    | 119'985.91    |
| 5010 AHV/IV/EO                                     | 10'269.23 | 5.30 %   | -544.27      | -6'359.26     |
| Total Abzüge                                       |           |          | -1'526.88    | -17'340.06    |
| Nettolohn                                          |           |          | 8'742.35     | 102'645.85    |
| Auszahlung                                         |           |          | 8'742.35     |               |

Überweisung auf IBAN CH06 0888 8000 0044 1002 0 (ti&m Demo Bank, Privatkonto Lukas Meier), Valuta 25.11.2026.
"""

OFFER = """Zürich, 5. November 2026

## Offerte FA-2026-1187: Japan zur Kirschblüte, 3. - 19. April 2027

Lieber Herr Meier, hier unser Vorschlag für Ihre Reise.

## Preisübersicht

| Leistung                         | Beschreibung              |   Anz. | Preis    | Total CHF   |
|----------------------------------|---------------------------|--------|----------|-------------|
| Flüge                            | SWISS Zürich - Tokyo      |      2 | 1'365.00 | 2'730.00    |
| Total Arrangement für 2 Personen | Total Arrangement für 2 Personen |        |          | 9'055.00    |

| Nicht inbegriffen (Richtwerte)                                                           | CHF      |
|------------------------------------------------------------------------------------------|----------|
| Verpflegung, Eintritte, lokale Transporte für 2 Personen (ca. CHF 85 pro Person und Tag) | 2'800.00 |

- Gültigkeit dieser Offerte: bis 15.12.2026.
"""


class WebOnlyWithConsent(unittest.TestCase):
    def test_a_price_question_asks_first_and_sends_nothing(self):
        searched = []

        async def fake(q):
            searched.append(q)
            return []
        profile = {}
        with mock.patch.object(purchase, "_search_all", fake), mock.patch.multiple(websearch, ENABLED=True):
            out = asyncio.run(purchase.answer("Was kostet ein Porsche Panamera?", LUKAS, profile))
        self.assertEqual(searched, [])
        self.assertEqual(out["intent"], "price_consent")
        self.assertEqual(out["consent"]["query"], "Porsche Panamera Preis Schweiz")
        self.assertEqual(out["consent"]["queries"][0], "Porsche Panamera Preis Schweiz")  # every search that would go out, shown
        self.assertEqual(profile["pending_goal"]["name"], "Porsche Panamera")             # "CHF 120'000" still works as an answer

    def test_after_the_yes_exactly_the_shown_searches_go_out(self):
        searched = []

        async def fake(q):
            searched.append(q)
            return []
        with mock.patch.object(purchase, "_search_all", fake), mock.patch.multiple(websearch, ENABLED=True):
            asyncio.run(purchase.answer("Was kostet ein Porsche Panamera?", LUKAS, {}, approved="Porsche Panamera Preis Schweiz"))
        self.assertEqual(sorted(searched), sorted(purchase._queries("Porsche Panamera")))

    def test_a_trip_is_searched_as_a_trip(self):
        name = purchase.product_from_question("Was kostet eine zweiwöchige Japanreise?")
        self.assertEqual(name, "Zweiwöchige Japanreise")  # no "E" left over from "eine"
        self.assertEqual(purchase._queries(name), ["Zweiwöchige Japanreise Preis Schweiz", "Zweiwöchige Japanreise Kosten",
                                                   "Zweiwöchige Japanreise ab CHF", "Zweiwöchige Japanreise Angebot CHF",
                                                   "Zweiwöchige Japanreise Kosten pro Person"])  # no "Neupreis", no "kaufen"
        for q, want in [("Was kostet ein Porsche Panamera?", "Porsche Panamera"), ("Was kostet einen Kaffee?", "Kaffee"),
                        ("Kann ich mir eine Kreuzfahrt leisten?", "Kreuzfahrt"), ("Was kostet das iPhone 17?", "iPhone 17"),
                        ("Can I afford an e-bike?", "E-bike")]:
            self.assertEqual(purchase.product_from_question(q), want, q)
        self.assertIn("Neupreis", " ".join(purchase._queries("Porsche Panamera")))  # things keep their shopping searches

    def test_the_japan_question_is_not_a_product(self):
        q = "Kann ich mir die Japan-Reise mit meinen aktuellen Ersparnissen leisten?"
        self.assertEqual(purchase.product_from_question(q), "Japan-Reise")


class JapanFromTheOwnGoal(unittest.TestCase):
    def test_reference_question_german_and_english(self):
        for q in ["Kann ich mir die Japan-Reise mit meinen aktuellen Ersparnissen leisten?",
                  "Can I afford the Japan trip with my current savings?"]:
            self.assertTrue(afford.wanted(q, LUKAS), q)
        out = afford.answer("Kann ich mir die Japan-Reise mit meinen aktuellen Ersparnissen leisten?", LUKAS, True)
        self.assertEqual(out["key"], "Ja, dafür hast du genug gespart: CHF 37'566 für CHF 12'000.")
        self.assertIn("Für dein Sparziel «Japanreise 2027» hast du CHF 12'000 vorgesehen.", out["text"])
        self.assertIn("nach dem Bezahlen blieben dort CHF 25'566", out["text"])
        self.assertIn("CHF 58'700", out["text"])
        self.assertEqual(out["links"], [{"label": "Sparkonto Langfristig", "path": "/accounts/ACC-LT"}])
        en = afford.answer("Can I afford the Japan trip with my current savings?", LUKAS, False)
        self.assertTrue(en["key"].startswith("Yes, you have saved enough for it"))

    def test_with_the_uploaded_offer_its_price_counts(self):
        doc = {"id": "a" * 12, "name": "Reiseofferte_Japan.pdf", "kind": "travel_offer", "markdown": OFFER,
               "fields": documents.extract(OFFER, "travel_offer"), "uploaded": 1}
        offer = documents.offer_price(doc)
        self.assertEqual(offer["price"], 11855.0)  # 9'055 package + 2'800 not included (guide value)
        out = afford.answer("Kann ich mir die Japan-Reise leisten?", LUKAS, True, offer)
        self.assertIn("Laut Offerte: CHF 9'055 + CHF 2'800 = CHF 11'855", out["text"])
        self.assertIn("geplant hattest du CHF 12'000", out["text"])
        self.assertTrue(out["key"].startswith("Ja, das ist gedeckt"))
        self.assertEqual([q["text"] for q in out["quotes"]], ["Total Arrangement für 2 Personen: 9'055.00",
                         "Verpflegung, Eintritte, lokale Transporte für 2 Personen (ca. CHF 85 pro Person und Tag): 2'800.00"])  # each line on its own

    def test_no_goal_no_match(self):
        self.assertFalse(afford.wanted("Kann ich mir ein Auto leisten?", LUKAS))
        self.assertFalse(afford.wanted("Wie viel habe ich für Reisen ausgegeben?", LUKAS))  # not an affordability question


class WidgetsNotTransfers(unittest.TestCase):
    REF = ["Erstelle mir ein Widget mit allen Zahlungen der nächsten 30 Tage",
           "Can you create a widget listing payments due in the next 30 days?"]

    def test_reference_question_is_a_widget_not_a_transfer(self):
        for q in self.REF:
            self.assertFalse(transfers.is_request(q), q)
            self.assertTrue(widgets.is_request(q), q)
            out = widgets.answer(q, LUKAS, q.startswith("Erstelle"))
            self.assertEqual(out["widget"], {"module": "upcoming", "days": 30, "title": "Payments in the next 30 days"})
        self.assertEqual(widgets.answer(self.REF[0], LUKAS, True)["key"], "Hier ist dein Widget: Zahlungen der nächsten 30 Tage.")

    def test_real_transfers_still_are(self):
        for q in ["Überweise 50 an Max Muster CH93 0076 2011 6238 5295 7", "Schick Lisa 30.-", "Zahle 100 CHF auf mein Sparkonto"]:
            self.assertTrue(transfers.is_request(q), q)

    def test_refine_the_last_widget(self):
        last = {"module": "upcoming", "days": 30}
        self.assertTrue(widgets.is_request("nur die nächsten 14 Tage", last))
        self.assertFalse(widgets.is_request("nur die nächsten 14 Tage", None))
        self.assertFalse(widgets.is_request("Can you show me my monthly spending over the last 6 months as a chart?", last))
        self.assertFalse(widgets.is_request("Wie viel habe ich in den letzten 14 Tagen ausgegeben?", last))
        self.assertEqual(widgets.answer("nur die nächsten 14 Tage", LUKAS, True, last)["widget"]["days"], 14)
        self.assertEqual(widgets.answer("only the next week", LUKAS, False, last)["widget"]["days"], 7)
        self.assertEqual(widgets.answer("nächsten 60 Tage", LUKAS, True, last)["widget"]["days"], 30)  # the bank knows 30 days

    def test_what_the_customer_does_not_have(self):
        out = widgets.answer("Widget für meine Hypothek", LUKAS, True)
        self.assertNotIn("widget", out)
        self.assertEqual(out["key"], "Dafür finde ich nichts: Du hast bei uns keine Hypothek.")


class DocumentsReadInsideTheBank(unittest.TestCase):
    def test_a_figure_from_a_document_is_only_ever_quoted(self):
        doc = {"id": "c" * 12, "name": "Offerte.pdf", "kind": "travel_offer", "markdown": OFFER, "fields": {}, "uploaded": 1}
        wrong = {"key": "Nicht inbegriffen sind Verpflegung (ca. CHF 932 pro Person und Tag).", "text": "", "source": "apertus",
                 "checked": True, "quotes": []}
        with mock.patch("app.chat.answer", mock.AsyncMock(return_value=wrong)), mock.patch("app.llm.ENABLED", True), \
                mock.patch("app.profile.load", return_value={"ui": {}}):
            out = asyncio.run(documents.ask_apertus("Was ist nicht inbegriffen?", doc, LUKAS, True))
        self.assertNotIn("932", str(out))
        self.assertEqual(out["key"], "Das steht dazu in deinem Dokument:")
        self.assertTrue(any("ca. CHF 85 pro Person und Tag" in q["text"] for q in out["quotes"]))  # found by the bank, quoted

    def test_only_questions_about_the_document_go_to_it(self):
        payslip = {"kind": "payslip"}
        offer = {"kind": "travel_offer"}
        self.assertFalse(documents.about("Kann ich mir die Japan-Reise mit meinen aktuellen Ersparnissen leisten?", payslip))
        self.assertTrue(documents.about("Kann ich mir diese Reise leisten?", offer))
        self.assertTrue(documents.about("Does the salary on this payslip match what I received?", payslip))
        self.assertTrue(documents.about("Wie viel geht an die Pensionskasse?", payslip))
        self.assertFalse(documents.about("Wie viel habe ich im Oktober ausgegeben?", payslip))

    def test_kinds(self):
        self.assertEqual(documents.kind_of(PAYSLIP), "payslip")
        self.assertEqual(documents.kind_of(OFFER), "travel_offer")
        self.assertEqual(documents.kind_of("## Zinsausweis 2025\nHypothek"), "interest_statement")

    def test_payslip_figures_come_from_their_rows(self):
        f = documents.extract(PAYSLIP, "payslip")
        self.assertEqual(f["net"]["value"], 8742.35)
        self.assertEqual(f["net"]["quote"], "Auszahlung: 8'742.35")
        self.assertEqual(f["gross"]["value"], 10269.23)
        self.assertEqual((f["month"], f["payout_date"], f["iban_end"]), ("2026-11", "2026-11-25", "0020"))

    def test_payslip_matches_the_account_to_the_centime(self):
        doc = {"id": "b" * 12, "name": "Lohnabrechnung.pdf", "kind": "payslip", "markdown": PAYSLIP,
               "fields": documents.extract(PAYSLIP, "payslip"), "uploaded": 1}
        out = documents.payslip_check(doc, LUKAS, True)
        self.assertEqual(out["key"], "Ja, das stimmt: CHF 8'742.35 sind am 25.11.2026 auf deinem Konto eingegangen.")
        self.assertEqual(out["links"][0]["path"], "/movements?ids=BK-02330")
        off = documents.payslip_check(doc, {**LUKAS, "payday": {**LUKAS["payday"], "last_amount": 8642.35}}, True)
        self.assertEqual(off["key"], "Nein, es gibt eine Differenz von CHF 100.00.")
        other = documents.payslip_check(doc, {**LUKAS, "payday": {**LUKAS["payday"], "last_date": "2026-10-25"}}, True)
        self.assertIn("passt nicht zur letzten Lohnzahlung", other["key"])

    def test_amounts_are_only_amounts(self):
        self.assertIsNone(documents._amount("5.30 %"))
        self.assertIsNone(documents._amount("25.11.2026"))
        self.assertEqual(documents._amount("-1'526.88"), -1526.88)
        self.assertEqual(documents._amount("9'055.00"), 9055.0)


class RentAndInterestExactly(unittest.TestCase):
    JANA = {"today": "2026-11-27", "loans": None,
            "months": [{"month": m, "partial": m == "2026-11"} for m in ("2026-07", "2026-08", "2026-09", "2026-10", "2026-11")],
            "upcoming_30": [{"due_date": "2026-11-27", "payee": "Immobilien Aareblick AG", "amount": 1390.0}]}
    BOOKINGS = [
        {"booking_id": "B1", "booking_date": "2026-08-28", "amount": -1390.0, "counterparty_name": "Immobilien Aareblick AG", "booking_text": "Dauerauftrag Immobilien Aareblick AG, Miete September"},
        {"booking_id": "B2", "booking_date": "2026-09-28", "amount": -1390.0, "counterparty_name": "Immobilien Aareblick AG", "booking_text": "Dauerauftrag Immobilien Aareblick AG, Miete Oktober"},
        {"booking_id": "B3", "booking_date": "2026-10-28", "amount": -1390.0, "counterparty_name": "Immobilien Aareblick AG", "booking_text": "Dauerauftrag Immobilien Aareblick AG, Miete November"},
        {"booking_id": "B4", "booking_date": "2026-10-27", "amount": 2200.0, "counterparty_name": "Sara Keller", "booking_text": "Gutschrift Sara Keller, Anteil Miete & Haushalt"},
        {"booking_id": "B5", "booking_date": "2026-10-25", "amount": 5743.0, "counterparty_name": "Arbeitgeber AG", "booking_text": "Lohn Oktober"},
    ]

    def run_rent(self, q, bookings, facts=None):
        class R:
            def __init__(self, items): self.items = items
            def raise_for_status(self): pass
            def json(self): return {"items": self.items}

        class C:
            def __init__(self, *a, **k): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            async def get(self, url, headers=None, params=None):
                return R([b for b in bookings if params["from"] <= b["booking_date"] <= params["to"]])
        with mock.patch("app.rent.httpx.AsyncClient", C):
            return asyncio.run(rent.answer("t", q, facts or self.JANA, q[0] in "MW"))

    def test_rent_each_month_from_the_bookings(self):
        self.assertTrue(rent.wanted("Did I pay my rent in each of the last 3 months?"))
        out = self.run_rent("Did I pay my rent in each of the last 3 months?", self.BOOKINGS)
        self.assertEqual(out["key"], "Yes, your rent was paid in each of the last 3 months.")
        self.assertEqual(out["text"], "To Immobilien Aareblick AG: 28 Aug CHF 1'390 (rent for September); 28 Sep CHF 1'390 (rent for October); "
                                      "28 Oct CHF 1'390 (rent for November). The next one is due on 27 Nov.")
        self.assertNotIn("5'743", out["text"])  # the salary is not rent (live, Apertus said it was)
        self.assertEqual(out["links"][0]["path"], "/movements?ids=B1,B2,B3")

    def test_a_missing_month_is_named(self):
        out = self.run_rent("Did I pay my rent in each of the last 3 months?", self.BOOKINGS[:1] + self.BOOKINGS[2:])
        self.assertEqual(out["key"], "No: I find no rent payment in September 2026.")

    def test_homeowners_pay_no_rent(self):
        out = self.run_rent("Did I pay my rent in each of the last 3 months?", [], {**self.JANA, "loans": {"total": 1}})
        self.assertEqual(out["key"], "You don't pay rent: you live in your own home.")

    def test_interest_paid_last_year_not_todays_rate(self):
        f = {"today": "2026-11-27", "money_left": {}, "months": [], "loans": {"total": 862500.0, "annual_interest": 8425.0, "interest_last_year": 8673.38,
             "interest_last_year_ids": ["I1", "I2"], "tranches": [
                 {"product": "Festhypothek 10 Jahre", "balance": 400000.0, "rate": 1.05, "maturity_date": "2029-03-31", "path": "/loans/L1"},
                 {"product": "Festhypothek 8 Jahre", "balance": 350000.0, "rate": 0.95, "maturity_date": "2027-03-31", "path": "/loans/L2"}]}}
        out = chat.exact_answer("mortgage", f, "How much mortgage interest did we pay in 2025, and when does my next tranche mature?")
        self.assertTrue(out["text"].startswith("In 2025 you paid CHF 8'673.38 in mortgage interest (2 interest bookings)."))
        self.assertIn("The next tranche to mature: Festhypothek 8 Jahre (CHF 350'000 at 0.95%)", out["text"])


class ScenariosAndTraceableFigures(unittest.TestCase):
    F = {"today": "2026-11-27", "fixed_monthly": 2500.0, "kpis": {"liquidity": 9000.0}, "payday": {"last_amount": 3000.0},
         "accounts": [{"name": "Privatkonto", "type": "current", "balance": 6000.0}, {"name": "Jugendsparkonto Lina", "type": "savings", "balance": 3000.0}],
         "money_left": {"typical_everyday_per_day": 50.0},
         "upcoming_30": [{"due_date": "2026-11-30", "amount": 400.0, "payee": "Zahnarzt"}, {"due_date": "2026-12-05", "amount": 80.0, "payee": "X"}],
         "months": [{"month": f"2025-{m:02d}", "income": 4000.0, "spending": 3800.0 if m != 12 else 5200.0, "partial": False} for m in range(1, 13)]
                   + [{"month": f"2026-{m:02d}", "income": 4000.0, "spending": 3900.0, "partial": m == 11} for m in range(1, 12)]}

    def test_the_months_asked_for_are_projected(self):
        q = "Komme ich in den nächsten 3 Monaten in einen Engpass?"
        self.assertTrue(forecast.wanted(q, self.F))
        self.assertFalse(forecast.wanted("Wie viel habe ich in den letzten 3 Monaten ausgegeben?", self.F))
        p = forecast.project(self.F, 3, forecast.scenario(q))
        # today 6'000, still due in November: the 400 bill + 3 days × 50 = 550 -> 5'450 at the end of November
        self.assertEqual([r["month"] for r in p["rows"]], ["2026-12", "2027-01", "2027-02"])
        self.assertEqual(p["rows"][0]["end"], 5450 + 4000 - 5200)   # December: last December spent more than the 6-month average
        self.assertEqual(p["rows"][0]["low"], 5450 + 1000 - 5200)   # before the salary: the usual other income only, everything spent
        self.assertEqual(p["rows"][1]["spending"], 3900)             # January: the 6-month average is higher than last January (3'800)
        out = forecast.answer(q, self.F, True)
        self.assertEqual(len(out["chart"]["labels"]), 3)
        self.assertTrue(out["links"][0]["path"].startswith("/movements?from=2025-12-01&to=2025-12-31"))

    def test_scenarios_change_the_projection(self):
        self.assertEqual(forecast.scenario("Was wäre, wenn ich jeden Monat 500 mehr ausgebe?")["monthly"], 500)
        self.assertEqual(forecast.scenario("what if I spend 300 less a month")["monthly"], -300)
        once = forecast.scenario("Was wäre, wenn ich im Januar CHF 2000 für Ferien ausgebe?")
        self.assertEqual((once["once"], once["once_month"]), (2000.0, 1))
        self.assertTrue(forecast.scenario("Und wenn mein Lohn wegfällt?")["no_salary"])
        self.assertTrue(forecast.wanted("Und wenn mein Lohn wegfällt?", self.F))
        base = forecast.project(self.F, 3, forecast.scenario("x"))["rows"][-1]["end"]
        lost = forecast.project(self.F, 3, forecast.scenario("Und wenn mein Lohn wegfällt?"))["rows"][-1]["end"]
        self.assertEqual(base - lost, 3 * 3000)
        self.assertEqual(forecast.project(self.F, 3, forecast.scenario("x"))["left_out"], ["Jugendsparkonto Lina"])  # a child's money is not theirs
        jan = forecast.project(self.F, 3, once)["rows"]
        self.assertEqual(jan[1]["spending"], 3900 + 2000)  # January 2027: the higher of last January and the average, plus the trip

    def test_figures_lead_to_their_bookings(self):
        slots = {"out_m1": chat.number_slots.Slot("CHF 3'900", "Money out, October"), "balance_privatkonto": chat.number_slots.Slot("CHF 2'000", "Balance")}
        f = {"months": self.F["months"], "accounts": [{"account_id": "A", "name": "Privatkonto", "path": "/accounts/A"}],
             "categories": {"last_month": {"rows": []}, "last_3_months": {"rows": []}}}
        out = chat.with_paths(slots, f)
        self.assertEqual(out["out_m1"].path, "/movements?from=2026-10-01&to=2026-10-31&direction=debit")
        self.assertEqual(out["balance_privatkonto"].path, "/accounts/A")
        figs = chat.figures_in("Im Oktober gingen CHF 3'900 raus.", out)
        self.assertEqual(figs[0]["path"], "/movements?from=2026-10-01&to=2026-10-31&direction=debit")


class WhyTight(unittest.TestCase):
    def test_the_reason_from_the_data(self):
        f = {"today": "2026-11-27", "payday": {"last_amount": 3002.0}, "accounts": [{"account_id": "P", "path": "/accounts/P"}],
             "money_left": {"account_id": "P", "account_name": "Privatkonto", "bills_total": 2950.2, "after_bills": 124.96,
                            "typical_everyday_per_day": 57.93, "expected_everyday": 1621.98, "projected_buffer": -1497.02,
                            "bills": [{"due_date": "2026-11-27", "payee": "Talgut", "amount": 1640.0}, {"due_date": "2026-11-30", "payee": "Zahnarzt", "amount": 440.0}]},
             "missing_income": [{"payer": "Patrick", "usual_amount": 1050.0, "last_date": "2026-10-22", "last_booking_id": "BK-1"}],
             "kpis": {"spending_mtd": 2440.22, "spending_mtd_baseline": 2850.51, "spending_mtd_path": "/movements?x"},
             "alerts": [{"severity": "urgent", "step": "Pay the CHF 440 now."}]}
        self.assertTrue(whytight.wanted("Warum ist es diesen Monat so knapp?", f))
        out = whytight.answer("Warum ist es diesen Monat so knapp?", f, True)
        self.assertEqual(out["key"], "Weil bis zum Zahltag noch CHF 2'950.20 an Rechnungen anstehen: Danach bleiben nur CHF 124.96.")
        self.assertIn("Talgut CHF 1'640 (Fr 27.11.)", out["text"])
        self.assertIn("fehlt diesen Monat noch die Zahlung von Patrick (sonst CHF 1'050", out["text"])
        self.assertIn("An deinen Ausgaben liegt es nicht", out["text"])
        self.assertEqual(out["step"], "Pay the CHF 440 now.")
        self.assertTrue(all(fig.get("path") for fig in out["figures"]))


if __name__ == "__main__":
    unittest.main()
