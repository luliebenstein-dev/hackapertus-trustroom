"""Fits the puzzle pieces together, on the fly, around whatever the customer clicked.

    click on a piece (or on one open point inside it)
        │
        ▼
    compose()  rules: the clicked piece first, then the pieces it leads to (its curated links, then pieces on
        │        the same topic), the bigger picture and help at the end, one design for the whole page
        ▼
    refine()   Apertus, when configured: picks and orders the pieces from the same allowed list, chooses the
               design and writes the connecting sentences. Everything it returns is checked: only known pieces,
               the clicked piece stays first, help stays in when money is tight, and its sentences contain no
               figure of their own, only placeholders (slots.py): the intro those of the clicked piece, each lead
               only those of its own piece. Whatever fails a check falls back to the rules.

The composer never computes or shows numbers itself; the pieces render them from the facts.
"""

from __future__ import annotations

import json
import re

from . import llm
from . import slots as number_slots
from .pieces import PIECES, available, fits_mode
from .profile import STANDARD, mode_of, tone_of

MAX_PIECES = 4
DEEPER = {"simple": "balanced", "balanced": "detailed", "detailed": "detailed"}
BUILT_IN_DESIGNS = ("default", "story", "calm")
_ID = re.compile(r"^[a-z0-9_-]{1,40}$")
TOPIC_HOME = {"month": "money_left", "cushion": "goals", "goal": "goals", "mortgage": "mortgage", "spending": "spending"}


def clean_designs(designs: list | None) -> list[dict]:
    """The designs the browser offers: [{id, label, mood, fits}], validated and trimmed."""
    out, seen = [], set()
    for d in designs or []:
        if not isinstance(d, dict) or not isinstance(d.get("id"), str) or not _ID.match(d["id"]) or d["id"] in seen:
            continue
        seen.add(d["id"])
        fits = [x for x in d.get("fits") or [] if isinstance(x, str) and _ID.match(x)][:20]
        out.append({"id": d["id"], "label": str(d.get("label") or d["id"])[:40],
                    "mood": str(d.get("mood") or "")[:120], "fits": fits})
        if len(out) >= 20:
            break
    if not any(d["id"] == "default" for d in out):
        out.insert(0, {"id": "default", "label": "Default", "mood": "", "fits": []})
    return out


def _choose_design(anchor: str, seq: list[str], facts: dict, mode: str, designs: list[dict]) -> str:
    ids = {d["id"] for d in designs}
    topics = {t for p in seq for t in PIECES[p].topics}
    # A design made for this piece or topic wins (e.g. a teammate's design with fits: ["dream"]).
    for d in designs:
        if d["id"] not in BUILT_IN_DESIGNS and (anchor in d["fits"] or topics & set(d["fits"])):
            return d["id"]
    if "calm" in ids and (mode == "simple" or facts["flags"]["tight_budget"]):
        return "calm"
    if "story" in ids and (anchor in ("dream", "goals") or "dream" in seq):
        return "story"
    return "default"


def _title(piece_id: str, facts: dict) -> str:
    if piece_id == "dream" and facts.get("dream"):
        return facts["dream"]["name"]
    return PIECES[piece_id].title


def _story_order(anchor: str, rest: list[str]) -> list[str]:
    """The clicked piece, then the picked pieces in their curated order; the bigger picture and help close it."""
    tail = ("overview", "help")
    return ([anchor] + [p for p in rest if PIECES[p].role not in tail]
            + [p for p in rest if PIECES[p].role == "overview"] + [p for p in rest if PIECES[p].role == "help"])


def _with_help(seq: list[str], pool: list[str], facts: dict) -> list[str]:
    """When money is tight and the page is about the month, free counselling is always part of it."""
    if not facts["flags"]["tight_budget"] or "support" not in pool or "support" in seq:
        return seq
    if not any("month" in PIECES[p].topics for p in seq):
        return seq
    return seq + ["support"] if len(seq) < MAX_PIECES else seq[:-1] + ["support"]


def _variants(seq: list[str], mode: str) -> dict[str, str]:
    return {p: DEEPER[mode] if i == 0 else mode for i, p in enumerate(seq)}


