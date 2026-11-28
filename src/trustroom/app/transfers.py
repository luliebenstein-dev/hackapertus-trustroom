"""Transfers from the TrustRoom: the customer says who gets what; the bank checks it; only the customer's click sends it.

    chat: "Überweise CHF 50 an Max Muster, CH93 0076 2011 6238 5295 7"      or the Pay tab
        │
        ▼
    parse()      the code reads amount, IBAN, recipient, message and own-account transfers from the sentence.
                 Apertus only helps with a sentence the rules can't read, and only fields that literally appear in it
                 are accepted (the amount and the IBAN must be in the customer's own words).
        ▼
    prepare()    matches the recipient with the customer's history (payees and bookings), validates the IBAN, then the
                 safety check: first payment to someone, IBAN that belongs to someone else, changed bank details,
                 foreign account, unusually large amount, more than is on the account or left until payday, and the
                 words scammers make people use ("safe account", "customs fee", "crypto", …).
        ▼
    draft        kept on the server for 15 minutes. The customer sees who, how much, from where, when, and the check.
        ▼
    confirm()    only by a click of the customer. A risky draft first asks "Do you know this person?"; without
                 that answer the server refuses. Creates a pending payment through the bank's API (POST /payments).

The model never sends money and never decides that something is safe: every signal comes from the rules below.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from datetime import date
from urllib.parse import quote

import httpx

from . import bank, lang, llm
from .insights import _fmt_chf, _fmt_day, _norm_iban, _d

DRAFT_SECONDS = 15 * 60
_drafts: dict[str, dict] = {}       # draft id -> {customer_id, payment body, risk, created}
_created: dict[str, set[str]] = {}  # customer id -> payment ids created here (may be undone while pending)

# --- Reading a sentence ----------------------------------------------------------------------------------

VERBS = (r"überweis\w*|ueberweis\w*|schick\w*|send\w*|transfer\w*|zahl\w*|bezahl\w*|pay|wire|move|verschieb\w*|"
         r"überträg\w*|übertrag\w*|gib|give|virement|bonifico")
VERB = re.compile(r"\b(" + VERBS + r")\b", re.I)
PAST = re.compile(r"\b(did|has|have|was|were|arrived|angekommen|ist .* (an|ein)gegangen|hat .* bezahlt|wann|when|"
                  r"how (do|can) i|wie (kann|mache|geht))\b", re.I)
# Capitals only: with lowercase allowed, "DE89 3704 0044 0532 0130 00 for the customs fee" read "for" and "the" as part
# of the IBAN (in German "für" stopped it by chance). A lowercase IBAN is written in capitals before it is read.
IBAN = re.compile(r"\b([A-Z]{2}\d{2}(?:[ ]?[0-9A-Z]{1,4}){3,8})\b")
_IBAN_LOWER = re.compile(r"\b[a-z]{2}\d{2}(?:[ ]?[0-9a-z]{1,4}){3,8}\b")
_CUR = r"(?:chf|fr\.?|franken|francs?|sfr\.?)"
AMOUNT = re.compile(r"(?:" + _CUR + r"\s*(\d[\d'’]*(?:[.,]\d{1,2})?))|(?:(\d[\d'’]*(?:[.,]\d{1,2})?)\s*(?:" + _CUR
                    + r"|\.-|\.–|-\.?))|(?<![\w.,'’])(\d{1,3}(?:['’]\d{3})+|\d+)(?:[.,](\d{1,2}))?(?![\w'’%])", re.I)
MESSAGE = re.compile(r"(?:\b(?:für|for|wegen|betreff|mitteilung|message|reference|zweck|purpose)\b\s*:?\s*)(.+)$", re.I)
# "an Max Muster", "to Anna Keller", "ans Sparkonto", "auf mein Sparkonto"
TO_NAME = re.compile(r"\b(?:an|to|ans|aufs|auf|zu|zum|zur|nach|for)\s+(?:den |die |das |dem |der |my |mein\w* |the )?"
                     r"([A-ZÄÖÜ0-9][\w&.'’\-]*(?:\s+(?:[A-ZÄÖÜ][\w&.'’\-]*|AG|GmbH|SA|von|van|de|del|di))*)")
FROM_ACC = re.compile(r"\b(?i:von|vom|from|ab)\s+(?i:dem |meinem |my |the )?([A-ZÄÖÜ][\w\-]*(?:\s+[A-ZÄÖÜ][\w\-]*)*)")
# "send Max 50", "schick Lisa 30.-": a name right after the verb
VERB_NAME = re.compile(r"\b(?i:" + VERBS + r")\s+(?i:bitte |please )?([A-ZÄÖÜ][a-zäöüéèà]+(?:\s+(?:[A-ZÄÖÜ][a-zäöüéèà]+|AG|GmbH|SA))?)\b")
STOP = {"Ich", "I", "Bitte", "Please", "CHF", "Fr", "Franken", "Geld", "Money", "Euro", "IBAN", "Konto", "Account", "Morgen",
        "Heute", "Today", "Tomorrow", "Den", "Die", "Das", "The", "Mein", "Meine", "My", "Er", "Sie", "Ihm", "Ihr"}


# "Erstelle mir ein Widget mit allen Zahlungen der nächsten 30 Tage" opened a CHF 30 transfer: "Zahlungen" matched the
# verb and "30 Tage" the amount. A list, an overview, a widget or a period is never a transfer, unless they say "überweise".
_NOT_A_TRANSFER = re.compile(r"\b(widget\w*|dashboard\w*|kachel\w*|liste\w*|list\w*|übersicht\w*|overview|anstehend\w*|upcoming|"
                             r"fällig\w*|faellig\w*|due|zeig\w*|show\w*|welche\w*|which|wie viele?|how (?:much|many)|"
                             r"(?:nächsten|naechsten|next|letzten|last|kommenden|coming)\s+\d+\s+(?:tage?n?|days?|wochen?|weeks?|monate?n?|months?))\b", re.I)
_SURELY_A_TRANSFER = re.compile(r"\b(überweis\w*|ueberweis\w*|send money|geld schick\w*|wire)\b", re.I)


# A question about money, not an order: "What is the maximum I can pay into pillar 3a?", "Wie viel kann ich überweisen?".
# "Can you send CHF 50 to Max?" stays an order (it doesn't start with a question word).
_QUESTION = re.compile(r"^\s*(?:what|what's|how|when|why|where|which|who|is|are|does|do|should|wie|was|wann|warum|wieso|weshalb|"
                       r"wo|welche\w*|wer|ist|sind|soll|sollte|lohnt)\b", re.I)


def is_request(text: str) -> bool:
    """A request to send money now (not a question about one that was sent, not 'how does a transfer work')."""
    if not text or not VERB.search(text) or PAST.search(text):
        return False
    if _NOT_A_TRANSFER.search(text) and not _SURELY_A_TRANSFER.search(text):
        return False
    if _QUESTION.search(text) and not IBAN.search(text):  # "What is the maximum I can pay into pillar 3a?" is a question
        return False
    t = IBAN.sub(" ", text)
    return bool(IBAN.search(text) or AMOUNT.search(t) or re.search(r"\b(überweis|ueberweis|transfer|send money|geld schick)", text, re.I))


def valid_iban(iban: str) -> bool:
    s = _norm_iban(iban)
    if not re.fullmatch(r"[A-Z]{2}\d{2}[0-9A-Z]{10,30}", s):
        return False
    if s[:2] in ("CH", "LI") and len(s) != 21:
        return False
    digits = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(digits) % 97 == 1


def format_iban(iban: str) -> str:
    s = _norm_iban(iban)
    return " ".join(s[i:i + 4] for i in range(0, len(s), 4))


def mask_iban(iban: str | None) -> str | None:
    if not iban:
        return None
    s = _norm_iban(iban)
    return f"{s[:4]} •••• {s[-4:]}" if len(s) > 8 else s


def _amount(text: str) -> float | None:
    t = IBAN.sub(" ", text)
    t = re.sub(r"\b(19|20)\d\d-\d\d-\d\d\b", " ", t)
    for m in AMOUNT.finditer(t):
        raw = m.group(1) or m.group(2)
        if raw is None:
            raw = m.group(3) + (("." + m.group(4)) if m.group(4) else "")
        raw = re.sub(r"['’]", "", raw).replace(",", ".")
        try:
            value = float(raw)
        except ValueError:
            continue
        if value > 0:
            return round(value, 2)
    return None


def _clean_name(name: str | None) -> str | None:
    if not name:
        return None
    words = [w for w in name.strip(" ,.;:").split() if w not in STOP]
    while words and (words[-1].lower() in ("iban", "chf", "fr", "für", "for", "mit", "with", "und", "and") or re.fullmatch(r"[\d'’.,\-]+", words[-1])):
        words.pop()
    out = " ".join(words).strip(" ,.;:")
    return out if len(out) >= 2 else None


def parse(text: str) -> dict:
    """What the rules can read from one sentence: {amount, iban, name, message, from_hint}; missing fields are None."""
    text = (text or "").strip()
    text = _IBAN_LOWER.sub(lambda m: m.group(0).upper() if valid_iban(m.group(0)) else m.group(0), text)  # "ch93 0076 …"
    iban = IBAN.search(text)
    rest = IBAN.sub(" ", text)
    msg = MESSAGE.search(rest)
    message = msg.group(1).strip(" .!") if msg else None
    if message and _amount(message) is None and len(message) <= 140:
        rest = rest[:msg.start()]
    else:
        message = None
    name = None
    to = TO_NAME.search(rest)
    if to:
        name = _clean_name(to.group(1))
    if not name:
        vn = VERB_NAME.search(rest)
        if vn:
            name = _clean_name(vn.group(1))
    frm = FROM_ACC.search(rest)
    return {"amount": _amount(text), "iban": format_iban(iban.group(1)) if iban and valid_iban(iban.group(1)) else (iban.group(1) if iban else None),
            "name": name, "message": message, "from_hint": frm.group(1) if frm else None}


EXTRACT_PROMPT = """Extract a money transfer from the customer's sentence. Reply with ONE JSON object and nothing else:
{"recipient": "<name exactly as written, or null>", "amount": <number exactly as written, or null>,
 "iban": "<IBAN exactly as written, or null>", "message": "<payment reason as written, or null>"}
