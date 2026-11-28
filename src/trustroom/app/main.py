"""Adaptive TrustRoom backend.

    browser (web/, iframe in the e-banking)
        │  Authorization: Bearer <access_token from the e-banking context>
        ▼
    this app ──► banking API   (all customer data; the numbers)
             ──► Apertus       (chat, headline wording, reading free-text answers; optional)
             ──► DATA_DIR      (the customer's TrustRoom profile, stays inside the bank)

The customer is identified by their banking token: the API tells us whose token it is, so one
customer can never read or change another customer's profile.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import date
from pathlib import Path

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import adapt, afford, builder, glossary, lang, money_facts, saved, amounts, bank, basics_de, cards, chartreply, chat, documents, forecast, goalchat, llm, memory, profile as profiles, purchase, rent, spending, todo, transfers, websearch, whytight, widgets
from . import compose as composer
from .insights import _fmt_chf as _chf, build_facts, plan_goal, status_of, target_alerts
from .layout import MODULES, build_layout

WEB = Path(__file__).resolve().parent.parent / "web"
FACTS_TTL = 120  # seconds

app = FastAPI(title="Adaptive TrustRoom")
_facts_cache: dict[str, tuple[float, dict]] = {}
_narrative_cache: dict[tuple, dict] = {}
_compose_cache: dict[tuple, dict] = {}


def _token(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Missing access token (Authorization: Bearer …)")
    return authorization[7:].strip()


async def _facts(token: str, fresh: bool = False) -> dict:
    hit = _facts_cache.get(token)
    if hit and not fresh and time.time() - hit[0] < FACTS_TTL:
        return hit[1]
    try:
        raw = await bank.fetch_all(token)
    except bank.BankError as error:
        raise HTTPException(error.status, str(error)) from error
    facts = build_facts(raw, date.fromisoformat(raw["system"]["today"]))
    _facts_cache[token] = (time.time(), facts)
    return facts


def _personal(facts: dict, profile: dict) -> dict:
    """The shared facts plus what depends on this profile (own goal, own allocation target). Never mutates the cache."""
    personal = {**facts, "dream": plan_goal(profile.get("goal"), facts, date.fromisoformat(facts["today"]))}
    # Rebuilt every time (facts may already be personal, e.g. after a settings change): never stale or duplicated.
    base = [a for a in facts["alerts"] if not a["id"].startswith("target-")]
    personal["alerts"] = base + target_alerts(facts, profile.get("allocation_target"))
    personal["status"] = status_of(personal["alerts"])
    return personal


async def _room(token: str, fresh: bool = False) -> tuple[dict, dict]:
    facts = await _facts(token, fresh)
    profile = profiles.load(facts["customer"]["id"])
    profiles.set_complexity(profile, facts)  # from the data, never asked
    return profile, _personal(facts, profile)


def _account_ids(facts: dict) -> set[str]:
    return {a["account_id"] for a in facts["accounts"]}


def _response(profile: dict, facts: dict, include_facts: bool = True) -> dict:
    standard = build_layout(profiles.new_profile(profile["customer_id"]) | profiles.STANDARD, {**facts, "dream": None})
    out = {"profile": profiles.public(profile), "layout": adapt.room_layout(profile, facts), "standard_layout": standard,
           "suggested": profiles.suggested_from_data(facts), "chat_suggestions": chat.suggestions(facts, profile),
           "llm": llm.ENABLED,
           # Uploaded documents (no text, only what they are and their key figures, e.g. a renewal offer's rates)
           "documents": [documents.public(d, facts["customer"].get("language", "de") == "de") for d in documents.all_of(facts["customer"]["id"])]}
    if include_facts:
        out["facts"] = facts
    return out


# --- API --------------------------------------------------------------------------------------

@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "llm": llm.ENABLED, "model": llm.LLM_NAME or None}


@app.get("/api/room")
async def get_room(authorization: str | None = Header(None), fresh: bool = False) -> dict:
    profile, facts = await _room(_token(authorization), fresh)
    return _response(profile, facts)


class Onboarding(BaseModel):
    # The six questions (spec section 1). None = skipped.
    depth: str | None = None       # Q1 ok | overview | all
    literacy: str | None = None    # Q2 low | mid | high
    time: str | None = None        # Q3 low | mid | high
    losses: str | None = None      # Q4 stress | calm | all
    focus: list[str] = []          # Q5 topics
    goal: dict | None = None       # Q5 follow-up
    contact: str | None = None     # Q6 on_demand | weekly | daily
    consent: bool = False          # learning from usage (opt-in)
    free_text: str = ""
    view: str | None = None        # answers of the first version (still accepted)
    tone: str | None = None


@app.post("/api/onboarding")
async def onboarding(body: Onboarding, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    interpretation = await llm.interpret(body.free_text)
    fresh = profiles.carry_over(profile, profiles.new_profile(profile["customer_id"]))
    profiles.apply_answers(fresh, body.model_dump(exclude_none=True), interpretation, _account_ids(facts))
    profiles.set_complexity(fresh, facts)
    profiles.save(fresh)
    return _response(fresh, _personal(facts, fresh)) | {"interpretation": interpretation}


class ProfilePatch(BaseModel):
    view: str | None = None  # complexity: "calm" (simple), "overview" (balanced) or "deep" (detailed)
    focus: list[str] | None = None
    hidden: list[str] | None = None
    add: str | None = None
    goal: dict | None = None
    remove_goal: bool = False
    dimensions: dict[str, float] | None = None   # the customer states a value
    lock: dict[str, bool] | None = None          # lock / unlock a dimension
    reset_dimension: str | None = None           # back to the customer's own answer
    view_locked: bool | None = None
    large_text: bool | None = None
    web_search: bool | None = None  # general questions may be looked up on the web (never with customer data)
    consent: bool | None = None
    rhythm: str | None = None
    allocation_target: dict | None = None
    clear_target: bool = False
    feedback: str | None = None                  # "more" | "less"


@app.patch("/api/profile")
async def patch_profile(body: ProfilePatch, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    if body.view:
        profiles.set_view(profile, body.view)  # logs the change itself
    if body.focus is not None:
        profile["focus"] = [t for t in body.focus if t in profiles.TOPICS][:4]
        profiles.log(profile, "you", "You changed your topics: "
                     + (", ".join(profiles.TOPICS[t].lower() for t in profile["focus"]) or "none") + ".")
    if body.hidden is not None:
        profile["hidden"] = [m for m in body.hidden if m in MODULES]
    if body.add in MODULES:
        if body.add not in profile["added"]:
            profile["added"].append(body.add)
        profile["hidden"] = [m for m in profile["hidden"] if m != body.add]
        adapt.apply_events(profile, [{"kind": "add", "module": body.add}])
        profiles.log(profile, "you", f"You added “{MODULES[body.add].title}”.")
    if body.goal is not None:
        goal = profiles.clean_goal(body.goal, _account_ids(facts))
        if goal:
            profile["goal"] = goal
            if "goal" not in profile["focus"]:
                profile["focus"].append("goal")
            profiles.log(profile, "you", f"You set your goal: {goal['name']}.")
    if body.remove_goal and profile.get("goal"):
        profiles.log(profile, "you", f"You removed your goal “{profile['goal']['name']}”.")
        profile["goal"] = None
    for name, value in (body.dimensions or {}).items():
        if name in profiles.DIMENSIONS and name != "complexity" and 0 <= value <= 1:
            profiles.set_stated(profile, name, float(value), "You changed a setting")
    for name, locked in (body.lock or {}).items():
        if name in profiles.DIMENSIONS:
            profile["dimensions"][name]["locked"] = bool(locked)
            profiles.log(profile, "you", f"You {'locked' if locked else 'unlocked'} “{profiles.DIMENSION_LABELS[name]}”.")
    if body.reset_dimension in profiles.DIMENSIONS:
        profiles.reset_dimension(profile, body.reset_dimension)
    if body.view_locked is not None and body.view_locked != profile["ui"].get("view_locked"):
        profile["ui"]["view_locked"] = body.view_locked
        profiles.log(profile, "you", "You locked your view." if body.view_locked else "You unlocked your view.")
    if body.large_text is not None:
        profile["ui"]["large_text"] = body.large_text
    if body.web_search is not None and body.web_search != profile["ui"].get("web_search", True):
        profile["ui"]["web_search"] = body.web_search
        profiles.log(profile, "you", "You allowed web search for general questions." if body.web_search
                     else "You switched web search off.")
    if body.consent is not None:
        profile["consent"]["behavioural_profiling"] = {"granted": body.consent, "at": profiles.now(),
                                                       "text_version": profiles.CONSENT_TEXT_VERSION}
        profiles.log(profile, "you", "You allowed learning from your usage." if body.consent
                     else "You switched off learning from your usage.")
    if body.rhythm in profiles.RHYTHMS:
        profile["checkin"]["rhythm"] = body.rhythm
        profiles.set_stated(profile, "notification_tolerance",
                            profiles.ANSWER_VALUES["notification_tolerance"][body.rhythm], "You changed how often we get in touch")
    if body.clear_target:
        profile["allocation_target"] = None
        profiles.log(profile, "you", "You removed your allocation target.")
    elif body.allocation_target is not None:
        target = profiles.clean_target(body.allocation_target)
        if not target:
            raise HTTPException(422, "The target shares must be between 0 and 100% and add up to 100%.")
        profile["allocation_target"] = target
        profiles.log(profile, "you", "You set an allocation target.")
    if body.feedback in ("more", "less"):
        adapt.feedback(profile, body.feedback)
    profiles.save(profile)
    facts = _personal(facts, profile)
    return _response(profile, facts, include_facts=True)


class Events(BaseModel):
    events: list[dict]


@app.post("/api/events")
async def events(body: Events, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    adapt.apply_events(profile, body.events)
    profiles.save(profile)
    return _response(profile, facts, include_facts=False)


class Decision(BaseModel):
    accept: bool


@app.post("/api/suggestions/{suggestion_id}")
async def decide(suggestion_id: str, body: Decision, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    adapt.resolve(profile, suggestion_id, body.accept)
    profiles.save(profile)
    return _response(profile, facts, include_facts=False)


class Reset(BaseModel):
    scope: str = "learning"  # "learning": forget usage only; "all": start over with the questions


# --- Apertus builds the room (the homeowner's TrustRoom, builder.py) ---------------------------------------------

class BuildAnswers(BaseModel):
    answers: dict = {}


@app.get("/api/builder")
async def builder_questions(authorization: str | None = Header(None)) -> dict:
    """The survey, its suggestions taken from the customer's own situation, and their last answers (to change)."""
    profile, facts = await _room(_token(authorization))
    return {"questions": builder.questions(facts), "last_answers": (profile.get("built_room") or {}).get("answers"),
            "llm": llm.ENABLED, "blocks": len(builder.available(facts))}


