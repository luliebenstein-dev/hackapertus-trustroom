"""Set up the four demo personas through the real onboarding API, as each customer would answer the questions.

    Daniela: getting through the month, simple and calm      -> simple view
    Lukas:   loves data and charts, knows the terms           -> detailed view, charts first
    Jana:    career starter, saving for a Tesla Model Y       -> balanced view around her goal
    Marco:   homeowner, a mortgage tranche to renew           -> the homeowner's desks around that decision

Run with the stack up (starter/ and src/):  python3 src/trustroom/scripts/demo_personas.py
It starts each profile over, so usage the TrustRoom learned from earlier clicks is gone. It also removes what earlier
tries left behind: documents uploaded in the chat (here and in the bank's document storage) and widgets the TrustRoom
pinned to the e-banking dashboard. The bank's own widgets stay. The TrustRoom keeps learning
from every visit (after a few it suggests hiding unused parts, a simpler view, …): run this before each demo.
Login in the e-banking (http://localhost:8090) or http://localhost:3000/?demo=<name>: same profile either way.
"""
import json, urllib.request
API, TR = "http://localhost:8000/api", "http://localhost:3000/api"
def call(url, body=None, token=None, method=None):
    r = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method or ("POST" if body is not None else "GET"),
                               headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(r) as resp:
        body = resp.read()
        return json.loads(body) if body else {}
def token(u): return call(f"{API}/auth/login", {"username": u, "password": u + "2026"})["token"]
answers = {
    "daniela": {"depth": "ok", "literacy": "low", "time": "low", "losses": "stress", "focus": ["month"], "contact": "on_demand", "consent": True},
    "lukas": {"depth": "all", "literacy": "high", "time": "high", "losses": "all", "focus": ["invest", "spending"], "contact": "weekly", "consent": True},
    "jana": {"depth": "overview", "literacy": "mid", "time": "mid", "losses": "calm", "focus": ["goal", "spending"], "contact": "weekly", "consent": True},
    "marco": {"depth": "overview", "literacy": "mid", "time": "mid", "losses": "calm", "focus": ["mortgage", "month"], "contact": "weekly", "consent": True},
}
def clean_up(t):
    for d in call(f"{TR}/documents", token=t)["items"]:
        call(f"{TR}/documents/{d['id']}", token=t, method="DELETE")
    for board in call(f"{API}/dashboards", token=t)["items"]:
        for w in call(f"{API}/dashboards/{board['id']}/widgets", token=t)["items"]:
            if (w.get("custom") or {}).get("created_by") == "Adaptive TrustRoom":
                call(f"{API}/dashboards/{board['id']}/widgets/{w.get('widget_id') or w.get('id')}", token=t, method="DELETE")
    for d in call(f"{API}/documents", token=t)["items"]:  # uploads that only reached the bank's storage
        if (d.get("description") or "").startswith("Uploaded in the TrustRoom"):
            call(f"{API}/documents/{d.get('document_id') or d.get('id')}", token=t, method="DELETE")


for u, a in answers.items():
    t = token(u)
    clean_up(t)
    call(f"{TR}/profile/reset", {"scope": "all"}, t)
    if u == "jana":
        accounts = call(f"{TR}/room", token=t)["facts"]["accounts"]
        sav = next(x["account_id"] for x in accounts if x["type"] == "savings")
        a = a | {"goal": {"name": "Tesla Model Y", "kind": "car", "target": 44990, "account_id": sav}}
    room = call(f"{TR}/onboarding", a, t)
    L = room["layout"]
    print(u, "| mode", L["mode"], "| sections", [s["id"] for s in L.get("sections", [])], "| modules", [m["id"] for m in L["modules"]])
