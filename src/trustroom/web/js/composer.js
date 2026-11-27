// The composed page: when the customer clicks a piece (or an open point), the server fits the matching
// pieces together (app/compose.py) and this file lays them out as one page in one design.
// First the rule-based composition appears at once; when Apertus is connected, its arrangement replaces it
// a moment later. Inside the page every piece can be clicked again, to explore from there.

import { api } from "./api.js";
import "./designs/index.js";
import { THEMES } from "./dream.js";
import "./pieces/index.js";
import { applyDesign, designList, getPiece, pieceIds } from "./puzzle.js";
import { h, icon, iconEl } from "./util.js";

let env = null; // { makeCtx(variant), nav(path), track(kind, extra), standard(), llm() }
let overlay = null;
let trail = []; // the anchors the customer explored, for "Back"
let request = 0; // newer requests win; older answers are dropped
let pending = null; // aborts the requests of a page that was closed or left (a slow Apertus would block the browser's connections)

export function initComposer(options) {
  env = options;
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && overlay) closeComposition(); });
}

/** The anchor an element asks for: data-compose='{"piece": "spending"}' or '{"piece": "actions", "alert": "…"}'. */
export function composeTarget(el) {
  try {
    const target = JSON.parse(el.dataset.compose || "null");
    return target && typeof target.piece === "string" ? { piece: target.piece, alert: typeof target.alert === "string" ? target.alert : null } : null;
  } catch {
    return null;
  }
}

/** The JSON for a data-compose attribute. */
export const composeAttr = (piece, alert = null) => JSON.stringify(alert ? { piece, alert } : { piece });

export function closeComposition() {
  request += 1;
  pending?.abort();
  pending = null;
  overlay?.remove();
  overlay = null;
  trail = [];
  document.body.classList.remove("composing");
}

export async function openComposition(anchor, { back = false } = {}) {
  if (!env || !anchor || !getPiece(anchor.piece)) return;
  const id = ++request;
  pending?.abort();
  pending = new AbortController();
  const signal = pending.signal;
  if (!back) trail.push(anchor);
  ensureOverlay();
  overlay.classList.add("busy");
  if (!back) env.track("compose", { module: anchor.piece });

  const body = { piece: anchor.piece, alert: anchor.alert || null, available: pieceIds(), designs: designList(), standard: env.standard() };
  const wantAi = env.llm();
  let composition;
  try {
    composition = await api.compose({ ...body, ai: false }, { signal });
  } catch (error) {
    if (id === request) showError(error);
    return;
  }
  if (id !== request) return;
  paint(composition, { pending: wantAi, keepScroll: false });
  if (!wantAi) return;
  try {
    const better = await api.compose({ ...body, ai: true }, { signal });
    if (id === request && overlay) paint(better, { pending: false, keepScroll: true });
  } catch {
    if (id === request && overlay) paint(composition, { pending: false, keepScroll: true });
  }
}

function ensureOverlay() {
  if (overlay) return;
  overlay = h("div", { class: "compose-overlay" });
  overlay.addEventListener("click", (e) => {
    if (e.target === overlay) { closeComposition(); return; }
    const el = e.target.closest("[data-compose]");
    if (!el || !overlay.contains(el)) return;
    e.preventDefault();
    openComposition(composeTarget(el));
  });
  overlay.append(h("div", { class: "compose-sheet" }, h("div", { class: "loading" }, h("span", { class: "spinner" }), "Putting it together…")));
  document.body.append(overlay);
  document.body.classList.add("composing");
}

function showError(error) {
  if (!overlay) return;
  overlay.classList.remove("busy");
  overlay.replaceChildren(h("div", { class: "compose-sheet" },
    toolbar(),
    h("p", { class: "loading error" }, `This could not be put together: ${error.message}`)));
}

function toolbar() {
  return h("div", { class: "compose-toolbar" },
    trail.length > 1
      ? h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: goBack }, "← Back")
      : h("span", {}),
    h("button", { class: "icon-btn", type: "button", "aria-label": "Close", title: "Close", html: icon("close", 20), onclick: closeComposition }));
}

function goBack() {
  if (trail.length < 2) return;
  trail.pop();
  openComposition(trail.at(-1), { back: true });
}

function sourceNote(c, pending) {
  if (pending) return h("div", { class: "compose-source" }, h("span", { class: "spinner small" }), "Apertus is arranging this for you…");
  if (c.source === "apertus") return h("div", { class: "compose-source" }, iconEl("sparkle", 14), "Arranged by Apertus. Every figure comes from your data and is checked.");
  return h("div", { class: "compose-source" }, iconEl("shield", 14), "Put together from your data.");
}

function piece(p, index) {
  const render = getPiece(p.id);
  let res;
  try {
    res = render(env.makeCtx(p.variant));
  } catch (error) {
    console.error(p.id, error);
    res = { body: h("p", { class: "muted" }, "This part could not be shown.") };
  }
  const anchor = index === 0;
  const head = p.id === "status" ? null : h("div", { class: "module-head" },
    h("h3", {}, anchor ? p.title : h("button", { class: "compose-link", type: "button", "data-compose": composeAttr(p.id), title: "Explore from here" }, p.title, iconEl("arrow", 14))));
  return h("section", { class: `compose-piece module module-${p.id} ${anchor ? "anchor" : ""}`, "data-module": p.id },
    p.lead ? h("p", { class: "compose-lead" }, p.lead) : null,
    head,
    h("div", { class: "module-body" }, res.body),
    res.trace?.path ? h("button", { class: "trace", type: "button", onclick: () => { env.track("trace", { module: p.id }); env.nav(res.trace.path); } }, iconEl("list", 14), res.trace.label) : null);
}

function paint(c, { pending, keepScroll }) {
  if (!overlay) return;
  const scroll = keepScroll ? overlay.scrollTop : 0;
  const sheet = h("div", { class: "compose-sheet", role: "dialog", "aria-modal": "true", "aria-label": c.title });
  applyDesign(sheet, c.design);
  if (c.theme && THEMES[c.theme]) sheet.style.setProperty("--accent", THEMES[c.theme].accent);
  sheet.append(
    toolbar(),
    h("header", { class: "compose-head" },
      h("div", { class: "eyebrow" }, iconEl("grid", 14), " Put together for you"),
      h("h2", {}, c.title),
      c.intro ? h("p", { class: "compose-intro" }, c.intro) : null,
      c.action?.path ? h("button", { class: "btn btn-primary", type: "button", onclick: () => { env.track("trace", { module: c.anchor }); env.nav(c.action.path); } }, c.action.label, iconEl("arrow", 16)) : null,
      sourceNote(c, pending)),
    h("div", { class: "compose-pieces" }, c.pieces.map((p, i) => piece(p, i))));
  overlay.classList.remove("busy");
  overlay.replaceChildren(sheet);
  overlay.scrollTop = scroll;
}
