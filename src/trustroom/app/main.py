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

import json
import time
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import adapt, bank, chat, llm, memory, profile as profiles
from . import compose as composer
from .insights import build_facts, plan_goal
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
    """The shared facts plus what depends on this profile (the customer's own goal). Never mutates the cache."""
    return {**facts, "dream": plan_goal(profile.get("goal"), facts, date.fromisoformat(facts["today"]))}


async def _room(token: str, fresh: bool = False) -> tuple[dict, dict]:
    facts = await _facts(token, fresh)
    profile = profiles.load(facts["customer"]["id"])
    return profile, _personal(facts, profile)


def _account_ids(facts: dict) -> set[str]:
    return {a["account_id"] for a in facts["accounts"]}


def _response(profile: dict, facts: dict, include_facts: bool = True) -> dict:
    standard = build_layout(profiles.new_profile(profile["customer_id"]) | profiles.STANDARD, {**facts, "dream": None})
    out = {"profile": profiles.public(profile), "layout": adapt.room_layout(profile, facts), "standard_layout": standard,
           "suggested": profiles.suggested_from_data(facts), "chat_suggestions": chat.suggestions(facts, profile),
           "llm": llm.ENABLED}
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
    view: str
    focus: list[str] = []
    tone: str = "factual"
    free_text: str = ""
    goal: dict | None = None


@app.post("/api/onboarding")
async def onboarding(body: Onboarding, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    interpretation = await llm.interpret(body.free_text)
    fresh = profiles.new_profile(profile["customer_id"])
    # Answering again changes the view, but keeps the history and the customer's memories.
    for key in ("log", "memories", "memory_edits"):
        fresh[key] = profile.get(key) or fresh[key]
    profiles.apply_answers(fresh, body.model_dump(), interpretation, _account_ids(facts))
    profiles.save(fresh)
    return _response(fresh, _personal(facts, fresh)) | {"interpretation": interpretation}


class ProfilePatch(BaseModel):
    view: str | None = None  # complexity: "calm" (simple), "overview" (balanced) or "deep" (detailed)
    focus: list[str] | None = None
    hidden: list[str] | None = None
    add: str | None = None
    goal: dict | None = None
    remove_goal: bool = False


@app.patch("/api/profile")
async def patch_profile(body: ProfilePatch, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    if body.view and profiles.set_view(profile, body.view):
        profiles.log(profile, "you", f"You chose the {profiles.mode_of(profile['detail'])} view.")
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


@app.post("/api/profile/reset")
async def reset(body: Reset, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    if body.scope == "all":
        profile = profiles.new_profile(profile["customer_id"])
    else:
        for key in ("engagement", "ignored", "dismissed", "last_visible"):
            profile[key] = {} if key in ("engagement", "ignored") else []
        profile["counters"] = {"detail_requests": 0, "sessions": 0}
        profile["last_session"] = None
        profiles.log(profile, "you", "You reset what the TrustRoom learned from your usage.")
    profiles.save(profile)
    return _response(profile, _personal(facts, profile))


@app.get("/api/narrative")
async def narrative(authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    tone = profiles.tone_of(profile)
    key = (facts["customer"]["id"], facts["status"], tone, tuple(a["id"] for a in facts["alerts"]))
    if key not in _narrative_cache:
        _narrative_cache[key] = await llm.narrate(facts, tone)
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


@app.post("/api/chat")
async def chat_endpoint(body: Chat, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    if not body.messages:
        raise HTTPException(422, "No message")
    return await chat.answer(body.messages, facts, profile)


# --- Memories ------------------------------------------------------------------------------------

def _memories(profile: dict, facts: dict) -> dict:
    return {"items": memory.all_memories(facts, profile), "deleted": memory.deleted_count(facts, profile)}


@app.get("/api/memories")
async def list_memories(authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    return _memories(profile, facts)


class MemoryText(BaseModel):
    text: str


@app.post("/api/memories")
async def add_memory(body: MemoryText, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    if not memory.add(profile, body.text):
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
