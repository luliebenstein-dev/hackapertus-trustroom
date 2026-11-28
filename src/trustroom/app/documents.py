"""Documents the customer uploads in the chat: kept and read inside the bank, then discussed with their own data.

Flow (nothing leaves the bank):
  1. the file goes to the bank's own document storage (mock banking API, POST /documents, with the customer's token),
  2. the bank's OCR service (ti&m's offline OCR, Docling + Tesseract, a container next to ours) turns it into Markdown,
  3. the code recognises the kind of document and reads its key figures from its tables (payslip: net pay, payout
     date; travel offer: total, costs not included; ...). Each figure is taken from one table row, never guessed;
  4. the Markdown and the figures are stored with the customer's TrustRoom data (DATA_DIR/documents/<customer>/).

Questions about a document:
  - "Stimmt der Lohn mit dem Konto überein?": the payslip's net pay against the salary booked on their account,
    compared by the code to the centime;
  - "Kann ich mir die Reise leisten?": the offer's total (plus the costs it lists as not included) against the goal and
    the accounts (afford.py);
  - anything else: Apertus answers in its own words and picks the document's lines that back it up; those lines are
    shown word for word (the same rule as for the web: a figure from outside the bank's data is only ever quoted).
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path

import httpx

from . import afford, bank
from .insights import _fmt_chf


def _exact(value: float) -> str:
    """CHF with centimes always (a payslip is checked to the centime): CHF 8'742.35, CHF 100.00."""
    whole, cents = f"{abs(value):.2f}".split(".")
    return f"{'−' if value < 0 else ''}CHF {int(whole):,}.{cents}".replace(",", "'")

OCR_URL = os.getenv("OCR_URL", "http://ocr:8002").rstrip("/")
DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
MAX_BYTES = 10 * 1024 * 1024
TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
         ".tif": "image/tiff", ".tiff": "image/tiff"}
KINDS = {  # (kind, how it is called, words that identify it), the specific ones first
    "payslip": (("Lohnabrechnung", "payslip"), r"lohnabrechnung|gehaltsabrechnung|payslip|salary slip"),
    "mortgage_offer": (("Verlängerungsofferte Hypothek", "mortgage renewal offer"), r"verlängerungsofferte|verlaengerungsofferte|offerte.{0,40}hypothek|festhypothek.{0,80}offerte"),
    "interest_statement": (("Zinsausweis", "interest statement"), r"zinsausweis|zinsbescheinigung|zins- und saldobestätigung|saldobestätigung|schuldzinsen \d{4}"),
    "mortgage_contract": (("Hypothekarvertrag", "mortgage contract"), r"hypothekar-?(?:rahmen)?vertrag|rahmenvertrag.{0,40}hypothek"),
    "instalment": (("Ratenvertrag", "instalment contract"), r"ratenvertrag|teilzahlungsvertrag|konsumkredit|abzahlungsvertrag|leasingvertrag"),
    "travel_offer": (("Reiseofferte", "travel offer"), r"offerte.{0,200}(?:reise|flug|flüge|hotel|arrangement)|reiseofferte"),
    "pension": (("Vorsorgeausweis", "pension certificate"), r"vorsorgeausweis|pensionskasse.{0,40}ausweis|versicherungsausweis.{0,40}vorsorge"),
    "rental": (("Mietvertrag", "rental contract"), r"mietvertrag|mietzins"),
    "insurance": (("Versicherungspolice", "insurance policy"), r"police|versicherungsvertrag|prämie|praemie"),
    "reminder": (("Mahnung", "payment reminder"), r"mahnung|zahlungserinnerung"),
}
_MONTHS_DE = {m: i + 1 for i, m in enumerate(["januar", "februar", "märz", "april", "mai", "juni", "juli", "august",
                                              "september", "oktober", "november", "dezember"])}


# --- reading -------------------------------------------------------------------------------------------------

def _amount(cell: str) -> float | None:
    """ "10'269.23", "-1'526.88", "9'055.00" -> float; anything else (rates, dates, words) -> None."""
    c = cell.strip().replace("’", "'")
    if not re.fullmatch(r"[-–−]?\s?(?:CHF\s?)?\d{1,3}(?:'\d{3})*(?:\.\d{2})", c):
        return None
    return float(re.sub(r"[^\d.\-]", "", c.replace("–", "-").replace("−", "-")))


