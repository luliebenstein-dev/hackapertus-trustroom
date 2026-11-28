"""The everyday questions in German, answered directly from the facts.

The chat's exact answers (chat.exact_answer) are written in English and were translated by Apertus for a German
question. Live that took 6–12 seconds, mixed English into German ("bis zum Fri 25 Dec"), fell back to English when
Apertus timed out, and once returned the question itself as the answer ("Bin ich diesen Monat okay?"). Here the same
facts are written in German by the code: instant, and the same every time.

    Zahltag · Rechnungen (diese Woche / 30 Tage) · Bin ich okay? · Mein Ziel · Sparziele · Bester/teuerster Monat ·
    Depot · Hypothek · Hilfe bei Schulden
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from .insights import _fmt_chf

DAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
GERMAN = re.compile(r"[äöü]|\b(ich|mich|mir|mein\w*|wie|was|wann|wo|viel|habe|hab|bin|kann|ist|sind|und|bis|noch|"
                    r"diese\w*|nächste\w*|zahltag|rechnung\w*|fällig|bleibt)\b", re.I)

INTENTS = [
    ("help", r"\b(schulden\w*|kann (?:meine rechnungen |die rechnungen |das )?nicht (?:mehr )?(?:be)?zahlen|schuldenberatung|"
             r"budgetberatung|überfordert|betreibung\w*)\b"),
    ("salary", r"\b(wann kommt (?:mein |der )?lohn|wann (?:bekomme|kriege|erhalte) ich (?:meinen |den |mein )?(?:lohn|gehalt|salär)|"
               r"nächste\w* (?:lohn|gehalt|salär)|wann ist (?:der |mein )?zahltag)\b"),
    ("best_month", r"\b(bester (?:spar)?monat|besten (?:spar)?monat|am meisten gespart|welche\w* monat\w*.{0,30}gespart)\b"),
    ("worst_month", r"\b(teuerste\w* monat|schlechteste\w* monat|welche\w* monat\w*.{0,30}(?:am meisten ausgegeben|am teuersten))\b"),
    ("payday", r"\b(zahltag|bis zum lohn|bis zum nächsten lohn|bleibt (?:mir |noch )*(?:bis|übrig)|übrig bis|reicht (?:mein |das )?geld|"
               r"wie viel (?:habe|hab) ich noch|monatsende|ende des monats|nächste\w* lohn|wann kommt (?:mein |der )?lohn)\b"),
    ("bills", r"\b(fällig\w*|rechnung\w*|zahlungen|was kommt|abbuchung\w*|daueraufträge|was muss ich (?:noch )?zahlen)\b"),
    ("status", r"\b(bin ich (?:okay|ok|gut dran|im plus|auf kurs)|geht es mir (?:finanziell )?gut|alles (?:gut|ok|okay)|wie steh\w* ich|"
               r"überblick|muss ich (?:etwas|was) tun|sorgen machen|im minus|in den roten zahlen|überzogen|pleite)\b"),
    ("dream", r"\b(mein\w* ziel|wie lange (?:noch )?bis|wann (?:erreiche|habe) ich|wie weit bin ich|wie viel fehlt)\b"),
    ("savings", r"\b(notgroschen|notreserve|sparziel\w*|reserve)\b"),
    ("portfolio", r"\b(depot|portfolio|wertschriften|aktien|anlagen|rendite|performance)\b"),
    ("mortgage", r"\b(\w*hypothek\w*|tranche\w*|zinsbindung|hypothekarzins\w*)\b"),
]
# "Was ist der Unterschied zwischen SARON und Festhypothek?" is a general question for Apertus, not their own figures.
EXPLAIN = re.compile(r"\b(was ist|was sind|was bedeutet|was heisst|unterschied|erklär\w*|wie funktioniert|vor- und nachteile|"
                     r"vorteile|nachteile|lohnt sich|soll ich|sollte ich|besser)\b", re.I)


def _day(iso: str, today: date) -> str:
    d = date.fromisoformat(iso[:10])
    if d == today:
        return "heute"
    if d == today + timedelta(days=1):
        return "morgen"
    return f"{DAYS[d.weekday()]} {d.day}.{d.month}." + (f"{d.year}" if d.year != today.year else "")


def _month(ym: str | None) -> str:
    return f"{MONTHS[int(ym[5:7]) - 1]} {ym[:4]}" if ym else "–"


def detect(question: str, f: dict) -> str | None:
    q = question.lower()
    for intent, pattern in INTENTS:
        if re.search(pattern, q):
            if intent == "dream" and not f.get("dream"):
                continue
            if intent == "portfolio" and not f.get("portfolio"):
                continue
            if intent == "mortgage" and (not f.get("loans") or EXPLAIN.search(q)):
                continue
            return intent
    return None


def answer(question: str, f: dict) -> dict | None:
    """A German answer for a German everyday question, or None (then the chat answers as before)."""
    if not GERMAN.search(question):
        return None
    intent = detect(question, f)
    if not intent or (intent == "bills" and re.search(r"\b(ausgegeben|bezahlt|gekostet)\b", question, re.I)):
        return None  # "Wie viel habe ich für Rechnungen bezahlt?" is a spending question
    today = date.fromisoformat(f["today"])
    ml = f.get("money_left") or {}

    def msg(key: str, lines: list[str] = (), links: list[dict] | None = None, step: str | None = None) -> dict:
        return {"key": key, "text": "\n".join(x for x in lines if x), "step": step, "links": links or [], "source": "facts",
                "intent": intent}

    if intent == "salary" and f.get("payday"):
        p = f["payday"]
        return msg(f"Dein nächster Lohn kommt voraussichtlich am {_day(p['next_date'], today)}, in {p['days']} Tagen.",
                   [f"Zuletzt kamen am {_day(p['last_date'], today)} {_fmt_chf(p['last_amount'])} von {p['employer']}." if p.get("last_amount") else "",
                    f"Bis dahin bleiben dir nach den Rechnungen {_fmt_chf(ml['after_bills'])}." if ml.get("after_bills", 0) >= 0 else
                    f"Bis dahin fehlen dir nach den Rechnungen {_fmt_chf(-ml['after_bills'])}."],
                   [{"label": "Letzter Lohn", "path": f"/movements?ids={p['last_booking_id']}"}] if p.get("last_booking_id") else [])

    if intent == "payday" and f.get("payday"):
        left = ml["after_bills"]
        lines = [f"Das sind etwa {_fmt_chf(ml['per_day'])} pro Tag. Im Alltag gibst du sonst etwa {_fmt_chf(ml['typical_everyday_per_day'])} pro Tag aus."
                 if left > 0 else "Damit reichen die geplanten Rechnungen nicht; prüfe, ob du sie verschieben oder umbuchen kannst."]
        if left > 0 and ml.get("projected_buffer", 0) < 0:
            lines.append("Es wird also knapp diesen Monat.")
        if ml.get("bills_total"):
            lines.append(f"Schon abgezogen: {_fmt_chf(ml['bills_total'])} an geplanten Rechnungen.")
        key = (f"Bis zum Zahltag am {_day(ml['until'], today)} bleiben dir {_fmt_chf(left)} auf dem {ml['account_name']} "
               f"({ml['days']} Tage), nach allen geplanten Rechnungen." if left >= 0 else
               f"Bis zum Zahltag am {_day(ml['until'], today)} fehlen dir auf dem {ml['account_name']} {_fmt_chf(-left)}, "
               f"nach allen geplanten Rechnungen.")
        return msg(key, lines, [{"label": "Geplante Zahlungen", "path": "/payments?tab=pending"}])

    if intent == "bills":
        week = re.search(r"\b(woche|7 tage|sieben tage|bis sonntag)\b", question, re.I)
        today_only = re.search(r"\b(heute|morgen)\b", question, re.I)
        horizon = today + timedelta(days=1 if today_only else 7 if week else 30)
        items = [u for u in f.get("upcoming_30") or [] if date.fromisoformat(u["due_date"]) <= horizon
                 and not u.get("to_own_account")]  # a transfer to their own savings is not a bill
        span = "bis morgen" if today_only else "in den nächsten 7 Tagen" if week else "in den nächsten 30 Tagen"
        if not items:
            return msg(f"{span[0].upper() + span[1:]} ist nichts fällig.")
        total = sum(u["amount"] for u in items)
        lines = [f"• {_day(u['due_date'], today)}: {u['payee']}, {_fmt_chf(u['amount'])}" for u in items[:8]]
        if re.search(r"\b(nächste|naechste|als nächstes)\b", question, re.I):  # "Wann ist die nächste Rechnung fällig?"
            u = items[0]
            return msg(f"Die nächste Rechnung: {u['payee']}, {_fmt_chf(u['amount'])}, {'fällig ' if _day(u['due_date'], today) in ('heute', 'morgen') else 'am '}{_day(u['due_date'], today)}.",
                       [f"In den nächsten 30 Tagen sind es {len(items)} Rechnungen, zusammen {_fmt_chf(total)}." if len(items) > 1 else ""],
                       [{"label": "Zahlungen ansehen", "path": "/payments?tab=pending"}])
        if len(items) > 8:
            lines.append(f"… und {len(items) - 8} weitere.")
        return msg(f"Fällig {span}: {len(items)} Zahlung{'en' if len(items) != 1 else ''}, zusammen {_fmt_chf(total)}.", lines,
                   [{"label": "Zahlungen ansehen", "path": "/payments?tab=pending"}])

    if intent == "status" and re.search(r"\b(im minus|in den roten zahlen|überzogen|pleite)\b", question, re.I) and ml.get("account_name"):
        # "Bin ich im Minus?": yes or no first, from the balance; then what the bills leave until payday
        minus = ml["balance"] < 0
        key = (f"Ja: Dein {ml['account_name']} steht bei {_fmt_chf(ml['balance'])}." if minus else
               f"Nein, im Minus bist du nicht: Auf dem {ml['account_name']} liegen {_fmt_chf(ml['balance'])}.")
        after = ml.get("after_bills", 0)
        line = (f"Nach den Rechnungen bis zum Zahltag bleiben {_fmt_chf(after)}." if after >= 0 else
                f"Nach den Rechnungen bis zum Zahltag fehlen aber {_fmt_chf(-after)}.") if f.get("payday") else ""
        return msg(key, [line], [{"label": "Anstehende Zahlungen", "path": "/payments?tab=pending"}])

    if intent == "status":
        open_items = [a for a in f.get("alerts") or [] if a["severity"] in ("urgent", "attention")]
        left = f"Bis zum Zahltag bleiben dir nach den Rechnungen {_fmt_chf(ml['after_bills'])}." if f.get("payday") else ""
        if not open_items:
            return msg("Ja, dir geht es gut: Im Moment musst du nichts tun.", [left])
        urgent = [a for a in open_items if a["severity"] == "urgent"]
        key = ("Eine Sache braucht jetzt deine Aufmerksamkeit." if len(urgent) == 1 else
               f"{len(urgent)} Sachen brauchen jetzt deine Aufmerksamkeit." if urgent else
               f"Grundsätzlich ja, {len(open_items)} Punkt{'e sind' if len(open_items) != 1 else ' ist'} aber einen Blick wert.")
        first = open_items[0]
        links = [{"label": first["action"]["label"], "path": first["action"]["path"]}] if first.get("action") else []
        return msg(key, [left, "Was genau, steht oben in deiner Übersicht, mit je einem nächsten Schritt."], links)

    if intent == "dream" and f.get("dream"):
        d = f["dream"]
        if d["remaining"] <= 0:
            return msg(f"{d['name']}: Das Geld dafür hast du schon zusammen ({_fmt_chf(d['saved'])} von {_fmt_chf(d['target'])}).")
        lines = []
        if d.get("eta_current") and d.get("capacity", 0) > 0:
            lines.append(f"Bei deinem heutigen Tempo (etwa {_fmt_chf(d['capacity'])} im Monat) erreichst du es etwa im {_month(d['eta_current'])}.")
        else:
            lines.append("Im Moment bleibt im Schnitt nichts übrig, deshalb zählt der Plan.")
        if d.get("levers") and d.get("eta_plan"):
            big = max(d["levers"], key=lambda l: l["saving"])
            cat = {"Eating out": "auswärts essen", "Shopping": "Shopping", "Leisure & travel": "Freizeit & Reisen",
                   "Phone, internet & subscriptions": "Abos"}.get(big["category"], big["category"])
            lines.append(f"Mit dem Plan in deinem TrustRoom ({_fmt_chf(d['plan_capacity'])} im Monat) etwa im {_month(d['eta_plan'])}. "
                         f"Der grösste Hebel: {cat}, {_fmt_chf(big['saving'])} im Monat.")
        if d.get("required_per_month") and d.get("target_date"):
            lines.append(f"Bis {_month(d['target_date'])} bräuchtest du {_fmt_chf(d['required_per_month'])} im Monat.")
        return msg(f"{d['name']}: {_fmt_chf(d['saved'])} von {_fmt_chf(d['target'])} ({round(d['progress'] * 100)}%).", lines,
                   [{"label": "Konto", "path": d["account_path"]}] if d.get("account_path") else [],
                   "Ändern kannst du dein Ziel jederzeit hier, z. B. «Neues Ziel: Weltreise für CHF 20'000».")

    if intent == "savings" and f.get("goals"):
        g = f["goals"][0]
        return msg(f"{g['account_name']}: {_fmt_chf(g['current'])} von {_fmt_chf(g['target'])} ({round(g['progress'] * 100)}%).",
                   [], [{"label": "Konto ansehen", "path": g["path"]}])

    if intent in ("best_month", "worst_month"):
        full = [m for m in f["months"] if not m["partial"]]
        pool = [m for m in full if m["month"].startswith(str(today.year))] or full[-12:]
        this_year = bool(pool) and pool[0]["month"].startswith(str(today.year))
        if not pool:
            return msg("Dafür gibt es noch nicht genug ganze Monate.")
        name = (lambda ym: MONTHS[int(ym[5:7]) - 1]) if this_year else _month
        where = f"{today.year}" if this_year else "In den letzten 12 Monaten"
        if intent == "best_month":
            m = max(pool, key=lambda x: x["net"])
            return msg(f"{where} hast du im {name(m['month'])} am meisten gespart: {_fmt_chf(m['net'])}.",
                       [f"Eingenommen {_fmt_chf(m['income'])}, ausgegeben {_fmt_chf(m['spending'])}."],
                       [{"label": f"Buchungen {_month(m['month'])}", "path": m["movements_path"]}])
        m = max(pool, key=lambda x: x["spending"])
        return msg(f"{where} war der {name(m['month'])} am teuersten: {_fmt_chf(m['spending'])} ausgegeben.",
                   [f"Eingenommen in dem Monat: {_fmt_chf(m['income'])}."],
                   [{"label": f"Buchungen {_month(m['month'])}", "path": m["movements_path"]}])

    if intent == "portfolio" and f.get("portfolio"):
        p = f["portfolio"]
        return msg(f"Dein Depot ist {_fmt_chf(p['value'])} wert; einbezahlt hast du insgesamt {_fmt_chf(p['invested'])}.",
                   [f"In den letzten 12 Monaten hat sich der Wert um {_fmt_chf(p['value_change_1y'])} verändert, davon "
                    f"{_fmt_chf(p['net_contributions_1y'])} neue Einzahlungen.", "Das ist eine Übersicht, keine Anlageberatung."],
                   [{"label": "Depot öffnen", "path": p["path"]}])

    if intent == "mortgage" and f.get("loans"):
        L = f["loans"]
        dated = [x for x in L["tranches"] if x.get("maturity_date")] or L["tranches"]  # a SARON tranche may run without end date
        t = min(dated, key=lambda x: x.get("maturity_date") or "9999")  # the next one to mature
        last_year = today.year - 1
        # "Wie viel Hypothekarzins habe ich letztes Jahr bezahlt?": what was paid, from the interest bookings
        if L.get("interest_last_year") is not None and re.search(
                rf"\b(bezahlt\w*|gezahlt\w*|belastet|abgebucht|{last_year}|letztes jahr|letzten jahr|vorjahr)\b", question, re.I):
            ids = L.get("interest_last_year_ids") or []
            paid = f"CHF {L['interest_last_year']:,.2f}".replace(",", "'")
            return msg(f"{last_year} hast du {paid} Hypothekarzins bezahlt.",
                       [f"Das sind {len(ids)} Zinsbelastungen auf deine Tranchen." if ids else "",
                        f"Zu den heutigen Sätzen sind es etwa {_fmt_chf(L['annual_interest'])} im Jahr."],
                       ([{"label": f"Zinsbuchungen {last_year}", "path": f"/movements?ids={','.join(ids)}"}] if ids else [])
                       + [{"label": "Hypothek öffnen", "path": t["path"]}])
        # "Wann läuft meine Festhypothek aus?": the next maturity, the time left, and the other tranches
        if t.get("maturity_date") and re.search(r"\b(wann|läuft|laufen|ausl\w*|abl\w*|endet|enden|fällig|verlänger\w*|erneuer\w*|restlaufzeit)\b", question, re.I):
            d = date.fromisoformat(t["maturity_date"][:10])
            months_left = (d.year - today.year) * 12 + d.month - today.month
            rest = sorted((x for x in dated if x is not t and x.get("maturity_date")), key=lambda x: x["maturity_date"])
            return msg(f"Als Nächstes läuft deine {t['product']} aus: am {_day(t['maturity_date'], today)}, in {months_left} Monat{'en' if months_left != 1 else ''}.",
                       [f"Es geht um {_fmt_chf(t['balance'])} zu {t['rate']}%.",
                        ("Danach: " + "; ".join(f"{x['product']} ({_fmt_chf(x['balance'])}) am {_day(x['maturity_date'], today)}" for x in rest) + ".") if rest else ""],
                       [{"label": "Hypothek öffnen", "path": t["path"]}],
                       step="Ein Angebot für die Verlängerung kannst du im Chat hochladen, ich vergleiche es mit deinen Tranchen." if months_left <= 12 else None)
        return msg(f"Deine Hypothek: {_fmt_chf(L['total'])} in {len(L['tranches'])} Tranche{'n' if len(L['tranches']) != 1 else ''}, "
                   f"etwa {_fmt_chf(L['annual_interest'])} Zins im Jahr.",
                   [f"Als Nächstes läuft {t['product']} aus ({_fmt_chf(t['balance'])} zu {t['rate']}%), am {_day(t['maturity_date'], today)}."],
                   [{"label": "Hypothek öffnen", "path": t["path"]}])

    if intent == "help":
        return msg("Du musst das nicht allein lösen.",
                   ["Kostenlos und vertraulich: Budgetberatung Schweiz (budgetberatung.ch) für dein Budget, und Schuldenberatung "
                    "Schweiz (schulden.ch), wenn sich Rechnungen stapeln.", "Dein TrustRoom bietet dir nie neue Kredite an."])
    return None
