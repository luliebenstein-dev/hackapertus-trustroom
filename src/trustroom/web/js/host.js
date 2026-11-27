// Connection to the e-banking (starter/docs/trustroom-panel-context.md): handshake, context, deep links.
// Opened directly in a browser (not in the e-banking's iframe), it offers a demo login instead.

import { h } from "./util.js";

const params = new URLSearchParams(location.search);
const embedded = window.parent !== window;
const EBANKING = "http://localhost:8090";
export const API = params.get("api") || "http://localhost:8000/api";

function hostOrigin() {
  let origin = sessionStorage.getItem("tr-host");
  if (!origin && document.referrer) {
    origin = new URL(document.referrer).origin;
    if (origin !== location.origin) sessionStorage.setItem("tr-host", origin);
  }
  return origin || EBANKING;
}
const host = hostOrigin();

function send(type, payload = {}) {
  if (!embedded) return;
  try {
    parent.postMessage({ protocol: "trustroom", version: 1, type, payload }, host);
  } catch (error) {
    console.warn("TrustRoom: cannot reach the host page", error); // e.g. an opaque ("null") parent origin
  }
}

export function navigate(path) {
  if (!path) return;
  if (embedded) send("navigate", { path });
  else window.open(EBANKING + path, "_blank", "noopener");
}

export async function addWidget(context, widget) {
  const auth = { Authorization: `Bearer ${context.access_token}`, "Content-Type": "application/json" };
  const api = context.api_base_url || API;
  let dashboardId = context.dashboard_id;
  if (!dashboardId) {
    const dashboards = await (await fetch(`${api}/dashboards`, { headers: auth })).json();
    dashboardId = (dashboards.items.find((d) => d.is_default) || dashboards.items[0]).id;
  }
  const response = await fetch(`${api}/dashboards/${dashboardId}/widgets`, { method: "POST", headers: auth, body: JSON.stringify({ type: "custom", ...widget }) });
  if (!response.ok) throw new Error(`Widget rejected (${response.status}): ${await response.text()}`);
  send("widgets-changed", { dashboard_id: dashboardId });
  return dashboardId;
}

/** Calls onContext(ctx) for every context from the host; onVisible() when the panel is opened again. */
export function connect({ onContext, onVisible, onStandalone }) {
  let got = false;
  window.addEventListener("message", (e) => {
    if (e.origin !== host || e.data?.protocol !== "trustroom") return;
    if (e.data.type === "context") { got = true; onContext(e.data.payload); }
    if (e.data.type === "visibility" && e.data.payload?.visible) onVisible?.();
  });
  if (embedded) {
    send("ready");
    setTimeout(() => { if (!got) send("request-context"); }, 600);
    setTimeout(() => { if (!got) onStandalone(); }, 3000);
  } else {
    onStandalone();
  }
}

// --- Standalone demo login --------------------------------------------------------------------

const DEMO = [
  ["daniela", "Daniela Rüegg", "34, Winterthur · getting through the month, simple and calm"],
  ["lukas", "Lukas Meier", "38, Zürich · loves data and charts"],
  ["jana", "Jana Widmer", "26, Bern · saving for a Tesla Model Y"],
  ["marco", "Marco Baumann", "46, Wädenswil · homeowner with a mortgage"],
];

export function standaloneLogin(root, onContext) {
  const demo = params.get("demo");
  const saved = sessionStorage.getItem("tr-demo-context");
  if (saved && demo && JSON.parse(saved).demo_user === demo) return onContext(JSON.parse(saved));
  const login = async (user) => {
    const r = await fetch(`${API}/auth/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: user, password: `${user}2026` }) });
    if (!r.ok) throw new Error("Login failed. Is the banking API running on " + API + "?");
    const auth = await r.json();
    const system = await (await fetch(`${API}/system/info`)).json();
    const ctx = { mode: "fullpage", page: { id: "trustroom" }, access_token: auth.token, api_base_url: API, today: system.today, dashboard_id: null, customer: { customer_id: auth.customer_id }, standalone: true };
    sessionStorage.setItem("tr-demo-context", JSON.stringify({ ...ctx, demo_user: user }));
    const url = new URL(location.href);
    url.searchParams.set("demo", user);
    history.replaceState(null, "", url);  // a reload keeps this customer; the plain address shows the start screen
    onContext(ctx);
  };
  // ?demo=daniela logs in that demo customer directly (handy for demos and screenshots).
  if (DEMO.some(([user]) => user === demo)) return login(demo);
  root.replaceChildren(
    h("div", { class: "standalone" },
      h("h1", {}, "Adaptive TrustRoom"),
      h("p", { class: "muted" }, "Not opened from the e-banking. Pick a demo customer:"),
      h("div", { class: "persona-grid" }, DEMO.map(([user, name, desc]) =>
        h("button", { class: "persona", onclick: (e) => login(user).catch((err) => { e.currentTarget.append(h("div", { class: "error" }, err.message)); }) },
          h("b", {}, name), h("span", { class: "muted small" }, desc)))),
      h("p", { class: "muted small" }, "In the e-banking (", h("a", { href: EBANKING, target: "_blank" }, EBANKING), ") the TrustRoom gets the logged-in customer automatically.")));
}

export function logoutStandalone() {
  sessionStorage.removeItem("tr-demo-context");
  const url = new URL(location.href);
  url.searchParams.delete("demo");
  location.assign(url);  // back to the start screen
}

export const isEmbedded = embedded;
