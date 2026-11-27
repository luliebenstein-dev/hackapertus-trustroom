"""Adaptive TrustRoom backend.

    browser (web/, iframe in the e-banking)
        │  Authorization: Bearer <access_token from the e-banking context>
        ▼
    this app ──► banking API   (all customer data; the numbers)
             ──► Apertus       (headline wording, reading free-text answers; optional)
             ──► DATA_DIR      (the customer's TrustRoom profile, stays inside the bank)

The customer is identified by their banking token: the API tells us whose token it is, so one
customer can never read or change another customer's profile.
"""

from __future__ import annotations

import time
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import adapt, bank, llm, profile as profiles
from .insights import build_facts
from .layout import MODULES

WEB = Path(__file__).resolve().parent.parent / "web"
FACTS_TTL = 120  # seconds

app = FastAPI(title="Adaptive TrustRoom")
_facts_cache: dict[str, tuple[float, dict]] = {}
_narrative_cache: dict[tuple, dict] = {}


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
    today = date.fromisoformat(raw["system"]["today"])
    facts = build_facts(raw, today)
    _facts_cache[token] = (time.time(), facts)
    return facts


async def _room(token: str, fresh: bool = False) -> tuple[dict, dict]:
    facts = await _facts(token, fresh)
    return profiles.load(facts["customer"]["id"]), facts


def _response(profile: dict, facts: dict, include_facts: bool = True) -> dict:
    out = {"profile": profiles.public(profile), "layout": adapt.room_layout(profile, facts),
           "suggested": profiles.suggested_from_data(facts), "llm": llm.ENABLED}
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


@app.post("/api/onboarding")
async def onboarding(body: Onboarding, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    interpretation = await llm.interpret(body.free_text)
    fresh = profiles.new_profile(profile["customer_id"])
    fresh["log"] = profile.get("log", [])
    profiles.apply_answers(fresh, body.model_dump(), interpretation)
    profiles.save(fresh)
    return _response(fresh, facts) | {"interpretation": interpretation}


class ProfilePatch(BaseModel):
    detail: float | None = None
    tone: str | None = None
    focus: list[str] | None = None
    hidden: list[str] | None = None
    add: str | None = None


@app.patch("/api/profile")
async def patch_profile(body: ProfilePatch, authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    if body.detail is not None:
        before = profiles.mode_of(profile["detail"])
        profile["detail"] = min(max(body.detail, 0.0), 1.0)
        after = profiles.mode_of(profile["detail"])
        if before != after:
            profiles.log(profile, "you", f"You switched from {before} to {after} view.")
    if body.tone in profiles.TONES and body.tone != profile["tone"]:
        profile["tone"] = body.tone
        profiles.log(profile, "you", f"You chose a {body.tone} tone.")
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
    profiles.save(profile)
    return _response(profile, facts, include_facts=False)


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
    return _response(profile, facts)


@app.get("/api/narrative")
async def narrative(authorization: str | None = Header(None)) -> dict:
    profile, facts = await _room(_token(authorization))
    tone = profile.get("tone", "factual")
    key = (facts["customer"]["id"], facts["status"], tone, tuple(a["id"] for a in facts["alerts"]))
    if key not in _narrative_cache:
        _narrative_cache[key] = await llm.narrate(facts, tone)
    return _narrative_cache[key]


# --- Static frontend ----------------------------------------------------------------------------

app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