@app.post("/api/builder")
async def builder_build(body: BuildAnswers, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    answers = builder.clean_answers(body.answers, facts)
    imported = 0
    if answers.get("memory"):  # the Claude memory they added: what is about money also goes to the Memory tab, for the chat
        mem, known = answers["memory"], {m["text"].lower() for m in profile.get("memories") or []}
        for text in mem["items"]:
            if memory.is_relevant(text) and text.lower() not in known and memory.add(profile, text, source="import", origin=mem["origin"]):
                known.add(text.lower())
                imported += 1
    result = await builder.build(answers, facts)
    result["memory"] = {"name": answers["memory"]["name"], "entries": len(answers["memory"]["items"]), "kept": imported} if answers.get("memory") else None
    profile["built_room"] = {**result, "answers": answers, "built_at": profiles.now()}
    profiles.log(profile, "apertus" if result["source"] == "apertus" else "learned",
                 f"Built your TrustRoom from your answers ({len(result['plan']['tabs'])} tabs).")
    profiles.save(profile)
    return _response(profile, _personal(facts, profile))


@app.post("/api/builder/skip")
async def builder_skip(authorization: str | None = Header(None)) -> dict:
    """No survey: the ready-made desks. The survey stays one click away."""
    profile, facts = await _room(_token(authorization))
    profile["built_room"] = {"skipped": True, "answers": (profile.get("built_room") or {}).get("answers")}
    profiles.save(profile)
    return _response(profile, _personal(facts, profile))


@app.delete("/api/builder")
async def builder_restart(authorization: str | None = Header(None)) -> dict:
    """Back to the survey (the last answers stay filled in)."""
    profile, facts = await _room(_token(authorization))
    profile["built_room"] = {"answers": (profile.get("built_room") or {}).get("answers")}
    profiles.save(profile)
    return _response(profile, _personal(facts, profile))


@app.post("/api/profile/reset")
async def reset(body: Reset, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    if body.scope == "all":
        profile = profiles.new_profile(profile["customer_id"])
    else:
        for key in ("engagement", "ignored", "cooldowns", "ask_gap_bonus"):
            profile[key] = {}
        profile["dismissed"], profile["last_visible"] = [], []
        profile["counters"] = {"sessions": 0}
        profile["last_session"] = profile["last_eval"] = None
        for name in profiles.DIMENSIONS:
            s = profile["dimensions"][name]
            if name != "complexity" and (s.get("evidence") or s.get("inferred_value") is not None):
                if s.get("stated_value") is not None:
                    s.update({"value": s["stated_value"], "source": "stated"})
                s.update({"inferred_value": None, "evidence": [], "drift": [], "gap_sessions": 0, "gap_since": None})
        profiles.recompute(profile)
        profiles.log(profile, "you", "You reset what the TrustRoom learned from your usage.")
    profiles.save(profile)
    return _response(profile, _personal(facts, profile))


@app.get("/api/profile/export")
async def export_profile(authorization: str | None = Header(None)) -> JSONResponse:
    """Everything stored about this customer (GDPR / nFADP right of access and portability)."""
    profile, _ = await _room(_token(authorization))
    return JSONResponse(profiles.export(profile), headers={
        "Content-Disposition": f'attachment; filename="trustroom-profile-{profile["customer_id"]}.json"'})


@app.delete("/api/profile")
async def delete_profile(authorization: str | None = Header(None)) -> dict:
    """Right to erasure: profile, memories, learning and log are deleted. The bank data itself is untouched."""
    profile, facts = await _room(_token(authorization))
    profiles.delete(profile["customer_id"])
    _narrative_cache.clear()
    fresh = profiles.new_profile(profile["customer_id"])
    return _response(fresh, _personal(facts, fresh)) | {"deleted": True}


@app.get("/api/narrative")
async def narrative(authorization: str | None = Header(None), calm: bool = False) -> dict:
    profile, facts = await _room(_token(authorization))
    tone = "reassuring" if calm else profiles.tone_of(profile)
    key = (facts["customer"]["id"], facts["status"], tone, calm, tuple(a["id"] for a in facts["alerts"]))
    if key not in _narrative_cache:
        _narrative_cache[key] = await llm.narrate(facts, tone, calm=calm)
    return _narrative_cache[key]


class Compose(BaseModel):
    piece: str
    alert: str | None = None
    available: list[str] | None = None  # pieces the browser can render
    designs: list[dict] = []  # designs the browser offers: [{id, label, mood, fits}]
    standard: bool = False
    ai: bool = False  # True: let Apertus arrange it (slower); False: the rule-based composition


@app.post("/api/compose")
async def compose_endpoint(body: Compose, authorization: str | None = Header(None)) -> dict:
    """Fit the pieces together around what the customer clicked (see app/compose.py)."""
    profile, facts = await _room(_token(authorization))
    client_pieces = [p for p in body.available if isinstance(p, str)][:100] if body.available is not None else None
    try:
        base = composer.compose(body.piece, facts, profile, alert_id=body.alert, client_pieces=client_pieces,
                                designs=body.designs, standard=body.standard)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    if not (body.ai and llm.ENABLED):
        return composer.public(base)
    key = (facts["customer"]["id"], facts["today"], facts["status"], json.dumps(composer.public(base), sort_keys=True, ensure_ascii=False),
           profiles.tone_of(profile), json.dumps(composer.clean_designs(body.designs), sort_keys=True))
    if key not in _compose_cache:
        if len(_compose_cache) > 500:
            _compose_cache.clear()
        _compose_cache[key] = composer.public(await composer.refine(base, facts, profile, body.designs))
    return _compose_cache[key]


class Chat(BaseModel):
    messages: list[dict]
    calm: bool = False  # the customer pressed the calm button: gentler, shorter answers
    web_query: str | None = None       # the search words the customer allowed under the previous answer (nothing else is sent)
    last_widget: dict | None = None    # the widget shown just before: "nur die nächsten 14 Tage" refines it
    document_ids: list[str] = []       # documents the customer attached in this conversation


# --- Documents: uploaded in the chat, stored at the bank, read by the bank's OCR (app/documents.py) ----------------

@app.post("/api/documents")
async def upload_document(request: Request, authorization: str | None = Header(None),
                          x_filename: str | None = Header(None)) -> dict:
    """The raw file in the body, its name in X-Filename. Stored in the bank's document storage, read by the bank's OCR."""
    token = _token(authorization)
    facts = await _facts(token)
    data = await request.body()
    from urllib.parse import unquote
    name = unquote(x_filename or "document.pdf")
    try:
        doc = await documents.upload(token, facts["customer"]["id"], name, data)
    except documents.UploadError as error:
        raise HTTPException(422, str(error)) from error
    de = facts["customer"].get("language", "de") == "de"
    print(f"document read: {doc['kind']} ({len(doc['markdown'])} chars) for {facts['customer']['id']}", flush=True)
    return {"document": documents.public(doc, de), "intro": documents.intro(doc, de)}


@app.get("/api/documents")
async def list_documents(authorization: str | None = Header(None)) -> dict:
    facts = await _facts(_token(authorization))
    de = facts["customer"].get("language", "de") == "de"
    return {"items": [documents.public(d, de) for d in documents.all_of(facts["customer"]["id"])]}


@app.delete("/api/documents/{doc_id}")
async def delete_document(doc_id: str, authorization: str | None = Header(None)) -> dict:
    token = _token(authorization)
    facts = await _facts(token)
    doc = documents.delete(facts["customer"]["id"], doc_id)
    if not doc:
        raise HTTPException(404, "No such document")
    if doc.get("bank_id"):  # also from the bank's storage
        try:
            async with httpx.AsyncClient(timeout=15) as http:
                await http.delete(f"{bank.BANKING_API_URL}/documents/{doc['bank_id']}", headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError as error:
            print(f"bank document delete failed: {error}", flush=True)
    return {"deleted": doc_id}


@app.post("/api/chat")
async def chat_endpoint(body: Chat, authorization: str | None = Header(None)) -> dict:
    token = _token(authorization)
    profile, facts = await _room(token)
    if not body.messages:
        raise HTTPException(422, "No message")
    result = await _chat_answer(body, token, profile, facts)
    question = next((m.get("content") for m in reversed(body.messages) if m.get("role") == "user"), "") or ""
    if _german(str(question)):  # figures carry English dates ("Wed 31 Mar 2027"): in German the Swiss way, and ss, not ß
        for field in ("key", "text", "step"):
            if isinstance(result.get(field), str):
                result[field] = lang.german_dates(result[field]).replace("ß", "ss")
    # Every figure of the bank's data in the answer is marked: its meaning on hover, its bookings on a click
    # (Apertus' answers carry them already; the exact answers get them here).
    # Only for the classic exact answers (they print the same figures the slots hold), and only amounts in CHF that
    # mean one thing: live, "CHF 467" (subscriptions paid online) was linked to an unrelated booking of the same amount.
    # The newer exact answers (rent, online shops, projections, documents, …) bring their own figures with their bookings.
    if isinstance(result, dict) and not result.get("figures") and result.get("source") == "facts" and result.get("intent") in CLASSIC_INTENTS:
        q = next((m.get("content") for m in reversed(body.messages) if m.get("role") == "user"), "") or ""
        try:
            slots = chat.chat_slots(facts, str(q))
            counts: dict[str, int] = {}
            for s in slots.values():
                counts[s.value] = counts.get(s.value, 0) + 1
            unique = {n: s for n, s in slots.items() if counts[s.value] == 1 and "CHF" in s.value and s.path}
            found = chat.figures_in(f"{result.get('key') or ''} {result.get('text') or ''} {result.get('step') or ''}", unique)
            if found:
                result["figures"] = found
        except Exception as error:  # noqa: BLE001 - marking figures is a help, never a reason to fail
            print(f"figures not marked: {error}", flush=True)
    return result


CLASSIC_INTENTS = {intent for intent, _ in basics_de.INTENTS} | {"spending", "payday", "bills", "mortgage", "portfolio", "savings",
                                                               "best_month", "worst_month", "status", "dream", "goal"}


async def _chat_answer(body: Chat, token: str, profile: dict, facts: dict) -> dict:
    question = next((m.get("content") for m in reversed(body.messages) if m.get("role") == "user"), "") or ""
    q, de = str(question)[:600], _german(str(question))
    approved = " ".join(str(body.web_query).split())[:200] if body.web_query else None
    offer_web = websearch.ENABLED and profile.get("ui", {}).get("web_search", True)
    await _load_rates(token)  # "eine zwanzigtausend Euro Kreuzfahrt": converted at the bank's own rate
    # The price for a goal we asked about ("Für «X» habe ich keinen Preis gefunden. Nenn mir den Preis …"): "CHF 5'000"
    if goalchat.pending_price(q[:200], profile) and not approved:
        result = await goalchat.complete(q[:200], facts, profile, _account_ids(facts))
        profiles.save(profile)
        return result
    # Questions about a document the customer attached ("Stimmt der Lohn mit dem Konto überein?"): read inside the bank.
    docs = [d for d in documents.attached(facts["customer"]["id"], body.document_ids) if documents.about(q, d)]
    if docs:
        about_doc = await documents.answer(q, docs, facts, de)
        if about_doc:
            return about_doc
    # "Erstelle mir ein Widget mit allen Zahlungen der nächsten 30 Tage": a preview, pinned only on a click.
    if widgets.is_request(q, body.last_widget):
        return widgets.answer(q, facts, de, body.last_widget)
    if goalchat.wants_change(q):  # "Ändere mein Ziel auf …", "Neues Ziel: …": the goal changes at once
        result = await goalchat.change(q, facts, profile, _account_ids(facts))
        if result.get("room_changed") or result.get("profile_changed"):
            profiles.save(profile)
        return result
    if transfers.is_request(q):  # "Überweise 50 an …": a card to check and confirm, nothing is sent
        return await transfers.from_chat(q, facts, token)
    # "Wie kann ich schneller für den Tesla sparen?": their own goal's plan and levers, not a price to look up.
    if afford.wants_plan(q, facts):
        return afford.plan_answer(q, facts, de)
    # "Kann ich mir die Japan-Reise mit meinen Ersparnissen leisten?": a goal they are already saving for, answered from
    # their own goals and accounts (and an uploaded offer for it), never from the web.
    if afford.wanted(q, facts):
        result = afford.answer(q, facts, de, documents.offer_for(facts["customer"]["id"], afford.find_goal(q, facts)))
        if result:
            return result
    # "Was ist der Unterschied zwischen SARON und Festhypothek?": fixed, checked texts of the bank, not the model's
    if glossary.wanted(q):
        result = glossary.answer(q, de)
        if result:
            return result
    # Everyday questions Apertus can't back with figures: exact from the bank (money_facts.py)
    if money_facts.housing_wanted(q):
        result = money_facts.housing(q, facts, de)
        if result:
            return result
    if money_facts.positions_wanted(q, facts):
        return money_facts.positions(q, facts, de)
    if money_facts.subs_wanted(q):
        result = await money_facts.subscriptions(token, q, facts, de)
        if result:
            return result
    if money_facts.incoming_wanted(q) and not rent.wanted(q):
        result = await money_facts.incoming(token, q, facts, de)
        if result:
            return result
    # "How much did I spend at online shops last month?": the card's online purchases, read from the bank, summed exactly.
    if cards.wanted(q):
        result = await cards.answer(token, q, facts, de)
        if result:
            return result
    # "Did I pay my rent in each of the last 3 months?": checked month by month in the bookings.
    if rent.wanted(q):
        result = await rent.answer(token, q, facts, de)
        if result:
            return result
    # "Komme ich in den nächsten 3 Monaten in einen Engpass?", "Was wäre, wenn ich jeden Monat 500 mehr ausgebe?":
    # a month-by-month projection (and the scenario applied to it), not only until payday.
    if forecast.wanted(q, facts):
        return forecast.answer(q, facts, de)
    # "Warum ist es diesen Monat so knapp?": the bills until payday, a missing income, everyday costs, said exactly.
    if whytight.wanted(q, facts):
        return whytight.answer(q, facts, de)
    # "Wie hoch war meine Sparquote letztes Jahr?", "How much did I save this year?": summed exactly from the months.
    if saved.wanted(q, facts):
        result = saved.answer(q, facts, de)
        if result:
            return result
    # "Was kann ich tun, damit es besser wird?": the open points the bank found, each with its next step.
    if todo.wanted(q, facts):
        result = todo.answer(q, facts, de)
        if result.pop("translate", False) and llm.ENABLED:  # the steps are written in English; the bold line is ours
            german = await chat._translate(result["text"], q)
            if german:
                lines = [l for l in german.splitlines() if l.strip()]
                while lines and lines[0].rstrip().endswith("?"):  # it sometimes repeats the question first
                    lines.pop(0)
                if lines:
                    result["text"] = "\n".join(lines).replace("ß", "ss")  # Swiss German
                    result["translated"] = True
        return result
    # "… over the last 6 months as a chart?": a chart (pinnable as a widget), not a sentence.
    if chartreply.wanted(q):
        result = chartreply.answer(q, facts, de)
        if result:
            return result
    # Everyday questions in German (Zahltag, Rechnungen, Bin ich okay?, Ziel, …): written in German by the code, instantly.
    if not body.calm:
        basic = basics_de.answer(q, facts)
        if basic:
            return basic
    # Spending and income ("Wie viel habe ich im Oktober für Restaurants ausgegeben?"): exact, from the bookings.
    if spending.wanted(q) and not purchase.given_price(q):
        spent = spending.answer(q, facts)
        if spent:
            spent["suggestions"] = spending_suggestions(str(question))
            return spent
    # "Was kostet ein Porsche Panamera, kann ich ihn mir leisten?": with a price they name, the bank works it out at
    # once; without one it asks for the price and offers a search (only after their yes, for the words shown).
    if not body.calm and offer_web and purchase.wanted(q, facts):
        try:
            bought = await asyncio.wait_for(purchase.answer(q, facts, profile, approved=approved), ANSWER_SECONDS)
        except asyncio.TimeoutError:  # too slow: ask for the price, the goal follows from it
            name = purchase.product_from_question(str(question))
            bought = goalchat.ask_price(name, profile, (lambda d, e: d) if de else (lambda d, e: e), searched=bool(approved)) if name else None
        if bought:
            if bought.get("profile_changed"):
                profiles.save(profile)  # the goal waiting for its price
            return bought
    # Everything else: Apertus, within the time budget.
    step = await websearch.step(q, facts, approved, offer_web, de)
    try:
        result = await asyncio.wait_for(chat.answer(body.messages, facts, profile, calm=body.calm, web_step=step), ANSWER_SECONDS)
    except asyncio.TimeoutError:
        result = {"source": "error"}
    if result.get("source") == "error":
        web = step.get("web")
        fallback = web_quotes_answer(str(question), web["query"], web["results"]) if web else None
        result = fallback or no_model_answer(str(question), facts)  # never an error: the sources, or what's certain
    if step.get("consent") and not result.get("web"):
        result["consent"] = step["consent"]  # "Darf ich das im Internet nachschlagen?": nothing was sent yet
        if result.get("source") != "apertus" or not result.get("checked") or websearch.META_TALK.search(f"{result.get('key')} {result.get('text')}"):
            result.update(websearch.ask_message(de), step=None, figures=[], note=None, source="consent", checked=True, corrected=False)
    if result.get("memories_used"):
        profiles.save(profile)  # how often each memory helped, shown in the Memory tab
    return result


_rates_loaded = 0.0


async def _load_rates(token: str) -> None:
    """The bank's monthly FX rates (GET /fx-rates), at most once an hour; without them a fixed fallback rate is used."""
    global _rates_loaded
    if time.time() - _rates_loaded < 3600:
        return
    try:
        import httpx
        async with httpx.AsyncClient(timeout=3) as http:
            amounts.set_rates((await bank._get(http, "/fx-rates", token)).get("items", []))
        _rates_loaded = time.time()
    except Exception as error:  # noqa: BLE001 - the fallback rates still work
        print(f"fx rates failed: {error}", flush=True)


ANSWER_SECONDS = 8.5  # every chat answer within 10 seconds (loading the accounts takes up to a second)
_STOP = re.compile(r"\b(was|wie|wo|wann|warum|wer|welche\w*|ist|sind|der|die|das|ein\w*|ich|mir|mich|mein\w*|du|kannst|bitte|"
                   r"mal|eigentlich|denn|für|von|in|im|zu|zum|zur|und|oder|auf|mit|es|gibt|what|how|where|when|why|who|which|is|are|"
                   r"the|a|an|i|me|my|you|can|could|please|for|of|in|to|and|or|on|with|do|does|there|much|many|viel|hoch)\b", re.I)


def web_quotes_answer(question: str, query: str, results: list[dict]) -> dict | None:
    """Apertus took too long: the sentences of the sources (found with the customer's consent) that match the
    question's key words best, word for word, with their source. No search of its own."""
    words = " ".join(_STOP.sub(" ", re.sub(r"[?!.,;:]", " ", question)).split())
    keys = {w.lower() for w in re.findall(r"[^\W\d_]{4,}|\d+", words)}
    options = list(websearch.quote_options(results).values())
    scored = sorted(options, key=lambda o: (-sum(k in o["text"].lower() for k in keys), o["n"]))
    quotes = [o for o in scored if any(k in o["text"].lower() for k in keys)][:3] or scored[:2]
    if not quotes:
        return None
    de = _german(question)
    return {"key": "Das sagen die Quellen dazu, wörtlich:" if de else "Here is what the sources say, word for word:",
            "text": ("Eine eigene Zusammenfassung von Apertus hat zu lange gedauert; die Sätze unten stammen direkt aus den Quellen."
                     if de else "Apertus took too long for its own summary; the sentences below come straight from the sources."),
            "step": None, "links": [], "source": "facts", "intent": "web_quotes", "quotes": quotes,
            "web": {"query": query, "sources": [{k: r[k] for k in ("n", "title", "url", "domain")} for r in results]}}


def _german(text: str) -> bool:
    return lang.german(text)  # one detector for the whole chat (lang.py)


def spending_suggestions(question: str) -> list[str]:
    if _german(question):
        return ["Wofür gebe ich am meisten aus?", "Wie viel habe ich diesen Monat ausgegeben?", "Wo kann ich sparen?",
                "Wie hoch sind meine Fixkosten?"]
    return ["What do I spend the most on?", "How much did I spend this month?", "Where can I save?", "What are my fixed costs?"]


def no_model_answer(question: str, facts: dict) -> dict:
    """When Apertus doesn't answer in time: no error message, but what the bank knows for sure, and what to ask."""
    de = _german(question)
    ml, lines = facts.get("money_left") or {}, []
    if facts.get("payday") and ml.get("until"):
        day = date.fromisoformat(ml["until"]).strftime("%d.%m." if de else "%d %b")
        lines.append(f"Bis zum Zahltag am {day} bleiben nach den Rechnungen {_chf(ml['after_bills'])}." if de else
                     f"Until payday on {day}, {_chf(ml['after_bills'])} remain after your bills.")
    open_points = [a for a in facts.get("alerts", []) if a["severity"] in ("urgent", "attention")]
    if open_points:
        n = len(open_points)
        lines.append((f"{n} offene{'r' if n == 1 else ''} Punkt{'' if n == 1 else 'e'}, oben in deiner Übersicht." if de else
                      f"Open: {open_points[0]['title']}" + (f" (+{n - 1} more)." if n > 1 else ".")))
    key = ("Darauf habe ich gerade keine Antwort, die ich mit deinen Zahlen belegen kann." if de else
           "I don't have an answer to that right now that I can back with your figures.")
    return {"key": key, "text": "\n".join(lines), "step": ("Frag mich gern konkreter, z. B. nach einem Monat, einer Kategorie oder deinem Ziel."
                                                          if de else "Ask me something more specific, e.g. about a month, a category or your goal."),
            "links": [], "source": "facts", "intent": "fallback",
            "suggestions": spending_suggestions(question)[:2] + (["Ändere mein Ziel auf …"] if de else ["Change my goal to …"])}


# --- Transfers: prepared and checked here, sent only on the customer's click (app/transfers.py) ----------

def _transfer_error(error: transfers.TransferError) -> HTTPException:
    return HTTPException(error.status, {"message": str(error), "errors": error.errors} if error.errors else str(error))


@app.get("/api/transfers/options")
async def transfer_options(authorization: str | None = Header(None)) -> dict:
    token = _token(authorization)
    _, facts = await _room(token)
    return transfers.options(facts, await transfers._context(token))


class TransferFields(BaseModel):
    payee_name: str | None = None
    payee_iban: str | None = None
    amount: float | None = None
    debit_account_id: str | None = None
    credit_account_id: str | None = None
    execution_date: str | None = None
    message: str | None = None


@app.post("/api/transfers/prepare")
async def transfer_prepare(body: TransferFields, authorization: str | None = Header(None)) -> dict:
    token = _token(authorization)
    _, facts = await _room(token)
    try:
        return await transfers.prepare(body.model_dump(), facts, token)
    except transfers.TransferError as error:
        raise _transfer_error(error) from error


class TransferConfirm(BaseModel):
    knows_recipient: bool = False


@app.post("/api/transfers/{draft_id}/confirm")
async def transfer_confirm(draft_id: str, body: TransferConfirm, authorization: str | None = Header(None)) -> dict:
    token = _token(authorization)
    _, facts = await _room(token)
    try:
        result = await transfers.confirm(draft_id, facts["customer"]["id"], token, body.knows_recipient)
    except transfers.TransferError as error:
        raise _transfer_error(error) from error
    _facts_cache.pop(token, None)  # balances and upcoming payments changed
    return result


@app.delete("/api/transfers/{payment_id}")
async def transfer_undo(payment_id: str, authorization: str | None = Header(None)) -> dict:
    token = _token(authorization)
    _, facts = await _room(token)
    try:
        await transfers.undo(payment_id, facts["customer"]["id"], token)
    except transfers.TransferError as error:
        raise _transfer_error(error) from error
    _facts_cache.pop(token, None)
    return {"ok": True}


# --- Memories ------------------------------------------------------------------------------------

def _memories(profile: dict, facts: dict) -> dict:
    return {"items": memory.all_memories(facts, profile), "deleted": memory.deleted_count(facts, profile)}


@app.get("/api/memories")
async def list_memories(authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    return _memories(profile, facts)


class MemoryText(BaseModel):
    text: str
    source: str = "you"  # "you": written by the customer; "chat": suggested in the chat and confirmed by them


@app.post("/api/memories")
async def add_memory(body: MemoryText, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    if not memory.add(profile, body.text, source="chat" if body.source == "chat" else "you"):
        raise HTTPException(422, "The memory is empty or you have reached the limit.")
    profiles.save(profile)
    return _memories(profile, facts)


@app.patch("/api/memories/{memory_id}")
async def edit_memory(memory_id: str, body: MemoryText, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    if not memory.edit(profile, memory_id, body.text, facts):
        raise HTTPException(404, "Memory not found, or the new text is empty.")
    profiles.save(profile)
    return _memories(profile, facts)


@app.delete("/api/memories/{memory_id}")
async def delete_memory(memory_id: str, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    if not memory.delete(profile, memory_id, facts):
        raise HTTPException(404, "Memory not found.")
    profiles.save(profile)
    return _memories(profile, facts)


@app.post("/api/memories/restore")
async def restore_memories(authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    memory.restore(profile)
    profiles.save(profile)
    return _memories(profile, facts)


class ImportPreview(BaseModel):
    text: str
    filename: str = ""


@app.post("/api/memories/import/preview")
async def import_preview(body: ImportPreview, authorization: str | None = Header(None)) -> dict:
    await _room(_token(authorization))  # only for logged-in customers; nothing is stored here
    return memory.preview(body.text, body.filename)


class ImportItems(BaseModel):
    items: list[str]
    origin: str = "another AI assistant"


@app.post("/api/memories/import")
async def import_memories(body: ImportItems, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    origin = body.origin.strip()[:40] or "another AI assistant"
    added = sum(1 for text in body.items[:200] if memory.add(profile, text, source="import", origin=origin))
    profiles.save(profile)
    return _memories(profile, facts) | {"added": added}


# --- Static frontend ----------------------------------------------------------------------------

@app.middleware("http")
async def revalidate_static(request, call_next):
    """Browsers must re-check our JS/CSS, so an update is never mixed with a cached old module."""
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/gallery")
def gallery() -> FileResponse:
    """Every piece, rendered with a demo customer's data, for inspecting the building blocks."""
    return FileResponse(WEB / "gallery.html", headers={"Cache-Control": "no-cache"})