Never invent anything: a field that is not literally in the sentence is null."""


async def _apertus_fields(text: str) -> dict | None:
    """Apertus reads a sentence the rules couldn't; every field must literally appear in it, else it's dropped."""
    if not llm.ENABLED:
        return None
    try:
        r = await llm._client.chat.completions.create(model=llm.LLM_NAME, temperature=0, max_tokens=300,
                                                      messages=[{"role": "system", "content": EXTRACT_PROMPT},
                                                                {"role": "user", "content": text[:500]}])
        raw = re.sub(r"<think>.*?</think>", "", r.choices[0].message.content or "", flags=re.S)
        data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    except Exception as error:  # noqa: BLE001 - the rules' result stands
        print(f"transfer extraction failed: {error}", flush=True)
        return None
    low = text.lower()
    out = {}
    name = data.get("recipient")
    if isinstance(name, str) and name.strip() and name.strip().lower() in low:
        out["name"] = name.strip()
    amount = data.get("amount")
    if isinstance(amount, (int, float)) and amount > 0 and _amount(text) == round(float(amount), 2):
        out["amount"] = round(float(amount), 2)
    iban = data.get("iban")
    if isinstance(iban, str) and _norm_iban(iban) and _norm_iban(iban) in _norm_iban(text):
        out["iban"] = format_iban(iban)
    return out  # the message only ever comes from the rules ("für …", "for …"), never from the model


# --- Who is it? ------------------------------------------------------------------------------------------

COMPANY = re.compile(r"\b(AG|GmbH|SA|Sàrl|Sarl|Ltd|Inc|LLC|Genossenschaft|Verein|Stiftung|Stadt|Kanton|Gemeinde|Praxis|"
                     r"Versicherung|Kasse|Bank|Schule|Kita|Verwaltung|Swisscom|Sunrise|Salt|SBB|Post)\b|"
                     r"(?:genossenschaft|praxis|versicherung|verwaltung|werk|werke)\b", re.I)


def _same_name(a: str, b: str) -> bool:
    a, b = a.lower().strip(), b.lower().strip()
    return a == b or (len(a) >= 3 and (a in b.split() or b.startswith(a + " ") or a in b)) if a and b else False


async def _context(token: str) -> dict:
    """Payees and own accounts, fresh from the bank (a payment changes them)."""
    async with httpx.AsyncClient(timeout=15) as http:
        payees = (await bank._get(http, "/payees", token)).get("items", [])
        accounts = (await bank._get(http, "/accounts", token)).get("items", [])
    return {"payees": payees, "accounts": accounts}


async def _history(token: str, name: str | None, iban: str | None) -> list[dict]:
    """Earlier outgoing bookings to this name or IBAN."""
    out: dict[str, dict] = {}
    async with httpx.AsyncClient(timeout=15) as http:
        for q in [x for x in (_norm_iban(iban) if iban else None, name) if x]:
            try:
                page = await bank._get(http, f"/bookings?q={quote(q)}&direction=debit&limit=200", token)
            except Exception:  # noqa: BLE001 - no history is a safe default (it only makes the check stricter)
                continue
            for b in page.get("items", []):
                if b.get("amount", 0) < 0:
                    out[b["booking_id"]] = b
    return list(out.values())


def _own_account(hint: str | None, accounts: list[dict]) -> dict | None:
    if not hint:
        return None
    h = hint.lower().strip()
    words = {"savings": "savings", "sparkonto": "savings", "spar": "savings", "privatkonto": "current", "private": "current",
             "lohnkonto": "current", "current": "current", "3a": "pillar3a", "säule": "pillar3a", "pillar": "pillar3a"}
    def rank(a: dict) -> int:  # "Sparkonto" is "Sparkonto Notgroschen" before "Jugendsparkonto Lina"
        n = a["name"].lower()
        return 0 if n == h else 1 if n.startswith(h) or h.startswith(n) else 2 if h in n.split() else 3 if h in n or n in h else 9
    best = sorted((a for a in accounts if rank(a) < 9), key=lambda a: (rank(a), len(a["name"])))
    if best:
        return best[0]
    kind = next((t for w, t in words.items() if w in h), None)
    same = [a for a in accounts if a["type"] == kind]
    return same[0] if len(same) == 1 else None


# --- The safety check ------------------------------------------------------------------------------------

SCAM_WORDS = re.compile(
    r"\b(crypto\w*|krypto\w*|bitcoin|btc|usdt|gift ?cards?|geschenkkarte\w*|paysafe\w*|google play|itunes|"
    r"western union|moneygram|safe account|sicherheitskonto|sicheres konto|customs|zoll\w*|gebühr für (?:das )?paket|"
    r"lottery|lotterie|gewinnspiel|you(?:'ve)? won|gewonnen|inheritance|erbschaft|investment opportunity|rendite garantiert|"
    r"guaranteed return|polizei|police|staatsanwalt|interpol|microsoft support|tech support|bank employee|bankmitarbeiter|"
    r"darling|schatz|liebling|my love|meine liebe|visum|visa fee|ticket to visit|flugticket)\b", re.I)


def _signal(level: str, title: str, text: str, kind: str) -> dict:
    return {"level": level, "title": title, "text": text, "kind": kind}


def check(body: dict, ctx: dict, history: list[dict], facts: dict, context_text: str = "") -> dict:
    """The safety check: signals with a level (ok / info / warn / high / block) and the overall verdict.

    verdict: "ok" (confirm), "careful" (confirm, with notes), "ask" (first: "Do you know this person?"), "blocked".
    """
    signals: list[dict] = []
    today = _d(facts["today"])
    amount = body["amount"]
    debit = next((a for a in ctx["accounts"] if a["account_id"] == body["debit_account_id"]), None)
    own = body["payment_type"] == "account_transfer"
    name = body.get("payee_name") or ""
    iban = _norm_iban(body.get("payee_iban"))

    if debit is None:
        signals.append(_signal("block", "Pick an account to pay from", "", "account"))
    else:
        balance = float(debit.get("current_balance_chf", debit.get("current_balance", 0)))
        if amount > balance:
            signals.append(_signal("block", "Not enough money on this account",
                                   f"{debit['name']} has {_fmt_chf(balance)}. Pick another account or a smaller amount.", "balance"))
        else:
            signals.append(_signal("ok", "Enough money on the account", f"{debit['name']}: {_fmt_chf(balance)} → "
                                   f"{_fmt_chf(balance - amount)} afterwards.", "balance"))
            ml = facts.get("money_left") or {}
            if not own and facts.get("payday") and ml.get("account_id", debit["account_id"]) == debit["account_id"] and debit["type"] == "current":
                left = ml.get("after_bills", 0) - amount
                if left < 0:
                    signals.append(_signal("warn", "Your bills until payday wouldn't be covered",
                                           f"After this and your scheduled bills you'd be {_fmt_chf(-left)} short before payday on "
                                           f"{_fmt_day(ml['until'], today)}.", "payday"))
                elif ml.get("days") and left / max(ml["days"], 1) < 0.5 * max(ml.get("typical_everyday_per_day") or 0, 1):
                    signals.append(_signal("warn", "It gets tight until payday",
                                           f"Afterwards {_fmt_chf(left)} remain for {ml['days']} days, about "
                                           f"{_fmt_chf(left / ml['days'])} a day.", "payday"))
        purpose = (debit.get("purpose") or "").lower()
        if any(w in purpose for w in ("nicht antasten", "don't touch", "do not touch")):
            signals.append(_signal("warn", f"You noted: “{debit.get('purpose')}”",
                                   f"This is the purpose you gave {debit['name']}.", "purpose"))

    if own:
        credit = next((a for a in ctx["accounts"] if a["account_id"] == body.get("credit_account_id")), None)
        signals.append(_signal("ok", "Between your own accounts", f"To {credit['name'] if credit else 'your account'}: the money stays yours.", "own"))
    else:
        if not valid_iban(iban):
            signals.append(_signal("block", "This IBAN isn't valid", "Probably a typo: please check it against the invoice or ask the recipient again.", "iban"))
        else:
            signals.append(_signal("ok", "IBAN is valid", "The check digits match.", "iban"))
        known_by_iban = [p for p in ctx["payees"] if _norm_iban(p.get("iban")) == iban]
        known_by_iban += [{"name": b.get("counterparty_name"), "payments_count": 1} for b in history
                          if _norm_iban(b.get("counterparty_iban")) == iban and b.get("counterparty_name")]
        known_by_name = [p for p in ctx["payees"] if _same_name(name, p["name"])]
        paid = [b for b in history if _norm_iban(b.get("counterparty_iban")) == iban or _same_name(name, b.get("counterparty_name") or "")]
        other_owner = next((p["name"] for p in known_by_iban if p.get("name") and not _same_name(name, p["name"]) and not _same_name(p["name"], name)), None)
        if other_owner:
            signals.append(_signal("high", "This IBAN belongs to someone else in your history",
                                   f"You've paid this IBAN before, but to “{other_owner}”, not “{name}”.", "mismatch"))
        old_ibans = {_norm_iban(p.get("iban")) for p in known_by_name if p.get("iban")} | \
                    {_norm_iban(b.get("counterparty_iban")) for b in history if _same_name(name, b.get("counterparty_name") or "") and b.get("counterparty_iban")}
        old_ibans.discard("")
        if old_ibans and iban not in old_ibans and valid_iban(iban):
            signals.append(_signal("high", "New bank details for someone you know",
                                   f"Until now you paid {name} to {', '.join(mask_iban(i) for i in sorted(old_ibans))}. Changed bank "
                                   "details in an e-mail or letter are a common scam: confirm them by phone, with a number you already had.",
                                   "changed"))
        if other_owner:  # payments to this IBAN went to someone else: they don't make this recipient "known"
            known_by_iban = []
            paid = [b for b in paid if _same_name(name, b.get("counterparty_name") or "")]
        count = max([p.get("payments_count") or 0 for p in known_by_name + known_by_iban] + [len(paid)])
        if count:
            last = max([b["booking_date"] for b in paid] + [p.get("last_payment_date") or "" for p in known_by_name], default="")
            signals.append(_signal("ok", "You've paid them before", f"{count} payment{'s' if count != 1 else ''}"
                                   + (f", the last on {_fmt_day(last, today)}." if last else "."), "known"))
            biggest = max([abs(b["amount"]) for b in paid], default=0)
            if biggest and amount > max(10 * biggest, biggest + 1000):  # a fake invoice in a known company's name
                signals.append(_signal("high", "Far more than you ever paid them",
                                       f"Your largest payment to them so far was {_fmt_chf(biggest)}. Fake invoices in the name of "
                                       "a company you know are common: check the amount on your account with them.", "unusual"))
            elif biggest and amount > max(3 * biggest, biggest + 300):
                signals.append(_signal("warn", "Much more than usual for this recipient",
                                       f"Your largest payment to them so far was {_fmt_chf(biggest)}.", "unusual"))
        else:
            signals.append(_signal("warn", "First payment to this recipient", "You've never paid this name or IBAN before.", "new"))
        if iban[:2] and iban[:2] not in ("CH", "LI"):
            signals.append(_signal("warn", "Account abroad", f"The IBAN is from {iban[:2]}. Money sent abroad is very hard to get back.", "foreign"))
        scam = SCAM_WORDS.search(f"{body.get('message') or ''} {context_text}")
        if scam:
            signals.append(_signal("high", "This sounds like a known scam",
                                   f"“{scam.group(0)}”: banks, the police or customs never ask you to send money to a private account, "
                                   "and real winnings never cost a fee.", "scam"))
        private = not COMPANY.search(name)
        balance = float(debit.get("current_balance_chf", debit.get("current_balance", 0))) if debit else 0
        if not count and private and (amount >= 500 or (balance and amount >= 0.5 * balance) or iban[:2] not in ("CH", "LI")):
            signals.append(_signal("high", "A large amount to a private person you've never paid",
                                   "That's how most scams look: someone you met online, a stranger in need, a too-good offer.", "stranger"))
        if balance and amount >= 0.9 * balance and amount >= 500:
            signals.append(_signal("warn", "Almost everything on this account",
                                   f"This takes {round(amount / balance * 100)}% of the money on {debit['name']}.", "everything"))

    levels = {s["level"] for s in signals}
    verdict = "blocked" if "block" in levels else "ask" if "high" in levels else "careful" if "warn" in levels else "ok"
    order = {"block": 0, "high": 1, "warn": 2, "info": 3, "ok": 4}
    return {"verdict": verdict, "signals": sorted(signals, key=lambda s: order[s["level"]])}


# --- Drafts and confirmation -----------------------------------------------------------------------------

class TransferError(Exception):
    def __init__(self, status: int, message: str, errors: dict | None = None):
        super().__init__(message)
        self.status, self.errors = status, errors or {}


def _purge() -> None:
    now = time.time()
    for key in [k for k, d in _drafts.items() if now - d["created"] > DRAFT_SECONDS]:
        _drafts.pop(key, None)


def options(facts: dict, ctx: dict) -> dict:
    """What the Pay form offers: own accounts (to pay from / to) and the people and companies paid most recently."""
    accounts = [{"account_id": a["account_id"], "name": a["name"], "type": a["type"],
                 "balance": round(float(a.get("current_balance_chf", a.get("current_balance", 0))), 2),
                 "iban": mask_iban(a.get("iban"))} for a in ctx["accounts"] if a["type"] != "pillar3a"]
    payees = sorted([p for p in ctx["payees"] if p.get("iban")], key=lambda p: p.get("last_payment_date") or "", reverse=True)
    return {"today": facts["today"], "accounts": accounts,
            "payees": [{"name": p["name"], "iban": format_iban(p["iban"]), "count": p.get("payments_count") or 0,
                        "last": p.get("last_payment_date"), "company": bool(COMPANY.search(p["name"]))} for p in payees[:14]]}


async def prepare(fields: dict, facts: dict, token: str, context_text: str = "") -> dict:
    """Validate the fields, run the safety check and keep a draft. Raises TransferError(422) with field errors."""
    _purge()
    ctx = await _context(token)
    accounts = {a["account_id"]: a for a in ctx["accounts"]}
    errors: dict[str, str] = {}
    try:
        amount = round(float(fields.get("amount") or 0), 2)
    except (TypeError, ValueError):
        amount = 0
    if amount <= 0:
        errors["amount"] = "How much?"
    elif amount > 1_000_000:
        errors["amount"] = "That's more than a TrustRoom transfer allows."
    debit_id = fields.get("debit_account_id") or next((a["account_id"] for a in ctx["accounts"] if a["type"] == "current"), None)
    if debit_id not in accounts:
        errors["debit_account_id"] = "Pick an account to pay from."
    credit_id = fields.get("credit_account_id")
    own = bool(credit_id)
    if own and (credit_id not in accounts or credit_id == debit_id):
        errors["credit_account_id"] = "Pick another one of your accounts."
    name = (fields.get("payee_name") or "").strip()
    iban = _norm_iban(fields.get("payee_iban"))
    if not own:
        if len(name) < 2:
            errors["payee_name"] = "Who gets the money?"
        if not iban:
            errors["payee_iban"] = "Their IBAN, from the invoice or from them directly."
        elif not valid_iban(iban):
            errors["payee_iban"] = "This IBAN isn't valid. Please check it."
        if iban and iban in {_norm_iban(a.get("iban")) for a in ctx["accounts"]}:
            own_acc = next(a for a in ctx["accounts"] if _norm_iban(a.get("iban")) == iban)
            own, credit_id, name = True, own_acc["account_id"], own_acc["name"]
            errors.pop("payee_name", None)
    when = fields.get("execution_date") or facts["today"]
    try:
        if date.fromisoformat(when) < date.fromisoformat(facts["today"]):
            errors["execution_date"] = "The date can't be in the past."
    except ValueError:
        errors["execution_date"] = "Pick a date."
    message = (fields.get("message") or "").strip()[:140] or None
    if errors:
        raise TransferError(422, "Some details are missing.", errors)

    body = {"payment_type": "account_transfer" if own else "domestic" if iban[:2] in ("CH", "LI") else "international",
            "debit_account_id": debit_id, "amount": amount, "currency": "CHF", "execution_date": when}
    if own:
        body["credit_account_id"] = credit_id
    else:
        body |= {"payee_name": name, "payee_iban": format_iban(iban)}
    if message:
        body["message"] = message
    history = [] if own else await _history(token, name, iban)
    risk = check(body, ctx, history, facts, context_text)
    draft_id = secrets.token_urlsafe(12)
    _drafts[draft_id] = {"customer_id": facts["customer"]["id"], "body": body, "risk": risk, "created": time.time()}
    debit = accounts[debit_id]
    credit = accounts.get(credit_id) if own else None
    return {"draft_id": draft_id, "expires_in": DRAFT_SECONDS, "verdict": risk["verdict"], "signals": risk["signals"],
            "summary": {"amount": amount, "amount_text": _fmt_chf(amount) if amount >= 100 else f"CHF {amount:,.2f}".replace(",", "'"),
                        "to": credit["name"] if credit else name, "to_iban": mask_iban(credit.get("iban")) if credit else format_iban(iban),
                        "own": own, "from": debit["name"], "from_iban": mask_iban(debit.get("iban")),
                        "from_balance": round(float(debit.get("current_balance_chf", debit.get("current_balance", 0))), 2),
                        "date": when, "date_text": "today" if when == facts["today"] else _fmt_day(when, _d(facts["today"])),
                        "message": message},
            "fields": {"payee_name": None if own else name, "payee_iban": None if own else format_iban(iban), "amount": amount,
                       "debit_account_id": debit_id, "credit_account_id": credit_id if own else None,
                       "execution_date": when, "message": message}}


async def confirm(draft_id: str, customer_id: str, token: str, knows_recipient: bool) -> dict:
    """The customer's click. A risky draft needs knows_recipient; a blocked one is never sent."""
    _purge()
    draft = _drafts.get(draft_id)
    if not draft or draft["customer_id"] != customer_id:
        raise TransferError(410, "This transfer has expired. Please check it again.")
    verdict = draft["risk"]["verdict"]
    if verdict == "blocked":
        raise TransferError(409, "This transfer can't be sent as it is.")
    if verdict == "ask" and not knows_recipient:
        raise TransferError(409, "Please confirm that you know the recipient first.")
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(f"{bank.BANKING_API_URL}/payments", json=draft["body"], headers={"Authorization": f"Bearer {token}"})
    if r.status_code >= 400:
        try:
            detail = r.json().get("message") or r.text
        except ValueError:
            detail = r.text
        raise TransferError(502 if r.status_code >= 500 else 422, f"The bank didn't accept it: {detail}")
    _drafts.pop(draft_id, None)
    payment = r.json()
    _created.setdefault(customer_id, set()).add(payment["payment_id"])
    return {"payment_id": payment["payment_id"], "status": payment["status"], "execution_date": payment["execution_date"],
            "path": "/payments?tab=pending"}