def table_rows(md: str) -> list[list[str]]:
    rows = []
    for line in md.splitlines():
        line = line.strip()
        if line.startswith("|") and not re.fullmatch(r"\|[\s\-:|]+\|", line):
            rows.append([c.strip() for c in line.strip("|").split("|")])
    return rows


def _row(rows: list[list[str]], label: str) -> list[str] | None:
    """The first table row whose first cell starts with `label` (case-insensitive)."""
    return next((r for r in rows if r and r[0].lower().startswith(label.lower())), None)


def _first_amount(row: list[str] | None) -> float | None:
    return next((a for a in (_amount(c) for c in (row or [])[1:]) if a is not None), None)


def _last_amount(row: list[str] | None) -> float | None:
    return next((a for a in (_amount(c) for c in reversed((row or [])[1:])) if a is not None), None)


def _line(row: list[str]) -> str:
    """A table row as the sentence that is quoted: "Auszahlung: 8'742.35" (empty cells left out, duplicates once)."""
    cells = [c for c in row if c]
    out = []
    for c in cells:
        if c not in out:
            out.append(c)
    return f"{out[0]}: {' · '.join(out[1:])}" if len(out) > 1 else (out[0] if out else "")


def _tables(md: str) -> list[list[list[str]]]:
    """The Markdown tables of a document, each as its rows of cells (the first row is its header)."""
    tables, cur = [], []
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("|"):
            if not re.fullmatch(r"\|[\s\-:|]+\|", s):
                cur.append([c.strip() for c in s.strip("|").split("|")])
        elif cur:
            tables.append(cur)
            cur = []
    if cur:
        tables.append(cur)
    return tables


def kind_of(md: str) -> str:
    """What the document is: decided by its title first (the first headings), then by the rest of its first page.
    ("Konsumkreditvertrag" in the title wins over a "Mahnung" mentioned further down.)"""
    headings = " ".join(re.findall(r"^#+\s+(.+)$", md[:3000], re.M)[:2]).lower()
    for text in (headings, md[:2500].lower()):
        for kind, (_, pattern) in KINDS.items():
            if text and re.search(pattern, text, re.S):
                return kind
    return "other"


def _date(text: str, label: str) -> str | None:
    m = re.search(label + r"\D{0,40}?(\d{2})\.(\d{2})\.(\d{4})", text, re.I | re.S)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def extract(md: str, kind: str) -> dict:
    """The key figures of a document, each from one table row (with that row as its quote)."""
    rows = table_rows(md)
    out: dict = {}
    title = re.search(r"^##\s+(.+)$", md, re.M)
    if title:
        out["title"] = title.group(1).strip()
    if kind == "payslip":
        pay = _row(rows, "Auszahlung") or _row(rows, "Nettolohn")
        net = _first_amount(pay)
        if net is not None:
            out["net"] = {"value": net, "quote": _line(pay)}
        gross = _row(rows, "Bruttolohn")
        if _first_amount(gross) is not None:
            out["gross"] = {"value": _first_amount(gross), "quote": _line(gross)}
        out["payout_date"] = _date(md, r"Auszahlungsdatum") or _date(md, r"Valuta")
        m = re.search(r"Lohnabrechnung\s+([A-Za-zäöü]+)\s+(\d{4})", md)
        if m and m.group(1).lower() in _MONTHS_DE:
            out["month"] = f"{m.group(2)}-{_MONTHS_DE[m.group(1).lower()]:02d}"
        iban = re.search(r"\b(CH\d{2}(?:\s?[0-9A-Z]{4}){4}\s?[0-9A-Z])\b", md)
        if iban:
            out["iban_end"] = re.sub(r"\s", "", iban.group(1))[-4:]
    elif kind == "mortgage_offer":  # the variants offered: "Festhypothek 5 Jahre | 1.33 % | 4'655.00 | +1'330.00 | bis 31.03.2032"
        offers = []
        for block in _tables(md):
            head = " ".join(block[0]).lower() if block else ""
            if "zinssatz" not in head or not re.search(r"variante|laufzeit|produkt", head) or "saldo" in head:
                continue  # the overview of the current tranches has rates too: not an offer
            for r in block[1:]:
                rate = re.search(r"(\d+[.,]\d+)\s*%", r[1] if len(r) > 1 else "")
                if r and rate:
                    offers.append({"name": r[0], "rate": float(rate.group(1).replace(",", ".")), "saron": "saron" in " ".join(r).lower(),
                                   "quote": _line(r)})
        if offers:
            out["offers"] = offers
        amount = re.search(r"Betrag CHF ([\d']+)", md)
        if amount:
            out["amount"] = float(amount.group(1).replace("'", ""))
        deadline = _date(md, r"bis spätestens|bis zum")
        if deadline:
            out["deadline"] = deadline
    elif kind == "travel_offer":
        total = next((r for r in rows if r and r[0].lower().startswith("total")), None)
        if _last_amount(total) is not None:
            out["total"] = {"value": _last_amount(total), "quote": _line(total)}
        extra_rows, in_extra = [], False
        for r in rows:
            if r and re.match(r"nicht inbegriffen|not included", r[0], re.I):
                in_extra = True
                continue
            if in_extra and _last_amount(r) is not None:
                extra_rows.append(r)
            elif in_extra and r and not any(_amount(c) for c in r):
                in_extra = False
        if extra_rows:
            out["not_included"] = [{"value": _last_amount(r), "quote": _line(r)} for r in extra_rows]
        valid = _date(md, r"Gültigkeit")
        if valid:
            out["valid_until"] = valid
    return out