def compose(anchor: str, facts: dict, profile: dict, *, alert_id: str | None = None,
            client_pieces: list[str] | None = None, designs: list | None = None, standard: bool = False) -> dict:
    """The rule-based composition. Raises ValueError if the anchor can't be shown for this customer."""
    avail = available(facts, client_pieces)
    if anchor not in avail:
        raise ValueError(f"Piece “{anchor}” is not available here")
    mode = mode_of(STANDARD["detail"] if standard else profile.get("detail", 0.5))
    # Companions only up to the complexity this customer chose (the clicked piece itself is always allowed).
    avail = [p for p in avail if p == anchor or fits_mode(p, mode)]
    hidden = set() if standard else set(profile.get("hidden") or [])
    alert = next((a for a in facts["alerts"] if a["id"] == alert_id), None) if alert_id else None
    # An open point is best explained by the piece of its topic (a mortgage alert by the mortgage, …).
    home = TOPIC_HOME.get(alert.get("topic")) if alert else None
    if home in avail and home not in hidden:
        anchor = home
    pool = [p for p in avail if p != anchor and p != "status" and p not in hidden]

    picked: list[str] = []

    def add(piece_id: str) -> None:
        if piece_id in pool and piece_id not in picked and len(picked) < MAX_PIECES - 1:
            picked.append(piece_id)

    for p in PIECES[anchor].links:  # curated, most fitting first
        add(p)
    if alert and alert.get("topic"):
        for p in pool:
            if alert["topic"] in PIECES[p].topics:
                add(p)
    anchor_topics = set(PIECES[anchor].topics)
    for p in pool:
        if anchor_topics & set(PIECES[p].topics):
            add(p)

    seq = _with_help(_story_order(anchor, picked), pool, facts)
    # What Apertus may choose from: only pieces that belong to the click (its curated links, the same topic or
    # the open point's topic, and help). So it can reorder and pick, but never pair the portfolio with payday.
    alert_topic = alert.get("topic") if alert else None
    related = [p for p in pool if p in PIECES[anchor].links or anchor_topics & set(PIECES[p].topics)
               or (alert_topic and alert_topic in PIECES[p].topics) or p in seq or (p == "support" and facts["flags"]["tight_budget"])]
    clean = clean_designs(designs)
    variants = _variants(seq, mode)
    title = alert["title"] if alert else _title(anchor, facts)
    if alert:
        intro = alert["simple"]
    elif len(seq) > 1:
        intro = f"Everything that belongs to “{title}”, put together in one place."
    else:
        intro = PIECES[anchor].about
    return {
        "anchor": anchor, "alert": alert["id"] if alert else None, "title": title, "intro": intro,
        "action": alert.get("action") if alert else None,
        "design": _choose_design(anchor, seq, facts, mode, clean),
        "theme": facts["dream"]["kind"] if "dream" in seq and facts.get("dream") else None,
        "mode": mode,
        "pieces": [{"id": p, "title": _title(p, facts), "variant": variants[p],
                    "lead": None if i == 0 else PIECES[p].lead} for i, p in enumerate(seq)],
        "source": "rules",
        "_pool": related,  # for refine(): the related pieces only; removed before the response leaves the server
    }


# --- Apertus ---------------------------------------------------------------------------------------