async def undo(payment_id: str, customer_id: str, token: str) -> None:
    """Take back a payment made here, while it is still pending."""
    if payment_id not in _created.get(customer_id, set()):
        raise TransferError(404, "Only transfers made here can be taken back here.")
    async with httpx.AsyncClient(timeout=15) as http:
        r = await http.delete(f"{bank.BANKING_API_URL}/payments/{payment_id}", headers={"Authorization": f"Bearer {token}"})
    if r.status_code not in (200, 204):
        raise TransferError(409, "It can't be taken back any more (it may already be executed).")
    _created[customer_id].discard(payment_id)


# --- From the chat ---------------------------------------------------------------------------------------

async def from_chat(text: str, facts: dict, token: str) -> dict:
    """A chat message that asks to send money: what was understood, prepared and checked if it's complete.

    The reply carries a `transfer` card; nothing is sent until the customer clicks in it.
    """
    de = lang.german(text) or bool(re.search(r"\b(überweis|ueberweis|schick|franken)\w*", text, re.I))  # not "an…": that is also "and", "Anna"
    got = parse(text)
    if not got["name"] or not got["amount"]:
        extra = await _apertus_fields(text)
        for k, v in (extra or {}).items():
            if k in ("name", "amount", "iban"):
                got[k] = got.get(k) or v
    ctx = await _context(token)
    fields: dict = {"amount": got["amount"], "message": got["message"], "execution_date": facts["today"]}
    target = _own_account(got["name"], ctx["accounts"]) if got["name"] else None
    source = _own_account(got["from_hint"], ctx["accounts"]) if got["from_hint"] else None
    if source:
        fields["debit_account_id"] = source["account_id"]
    if target and not got["iban"]:
        fields["credit_account_id"] = target["account_id"]
        if not source:
            fields["debit_account_id"] = next((a["account_id"] for a in ctx["accounts"] if a["type"] == "current" and a["account_id"] != target["account_id"]), None)
    else:
        payee = next((p for p in ctx["payees"] if got["name"] and _same_name(got["name"], p["name"])), None)
        fields["payee_name"] = got["name"] or (payee or {}).get("name")
        fields["payee_iban"] = got["iban"] or ((payee or {}).get("iban") if payee else None)
        if payee and not got["iban"]:
            fields["payee_name"] = payee["name"]
    try:
        prepared = await prepare(fields, facts, token, context_text=text)
    except TransferError as error:
        missing = [k for k in ("payee_name", "payee_iban", "amount") if k in error.errors]
        ask = {"payee_name": ("an wen", "who to"), "payee_iban": ("die IBAN", "the IBAN"), "amount": ("wie viel", "how much")}
        need = [ask[k][0 if de else 1] for k in missing]
        key = ("Klar, das bereite ich vor." if de else "Sure, let's set that up.")
        body = ((f"Mir fehlt noch: {', '.join(need)}. Ergänze es unten, dann prüfe ich die Überweisung." if de else
                 f"I still need {', '.join(need)}. Fill it in below and I'll check the transfer.") if need else
                ("Bitte prüfe die Angaben unten." if de else "Please check the details below."))
        return {"key": key, "text": body, "step": None, "links": [], "source": "transfer", "intent": "transfer",
                "transfer": {"stage": "edit", "fields": {k: v for k, v in fields.items() if v is not None}, "errors": error.errors}}
    s = prepared["summary"]
    if prepared["verdict"] == "ask":
        key = (f"Moment: Kennst du {s['to']} persönlich?" if de else f"Wait: do you know {s['to']} personally?")
        body = ("Bevor ich etwas vorbereite, das du nicht zurückholen kannst: Die Prüfung unten hat etwas gefunden." if de else
                "Before you send money you can't get back: the check below found something.")
    elif prepared["verdict"] == "blocked":
        key = "So kann ich das nicht senden." if de else "I can't send it like this."
        body = "Der Grund steht unten." if de else "The reason is below."
    else:
        key = (f"Bereit: {s['amount_text']} an {s['to']}." if de else f"Ready: {s['amount_text']} to {s['to']}.")
        body = ("Prüfe die Angaben und bestätige mit einem Klick. Vorher geht nichts raus." if de else
                "Check the details and confirm with one click. Nothing is sent before that.")
    return {"key": key, "text": body, "step": None, "links": [], "source": "transfer", "intent": "transfer",
            "transfer": {"stage": "review", **prepared}}
