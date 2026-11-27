"""Ask the demo's web questions once, so their search results are in the TrustRoom's cache (24 hours, on disk).

Search engines may block after many queries (Google and DuckDuckGo did during testing); with a warm cache the demo
answers from what was found before. Run shortly before the demo, with the stack up:
    python3 src/trustroom/scripts/warm_search.py
Asking as the demo customers leaves chat memories and usage in their profiles, so at the end it sets the three
personas up fresh again (scripts/demo_personas.py); the search cache stays.
"""
import json
import runpy
import urllib.request
from pathlib import Path

QUESTIONS = {
    "jana": ["Was kostet ein Tesla Model Y in der Schweiz?",
             "Wie hoch ist die Strassenverkehrssteuer für Elektroautos im Kanton Bern?",
             "What is the pillar 3a maximum for 2026?",
             "How big should an emergency fund be in Switzerland?",
             "Was kostet eine Vollkaskoversicherung für ein Elektroauto ungefähr?"],
    "daniela": ["Wie funktioniert die Prämienverbilligung der Krankenkasse im Kanton Zürich?",
                "Wo bekomme ich kostenlose Budgetberatung in Winterthur?"],
    "lukas": ["Wie hoch ist die Inflation in der Schweiz aktuell?", "What is the current SARON rate?"],
}


def post(url, body, token=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    return json.load(urllib.request.urlopen(req, timeout=240))


for user, questions in QUESTIONS.items():
    token = post("http://localhost:8000/api/auth/login", {"username": user, "password": f"{user}2026"})["token"]
    for q in questions:
        r = post("http://localhost:3000/api/chat", {"messages": [{"role": "user", "content": q}]}, token)
        found = len((r.get("web") or {}).get("sources") or [])
        print(f"{user:8} {'ok ' if found else '-- '} {found} sources  {q}")

print("setting the demo personas up fresh again:")
runpy.run_path(str(Path(__file__).with_name("demo_personas.py")))
