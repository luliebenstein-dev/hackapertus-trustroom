// Gallery: every registered piece (dashboard modules + web/js/pieces/) as a grid of general building blocks:
// topic (rows) × complexity (simple / balanced / detailed columns), see pieces/catalog.js.
// The pieces are not made for a person: Apertus maps them to each customer later. To show something real, each
// piece is filled with example data from the first demo customer that has data for it.
// For inspecting the building blocks; it changes nothing (no tracking, no clicks through to the e-banking,
// no profile changes). /gallery?show=new shows only the new pieces.

import { API } from "./host.js";
import { setToken, api } from "./api.js";
import "./pieces/index.js";
import { getPiece, pieceIds } from "./puzzle.js";
import { MODULES } from "./modules.js";
import { CATALOG, LEVELS, TOPICS } from "./pieces/catalog.js";
import { h, iconEl } from "./util.js";

const params = new URLSearchParams(location.search);
const SOURCES = ["jana", "lukas", "daniela", "marco"]; // demo logins used only as example data
// Pieces know three views; advanced and expert pieces are drawn in the detailed view.
const MODE = { simple: "simple", balanced: "balanced", detailed: "detailed", advanced: "detailed", expert: "detailed" };
const TONE = { simple: "reassuring", balanced: "factual", detailed: "expert" };
const state = { show: params.get("show") === "new" ? "new" : "all" };
const root = document.getElementById("app");

async function loadExamples() {
  const out = [];
  for (const user of SOURCES) {
    const r = await fetch(`${API}/auth/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: user, password: `${user}2026` }) });
    if (!r.ok) throw new Error(`Could not load example data. Is the banking API running on ${API}?`);
    setToken((await r.json()).token);
    out.push((await api.room()).facts);
  }
  return out;
}

/** Render a piece with the first example data set it works with. */
function renderWith(id, examples, level) {
  const mode = MODE[level];
  for (const facts of examples) {
    const ctx = { facts, mode, tone: TONE[mode], narrative: null, nav: (path) => console.info("[gallery] would open", path), track: () => {} };
    try { return getPiece(id)(ctx); } catch { /* no data for this piece in this example: try the next */ }
  }
  return null;
}

function card(id, examples, mode) {
  const isNew = !(id in MODULES);
  const res = renderWith(id, examples, mode);
  return h("section", { class: `module module-${id} ${res ? "" : "gal-none"}` },
    h("div", { class: "module-head" },
      h("div", {}, h("h3", {}, id.replace(/_/g, " ")),
        h("div", { class: "gal-meta" }, h("span", { class: "gal-id" }, id), isNew ? h("span", { class: "gal-new" }, "new piece") : h("span", {}, "dashboard module")))),
    h("div", { class: "module-body" }, res ? res.body : h("p", { class: "muted" }, "No example data for this piece yet.")),
    res?.trace?.path ? h("span", { class: "trace", title: res.trace.path }, iconEl("list", 14), `${res.trace.label} → ${res.trace.path.length > 42 ? res.trace.path.slice(0, 40) + "…" : res.trace.path}`) : null);
}

let examples = null;

async function render() {
  if (!examples) {
    root.replaceChildren(h("div", { class: "loading" }, h("span", { class: "spinner" }), "Loading example data…"));
    try { examples = await loadExamples(); } catch (error) { root.replaceChildren(h("p", { class: "error" }, error.message)); return; }
  }
  const ids = pieceIds().filter((id) => state.show === "all" || !(id in MODULES));
  const place = (id) => CATALOG[id] || ["other", "balanced"];
  const topics = [...TOPICS, ["other", "Other"]].filter(([t]) => ids.some((id) => place(id)[0] === t));
  const rows = topics.map(([topic, label]) => h("section", { class: "gal-row" },
    h("h3", { class: "gal-topic" }, label),
    h("div", { class: "gal-cols" }, LEVELS.map((level) => h("div", { class: "gal-col" },
      ids.filter((id) => place(id)[0] === topic && place(id)[1] === level).map((id) => card(id, examples, level)))))));
  root.replaceChildren(
    h("h2", { class: "room-title" }, "TrustRoom pieces"),
    h("p", { class: "muted" }, "General building blocks, sorted by topic and complexity. Apertus picks and arranges them for each customer. The numbers are example data. Nothing here is saved or tracked."),
    h("div", { class: "gal-bar" },
      h("label", {}, "Show", h("select", { onchange: (e) => { state.show = e.target.value; history.replaceState(null, "", `?show=${state.show}`); render(); } },
        [["all", "All pieces"], ["new", "Only the new pieces"]].map(([v, t]) => h("option", { value: v, selected: v === state.show ? true : null }, t)))),
      h("span", { class: "gal-count" }, `${ids.length} pieces · ${topics.length} topics × ${LEVELS.length} complexity levels`)),
    h("div", { class: "gal-head" }, h("span"), LEVELS.map((l) => h("b", {}, l[0].toUpperCase() + l.slice(1)))),
    ...rows);
}

// ?check=1: outline everything that sticks out of its card and list it at the top (for fixing layouts).
function checkOverflow() {
  const found = [];
  document.querySelectorAll(".gal-col > .module").forEach((card) => {
    const box = card.getBoundingClientRect();
    card.querySelectorAll("*").forEach((el) => {
      if (el.closest(".pc-plot, .pc-scroll, .table-wrap")) return; // inside a box that scrolls on purpose
      const r = el.getBoundingClientRect();
      const out = r.width && (r.right > box.right + 1 || r.left < box.left - 1);
      const clipped = el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflowX === "visible" && el.tagName !== "svg";
      if (out || clipped) { el.style.outline = "2px solid red"; found.push(`${card.className.split(" ")[1].slice(7)}: <${el.tagName.toLowerCase()} class="${el.className.baseVal ?? el.className}"> ${Math.round(r.right - box.right)}px`); }
    });
  });
  const list = h("pre", { id: "overflow-report", class: "small" }, found.length ? found.join("\n") : "no overflow");
  root.prepend(list);
}

render().then(() => { if (params.get("check")) setTimeout(checkOverflow, 300); });