# --- storage ----------------------------------------------------------------------------------------------------

def _dir(customer_id: str) -> Path:
    return DATA_DIR / "documents" / re.sub(r"[^A-Za-z0-9_-]", "", customer_id)


def _save(customer_id: str, doc: dict) -> None:
    d = _dir(customer_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{doc['id']}.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def load(customer_id: str, doc_id: str) -> dict | None:
    if not re.fullmatch(r"[a-f0-9]{12}", doc_id or ""):
        return None
    p = _dir(customer_id) / f"{doc_id}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, json.JSONDecodeError):
        return None


def all_of(customer_id: str) -> list[dict]:
    d = _dir(customer_id)
    docs = []
    for p in sorted(d.glob("*.json")) if d.exists() else []:
        try:
            docs.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(docs, key=lambda x: x.get("uploaded", 0))


def attached(customer_id: str, ids: list[str] | None) -> list[dict]:
    return [d for d in (load(customer_id, i) for i in (ids or [])[:5]) if d]


def public(doc: dict, de: bool = True) -> dict:
    """What the browser sees about a document (not its text)."""
    name_de, name_en = KINDS.get(doc["kind"], (("Dokument", "document"), ""))[0]
    out = {"id": doc["id"], "name": doc["name"], "kind": doc["kind"], "kind_label": name_de if de else name_en,
           "title": doc.get("fields", {}).get("title"), "pages_chars": len(doc.get("markdown", "")), "uploaded": doc["uploaded"]}
    if doc["kind"] == "mortgage_offer" and doc.get("fields", {}).get("offers"):  # the rates, for the mortgage desk's comparison
        out["offers"] = [{"name": o["name"], "rate": o["rate"], "saron": o["saron"]} for o in doc["fields"]["offers"]]
    return out


def delete(customer_id: str, doc_id: str) -> dict | None:
    doc = load(customer_id, doc_id)
    if doc:
        (_dir(customer_id) / f"{doc_id}.json").unlink(missing_ok=True)
    return doc


class UploadError(Exception):
    pass


async def upload(token: str, customer_id: str, filename: str, data: bytes) -> dict:
    """Store the file at the bank, read it with the bank's OCR, keep the text and key figures. Raises UploadError."""
    ext = Path(filename).suffix.lower()
    if ext not in TYPES:
        raise UploadError("Please upload a PDF or a photo (PNG, JPG).")
    if not data or len(data) > MAX_BYTES:
        raise UploadError("The file is empty or larger than 10 MB.")
    safe_name = re.sub(r"[^\w.\- äöüÄÖÜ]", "_", Path(filename).name)[:120] or f"document{ext}"
    bank_id = None
    async with httpx.AsyncClient(timeout=30) as http:  # the bank's own storage: the upload stays inside the bank
        try:
            r = await http.post(f"{bank.BANKING_API_URL}/documents", headers={"Authorization": f"Bearer {token}"},
                                files={"file": (safe_name, data, TYPES[ext])}, data={"description": "Uploaded in the TrustRoom chat"})
            if r.status_code < 300:
                bank_id = (r.json() or {}).get("id") or (r.json() or {}).get("document_id")
        except (httpx.HTTPError, ValueError) as error:
            print(f"bank document storage failed: {error}", flush=True)
    try:
        async with httpx.AsyncClient(timeout=300) as http:  # the bank's OCR, offline, in its own container
            r = await http.post(f"{OCR_URL}/convert.md", files={"file": (safe_name, data, TYPES[ext])})
    except httpx.HTTPError as error:
        print(f"OCR failed: {error}", flush=True)
        raise UploadError("The bank's document reader is not available right now. Please try again in a minute.") from error
    if r.status_code >= 300 or not r.text.strip():
        raise UploadError("I couldn't read this file. Is it a readable PDF or a sharp photo?")
    md = r.text[:60000]
    kind = kind_of(md)
    doc = {"id": uuid.uuid4().hex[:12], "bank_id": bank_id, "name": safe_name, "kind": kind, "uploaded": time.time(),
           "markdown": md, "fields": extract(md, kind)}
    _save(customer_id, doc)
    return doc


# --- answering ----------------------------------------------------------------------------------------------------

SALARY_Q = re.compile(r"lohn|gehalt|salär|salaer|salary|wage|pay\b|netto|auszahlung|gutgeschrieben|überwiesen|ueberwiesen|"
                      r"received|bekommen|erhalten|stimmt|übereinstimm|uebereinstimm|match|korrekt|richtig|konto|account", re.I)


def _day(iso: str, de: bool) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if de else f"{int(iso[8:10])} {['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][int(iso[5:7]) - 1]} {iso[:4]}"


def _quote(doc: dict, text: str, de: bool) -> dict:
    return {"id": f"doc-{doc['id']}", "n": 1, "text": text, "domain": doc["name"], "title": doc["name"], "url": ""}


def payslip_check(doc: dict, facts: dict, de: bool) -> dict | None:
    """The payslip's net pay against the salary on their account, compared by the code."""
    T = (lambda d, e: d) if de else (lambda d, e: e)
    f = doc.get("fields", {})
    net = f.get("net")
    pay = facts.get("payday") or {}
    if not net:
        return {"key": T("Den Nettolohn konnte ich auf dieser Abrechnung nicht sicher lesen.", "I couldn't read the net pay on this payslip reliably."),
                "text": T("Ist es eine gut lesbare Lohnabrechnung? Dann lade sie bitte noch einmal hoch.", "Is it a clearly readable payslip? Then please upload it once more."),
                "step": None, "links": [], "source": "document", "intent": "payslip", "checked": True, "document": public(doc, de)}
    if not pay.get("last_amount"):
        return {"key": T(f"Auf der Abrechnung stehen netto {_exact(net['value'])}.", f"The payslip shows a net pay of {_exact(net['value'])}."),
                "text": T("Auf deinen Konten finde ich aber keine Lohnzahlung, mit der ich sie vergleichen kann.", "But I can't find a salary payment in your accounts to compare it with."),
                "step": None, "links": [], "source": "document", "intent": "payslip", "checked": True, "quotes": [_quote(doc, net["quote"], de)], "document": public(doc, de)}
    booked, when = float(pay["last_amount"]), pay["last_date"]
    same_month = not f.get("month") or f["month"] == when[:7]
    diff = round(booked - net["value"], 2)
    link = [{"label": T("Lohnzahlung ansehen", "See the salary payment"), "path": f"/movements?ids={pay['last_booking_id']}"}] if pay.get("last_booking_id") else []
    month_txt = ""
    if f.get("month"):
        y, m = f["month"].split("-")
        month_txt = T(f" für {['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'][int(m) - 1]} {y}",
                      f" for {['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][int(m) - 1]} {y}")
    if not same_month:
        key = T(f"Diese Abrechnung{month_txt} passt nicht zur letzten Lohnzahlung vom {_day(when, de)}.",
                f"This payslip{month_txt} is not for the last salary payment of {_day(when, de)}.")
        body = T(f"Auf der Abrechnung stehen netto {_exact(net['value'])}; die letzte Lohnzahlung auf deinem Konto war {_exact(booked)}. "
                 "Lade die Abrechnung des gleichen Monats hoch, dann vergleiche ich sie genau.",
                 f"The payslip shows {_exact(net['value'])} net; the last salary payment on your account was {_exact(booked)}. "
                 "Upload the payslip of the same month and I'll compare them exactly.")
    elif abs(diff) < 0.005:
        key = T(f"Ja, das stimmt: {_exact(booked)} sind am {_day(when, de)} auf deinem Konto eingegangen.",
                f"Yes, that matches: {_exact(booked)} arrived in your account on {_day(when, de)}.")
        body = T(f"Die Lohnabrechnung{month_txt} weist genau diesen Betrag als Auszahlung aus"
                 + (f", mit Auszahlungsdatum {_day(f['payout_date'], de)}" if f.get("payout_date") else "") + f". Absender: {pay.get('employer') or 'dein Arbeitgeber'}.",
                 f"The payslip{month_txt} shows exactly this amount as the payout"
                 + (f", paid on {_day(f['payout_date'], de)}" if f.get("payout_date") else "") + f". From: {pay.get('employer') or 'your employer'}.")
    else:
        more = diff > 0
        key = T(f"Nein, es gibt eine Differenz von {_exact(abs(diff))}.", f"No, there is a difference of {_exact(abs(diff))}.")
        body = T(f"Auf der Abrechnung{month_txt} stehen {_exact(net['value'])} netto, auf deinem Konto sind am {_day(when, de)} {_exact(booked)} eingegangen, "
                 + ("mehr als abgerechnet." if more else "weniger als abgerechnet.") + " Frag am besten bei deinem Arbeitgeber nach.",
                 f"The payslip{month_txt} shows {_exact(net['value'])} net; {_exact(booked)} arrived in your account on {_day(when, de)}, "
                 + ("more than on the payslip." if more else "less than on the payslip.") + " Best ask your employer.")
    figures = [{"value": _exact(booked), "means": T(f"Lohnzahlung vom {_day(when, de)} auf deinem Konto", f"Salary payment of {_day(when, de)} on your account"),
                "path": link[0]["path"]}] if link else []
    return {"key": key, "text": body, "step": None, "links": link, "source": "document", "intent": "payslip", "checked": True,
            "quotes": [_quote(doc, net["quote"], de)], "document": public(doc, de), "figures": figures}


OFFER_Q = re.compile(r"zins\w*|rate|angebot\w*|offer\w*|variante\w*|option\w*|konditionen|vergleich\w*|compare|"
                     r"verlänger\w*|verlaenger\w*|renew\w*|was steht|what does|zusammenfass\w*|summar\w*", re.I)


def mortgage_offer_answer(doc: dict, de: bool) -> dict:
    """The variants of a renewal offer, each as the offer's own line; what to decide by when."""
    T = (lambda d, e: d) if de else (lambda d, e: e)
    f = doc["fields"]
    offers = f["offers"]
    lo, hi = min(o["rate"] for o in offers), max(o["rate"] for o in offers)
    amount = f" {_fmt_chf(f['amount'])}" if f.get("amount") else ""
    key = T(f"Die Bank bietet dir {len(offers)} Varianten für die{amount} an, von {lo:.2f} % bis {hi:.2f} %.",
            f"The bank offers you {len(offers)} options for the{amount}, from {lo:.2f}% to {hi:.2f}%.")
    text = T("Die Zeilen unten stammen wörtlich aus der Offerte. Im Bereich «Mortgage» ist der Offerten-Vergleich jetzt damit ausgefüllt; "
             "dort siehst du die Kosten pro Monat.", "The lines below come word for word from the offer. In the “Mortgage” desk the "
             "offer comparison is now filled in with them; there you see the cost per month.")
    if f.get("deadline"):
        d = f["deadline"]
        text += T(f" Entscheiden bis {d[8:10]}.{d[5:7]}.{d[:4]}.", f" Decide by {int(d[8:10])} {['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][int(d[5:7]) - 1]} {d[:4]}.")
    return {"key": key, "text": text, "step": None, "links": [], "source": "document", "intent": "mortgage_offer", "checked": True,
            "quotes": [_quote(doc, o["quote"], de) for o in offers], "document": public(doc, de)}


def offer_price(doc: dict) -> dict | None:
    """A travel offer's cost: the total plus what it lists as not included (guide values), with the lines quoted."""
    f = doc.get("fields", {})
    if not f.get("total"):
        return None
    extra = f.get("not_included") or []
    value = round(f["total"]["value"] + sum(x["value"] for x in extra), 2)
    title = (f.get("title") or doc["name"]).split(": ", 1)[-1]  # "Offerte FA-2026-1187: Japan zur Kirschblüte, …" -> "Japan zur Kirschblüte, …"
    return {"name": title, "price": value, "total": f["total"], "extra": extra, "file": doc["name"],
            "quotes": [f["total"]["quote"]] + [x["quote"] for x in extra]}


def offer_for(customer_id: str, goal: dict | None) -> dict | None:
    """An uploaded offer for this goal (its title or first lines name it), the newest first."""
    if not goal:
        return None
    for doc in reversed(all_of(customer_id)):
        if doc["kind"] == "travel_offer" and afford._matches(goal["name"], (doc.get("fields", {}).get("title") or "") + " " + doc["markdown"][:600]):
            return offer_price(doc)
    return None


# Does a question mean the attached document? Live, "Kann ich mir die Japan-Reise leisten?" with a payslip attached got
# "nothing about that in your document": only questions that point at it, or use its words, go to the document.
_POINTS_AT_IT = re.compile(r"\b(dies\w*|this|that|darin|drin|darauf|dort drin|hier drin|dokument\w*|document|pdf|datei|file|"
                           r"steht|says?|laut (?:dem|der)|according to)\b", re.I)
_KIND_WORDS = {
    "payslip": r"lohn|gehalt|salär|salaer|salary|payslip|abrechnung|netto|brutto|abzug|abzüge|pensionskass|ahv|bvg|ferien|spesen|deduction",
    "travel_offer": r"reise|trip|offerte|offer|flug|flüge|hotel|inbegriffen|included|anzahlung|annull|visum|visa|gültig|valid",
    "mortgage_offer": r"zins|rate|angebot|offer|variante|option|konditionen|vergleich|compare|verlänger|verlaenger|renew|saron|festhypothek",
    "interest_statement": r"zins|interest|steuer|tax|saldo|amortis",
    "mortgage_contract": r"hypothek|mortgage|vertrag|contract|kündig|tranche|belehnung|sicherheit",
    "pension": r"pension|vorsorge|bvg|rente|einkauf|deckungs|altersguthaben|invalid|todesfall|beitr|contribution",
    "rental": r"miet|rent|kaution|deposit|kündig|nebenkosten|wohnung|vermiet",
    "insurance": r"versicher|police|prämie|praemie|premium|franchise|deckung|selbstbehalt|coverage",
    "reminder": r"mahn|reminder|rechnung|bill|frist|gebühr|fee|zahlen bis",
    "instalment": r"rate|kredit|credit|zins|leasing|restschuld|laufzeit|waschmaschine|abzahl",
}


def about(question: str, doc: dict) -> bool:
    return bool(_POINTS_AT_IT.search(question) or re.search(_KIND_WORDS.get(doc["kind"], r"(?!)"), question, re.I))


async def answer(question: str, docs: list[dict], facts: dict, de: bool) -> dict | None:
    """An answer about an attached document, or None (then the normal chat answers, with the document as context)."""
    doc = docs[-1]
    if doc["kind"] == "payslip" and SALARY_Q.search(question):
        return payslip_check(doc, facts, de)
    if doc["kind"] == "mortgage_offer" and doc.get("fields", {}).get("offers") and OFFER_Q.search(question):
        return mortgage_offer_answer(doc, de)
    if doc["kind"] == "travel_offer" and afford.AFFORD.search(question):
        offer = offer_price(doc)
        if offer:
            goal = afford.find_goal(offer["name"] + " " + question, facts)
            return afford.answer_for(goal, facts, de, offer) if goal else afford.answer_plain(offer, facts, de)
    return await ask_apertus(question, doc, facts, de)


DOC_RULES = """
<document_rules>
- <web> holds the document the customer uploaded ({name}), split into numbered lines. It was read inside the bank.
- Answer their question from it. Your JSON gets one more field, "quotes": the ids of the lines that answer the
  question, at most three, e.g. "quotes": ["4.1", "9.1"]. The bank shows those lines word for word under your answer.
- In key, body and step never write a figure, amount, rate or date from the document, not even as a word: the quoted
  lines carry them. Say in your own words what they mean, e.g. "Your pension fund lists your insured salary and the
  contributions; the lines are quoted below."
- If the document does not answer the question, say so honestly and leave "quotes" empty.
- Figures from <figures> (their bank data) may be used as usual, with their placeholders.
</document_rules>"""


def _lines(doc: dict) -> list[dict]:
    """The document as numbered "results": each table row and each text line of some length is one quotable line."""
    out, block, in_table = [], 0, False
    for line in doc["markdown"].splitlines():
        s = line.strip()
        if re.fullmatch(r"\|[\s\-:|]+\|", s):
            continue
        table = s.startswith("|")
        head = table and not in_table  # the first row of a table names what its rows are about
        if head:
            block += 1
        in_table = table
        if not s or s.startswith("<!--"):
            continue
        if table:
            s = _line([c.strip() for c in s.strip("|").split("|")])
        s = s.lstrip("#-·• ").strip()
        if len(s) < 6:
            continue
        out.append({"n": len(out) + 1, "title": doc["name"], "url": "", "domain": doc["name"], "snippet": s,
                    "block": block if table else None, "head": head})
        if len(out) >= 90:
            break
    return out


async def ask_apertus(question: str, doc: dict, facts: dict, de: bool) -> dict | None:
    """Apertus answers with the document as its source; figures from it only as quoted lines."""
    from . import chat, llm, profile as profiles, websearch  # here: chat imports much of the app
    if not llm.ENABLED:
        return None
    results = _lines(doc)
    step = {"web": {"query": doc["name"], "results": results, "document": doc["name"]}, "status": "found"}
    try:
        import asyncio
        result = await asyncio.wait_for(chat.answer([{"role": "user", "content": question}], facts,
                                                    profiles.load(facts["customer"]["id"]), web_step=step), 9.0)
    except Exception as error:  # noqa: BLE001 - the quotes alone are still an answer
        print(f"document answer failed: {error}", flush=True)
        result = {"source": "error"}
    T = (lambda d, e: d) if de else (lambda d, e: e)
    quotes = [] if result.get("source") == "error" else list(result.get("quotes") or [])
    if not quotes:  # Apertus picked no line: the lines that share the most words with the question
        quotes = keyword_quotes(question, results)
    for q in quotes:
        q["domain"], q["url"] = doc["name"], ""
    key, text = result.get("key") or "", result.get("text") or ""
    # Its own words may not carry a figure: live, a placeholder of the bank's data turned "CHF 85 per person and day"
    # into "CHF 932". A figure from a document is only ever shown as the document's own line, quoted.
    own_words_ok = (result.get("source") == "apertus" and result.get("checked") and not re.search(r"\d", key + " " + text)
                    and not re.search(r"quellen|sources|gesucht|searched|internet|web", key + " " + text, re.I))
    if not own_words_ok:
        key = T("Das steht dazu in deinem Dokument:", "Here is what your document says about it:") if quotes else \
            T("Dazu finde ich in deinem Dokument nichts Passendes.", "I can't find anything about that in your document.")
        text = ""
    return {"key": key, "text": text, "step": None, "links": [], "source": "document", "intent": "document_question",
            "checked": True, "quotes": quotes[:3], "document": public(doc, de)}


_STOPWORDS = re.compile(r"\b(was|wie|wo|wann|warum|wer|welche\w*|ist|sind|der|die|das|den|dem|des|ein\w*|ich|mir|mich|mein\w*|du|"
                        r"kannst|bitte|und|oder|in|im|am|an|auf|für|fuer|zu|zum|zur|von|vom|mit|bei|steht|gibt|geht|viel|"
                        r"what|how|much|many|is|are|the|a|an|of|in|on|for|to|my|me|i|does|do|this|that|there|it)\b", re.I)


def keyword_quotes(question: str, results: list[dict], top: int = 3) -> list[dict]:
    """The document lines that share the most (meaningful) words with the question, word for word."""
    words = {w.lower() for w in re.findall(r"[^\W\d_]{4,}", _STOPWORDS.sub(" ", question))}
    stems = {w[:6] for w in words}
    scored = []
    for r in results:
        line = r["snippet"].lower()
        score = sum(1 for s in stems if s in line)
        if score:
            scored.append((score, r["n"], r))
    scored.sort(key=lambda x: (-x[0], x[1]))
    picked = []
    for _, _, r in scored[:top]:
        if r.get("head"):  # "Nicht inbegriffen (Richtwerte): CHF": the rows of that table answer it, not its heading
            rows = [x for x in results if x.get("block") == r["block"] and not x.get("head")][:top]
            picked += rows or [r]
        else:
            picked.append(r)
    seen, out = set(), []
    for r in picked:
        if r["n"] not in seen:
            seen.add(r["n"])
            out.append({"id": f"{r['n']}.1", "n": r["n"], "text": r["snippet"], "domain": r["domain"], "title": r["title"], "url": ""})
    return out[:top]


def intro(doc: dict, de: bool) -> dict:
    """The chat message after an upload: what was read (its key lines quoted) and questions that fit this document."""
    T = (lambda d, e: d) if de else (lambda d, e: e)
    f, kind = doc.get("fields", {}), doc["kind"]
    label = KINDS.get(kind, (("Dokument", "document"), ""))[0][0 if de else 1]
    quotes = []
    if kind == "payslip" and f.get("net"):
        quotes.append(_quote(doc, f["net"]["quote"], de))
        ask = [T("Stimmt der Lohn mit meinem Konto überein?", "Does the salary match what I received on my account?"),
               T("Wie viel geht an die Pensionskasse?", "How much goes to the pension fund?")]
    elif kind == "travel_offer" and f.get("total"):
        quotes += [_quote(doc, f["total"]["quote"], de)] + [_quote(doc, x["quote"], de) for x in f.get("not_included") or []]
        ask = [T("Kann ich mir diese Reise mit meinen Ersparnissen leisten?", "Can I afford this trip with my current savings?"),
               T("Was ist nicht inbegriffen?", "What is not included?"), T("Bis wann gilt die Offerte?", "How long is the offer valid?")]
    elif kind in ("mortgage_offer", "interest_statement", "mortgage_contract"):
        ask = [T("Was steht in diesem Dokument zu meiner Hypothek?", "What does this document say about my mortgage?"),
               T("Welche Zinssätze werden angeboten?", "Which interest rates are offered?") if kind == "mortgage_offer"
               else T("Wie viel Hypothekarzins habe ich bezahlt?", "How much mortgage interest did I pay?")]
    else:
        ask = [T("Fass das Dokument kurz zusammen.", "Summarise the document briefly."), T("Worauf muss ich achten?", "What should I watch out for?")]
    title = f.get("title")
    key = T(f"Ich habe dein Dokument gelesen: {label}" + (f", «{title}»" if title else "") + ".",
            f"I've read your document: {label}" + (f", “{title}”" if title else "") + ".")
    body = T("Es liegt in der Dokumentenablage deiner Bank und wurde vom Texterkennungsdienst der Bank gelesen; nichts hat die Bank verlassen. "
             "Frag mich etwas dazu, ich verbinde es mit deinen Konten.",
             "It is stored in your bank's document storage and was read by the bank's own text recognition; nothing left the bank. "
             "Ask me about it, I'll connect it with your accounts.")
    return {"role": "assistant", "key": key, "text": body, "step": None, "links": [], "source": "document", "intent": "document",
            "checked": True, "quotes": quotes, "suggestions": ask, "document": public(doc, de)}