def _parse_json(content: str) -> dict | None:
    content = re.sub(r"<think>.*?</think>", "", content or "", flags=re.S)
    match = re.search(r"\{.*\}", content, re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _intro_slots(base: dict, facts: dict) -> number_slots.Slots:
    """The figures the intro may use: those of the clicked piece, and of the open point if one was clicked."""
    out = number_slots.for_piece(base["anchor"], facts)
    alert = next((a for a in facts["alerts"] if a["id"] == base.get("alert")), None)
    return out | number_slots.for_alert(alert) if alert else out


def apply_model_answer(base: dict, data: dict | None, facts: dict, designs: list | None) -> dict:
    """Merge what Apertus proposed into the rule-based composition, keeping only what passes every check."""
    if not data:
        return base
    anchor, pool = base["anchor"], base["_pool"]
    allowed = set(pool)
    seq = [anchor]
    for p in data.get("pieces") or []:
        if isinstance(p, str) and p in allowed and p not in seq and len(seq) < MAX_PIECES:
            seq.append(p)
    if len(seq) < 2:  # the model gave nothing usable: keep the rule-based selection
        seq = [p["id"] for p in base["pieces"]]
    if "support" in (p["id"] for p in base["pieces"]) and "support" not in seq:
        seq = seq + ["support"] if len(seq) < MAX_PIECES else seq[:-1] + ["support"]

    leads_in = data.get("leads") if isinstance(data.get("leads"), dict) else {}
    variants = _variants(seq, base["mode"])
    pieces = []
    for i, p in enumerate(seq):
        # A lead may only use the figures of its own piece: a number can't land above the wrong piece.
        lead = None if i == 0 else (number_slots.fill(leads_in.get(p), number_slots.for_piece(p, facts), 220)
                                    or PIECES[p].lead)
        pieces.append({"id": p, "title": _title(p, facts), "variant": variants[p], "lead": lead})

    design_ids = {d["id"] for d in clean_designs(designs)}
    design = data.get("design") if data.get("design") in design_ids else base["design"]
    if base["design"] == "calm" and facts["flags"]["tight_budget"]:
        design = "calm"  # a tight budget keeps the calm look, whatever the model prefers

    return base | {
        "pieces": pieces, "design": design,
        "intro": number_slots.fill(data.get("intro"), _intro_slots(base, facts), 360) or base["intro"],
        "theme": facts["dream"]["kind"] if "dream" in seq and facts.get("dream") else None,
        "source": "apertus", "model": llm.LLM_NAME,
    }


async def refine(base: dict, facts: dict, profile: dict, designs: list | None) -> dict:
    """Let Apertus arrange the pieces; falls back to `base` whenever it is off, slow or wrong."""
    if not llm.ENABLED:
        return base
    pool = base["_pool"]
    anchor = base["anchor"]
    catalogue = [{"id": p, "title": _title(p, facts), "about": PIECES[p].about,
                  "placeholders_for_its_lead": number_slots.for_prompt(number_slots.for_piece(p, facts))}
                 for p in pool]
    design_list = [{k: d[k] for k in ("id", "label", "mood")} for d in clean_designs(designs)]
    tone = llm.TONE_GUIDE[tone_of(profile)]
    clicked = {"id": anchor, "title": base["title"], "about": PIECES[anchor].about,
               "placeholders_for_the_intro": number_slots.for_prompt(_intro_slots(base, facts))}
    situation = {"status": facts["status"], "money_is_tight": bool(facts["flags"]["tight_budget"])}
    schema = ('{"pieces": ["<ids, the clicked piece first, 2 to ' + str(MAX_PIECES) + ' in total>"], '
              '"design": "<one design id>", "intro": "<at most 2 short sentences>", '
              '"leads": {"<piece id>": "<one short sentence: why this piece follows>"}}')
    messages = [
        {"role": "system", "content": (
            "You arrange building blocks of a customer's personal banking space into one coherent page about what "
            "they clicked. Pick the blocks that explain it best, in the order that tells the clearest story "
            "(why it is so, details, what they can plan, what to do). Choose the one design that fits the page. "
            f"Write in English, addressed to the customer as 'you'. Style: {tone} "
            f"{number_slots.RULES} The intro may use the clicked block's placeholders; the lead of a block only "
            "that block's own placeholders. Add no advice and no facts of your own. "
            "Talk to the customer about their money, never about the page: do not mention blocks, pieces, cards, "
            "modules or what they clicked. "
            "Never suggest loans, credit or investments. "
            f"Answer with JSON only, exactly this shape: {schema}")},
        {"role": "user", "content": (
            f"Clicked block (JSON): {json.dumps(clicked, ensure_ascii=False)}\n"
            f"Other blocks (JSON): {json.dumps(catalogue, ensure_ascii=False)}\n"
            f"Designs (JSON): {json.dumps(design_list, ensure_ascii=False)}\n"
            f"Situation (JSON): {json.dumps(situation)}")},
    ]
    try:
        response = await llm._client.chat.completions.create(model=llm.LLM_NAME, messages=messages, temperature=0.2,
                                                              max_tokens=450)
        data = _parse_json(response.choices[0].message.content or "")
    except Exception as error:  # noqa: BLE001 - any model failure keeps the rule-based composition
        print(f"compose failed: {error}", flush=True)
        return base
    if data is None:
        print("compose: no JSON in the model answer", flush=True)
        return base
    return apply_model_answer(base, data, facts, designs)


def public(composition: dict) -> dict:
    return {k: v for k, v in composition.items() if not k.startswith("_")}
