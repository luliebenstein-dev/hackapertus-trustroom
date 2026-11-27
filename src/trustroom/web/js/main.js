// Adaptive TrustRoom: the page. Gets the customer from the e-banking, asks a few questions the first
// time, then renders the layout the backend arranged for this customer, and keeps learning.

import { api, setToken } from "./api.js";
import { installTooltip } from "./charts.js";
import { addWidget, connect, isEmbedded, logoutStandalone, navigate, standaloneLogin } from "./host.js";
import { MODULES } from "./modules.js";
import { startOnboarding } from "./onboarding.js";
import { flush, initTracker, observe, track } from "./tracker.js";
import { h, icon, iconEl, toast } from "./util.js";

const root = document.getElementById("app");
const params = new URLSearchParams(location.search);
let context = null;
let room = null; // { profile, layout, facts, suggested, llm }
let narrative = null;
let settingsOpen = false;

const MODE_LABEL = { simple: "Simple", balanced: "Balanced", detailed: "Detailed" };
const MODE_DETAIL = { simple: 0.15, balanced: 0.5, detailed: 0.85 };
const TOPICS = { month: "Getting through the month", cushion: "Building a safety cushion", goal: "Saving for something", spending: "Understanding where my money goes", invest: "My investments", mortgage: "My mortgage and home" };
const TONES = { reassuring: "Calm and simple", factual: "Short and factual", expert: "Precise" };

document.body.classList.add(`frame-${params.get("mode") || "fullpage"}`);
installTooltip();
initTracker((result) => applyLayoutUpdate(result));

connect({
  onContext: (ctx) => {
    document.body.classList.remove("frame-panel", "frame-fullpage");
    document.body.classList.add(`frame-${ctx.mode}`);
    const changed = !context || ctx.access_token !== context.access_token;
    context = ctx;
    if (changed) load();
  },
  onVisible: () => context && load(),
  onStandalone: () => { if (!context) standaloneLogin(root, (ctx) => { context = ctx; load(); }); },
});

function loading(text = "Opening your TrustRoom…") {
  root.replaceChildren(h("div", { class: "loading" }, h("span", { class: "spinner" }), text));
}

async function load() {
  setToken(context.access_token);
  if (!room) loading();
  try {
    room = await api.room();
  } catch (error) {
    root.replaceChildren(h("div", { class: "loading error" }, `Could not load your TrustRoom: ${error.message}`));
    return;
  }
  if (!room.profile.onboarded) {
    startOnboarding(root, room, room.facts.customer.first_name, onboarded);
    return;
  }
  render();
  track("session", { visible: room.layout.modules.map((m) => m.id) });
  loadNarrative();
}

function onboarded(result) {
  room = result;
  narrative = null;
  render();
  if (result.interpretation?.summary) toast(`Understood: ${result.interpretation.summary}`);
  track("session", { visible: room.layout.modules.map((m) => m.id) });
  loadNarrative();
}

async function loadNarrative() {
  try {
    narrative = await api.narrative();
    const card = root.querySelector('[data-module="status"] .module-body');
    if (card) card.replaceChildren(renderModule("status").body);
  } catch { /* the template headline stays */ }
}

function ctxFor() {
  return {
    facts: room.facts, mode: room.layout.mode, tone: room.layout.tone, narrative,
    nav: navigate, track: (kind, extra) => track(kind, extra),
  };
}

function renderModule(id) {
  return MODULES[id](ctxFor());
}

// --- Page --------------------------------------------------------------------------------------

function render() {
  const L = room.layout, f = room.facts;
  document.body.dataset.mode = L.mode;
  const header = h("header", { class: "room-header" },
    h("div", {},
      h("div", { class: "eyebrow" }, iconEl("shield", 14), " Your TrustRoom"),
      h("div", { class: "room-title" }, L.mode === "simple" ? `For ${f.customer.first_name}` : `${f.customer.first_name}'s finances · ${MODE_LABEL[L.mode]} view`)),
    h("div", { class: "header-actions" },
      h("div", { class: "seg", role: "group", "aria-label": "Level of detail" }, Object.keys(MODE_LABEL).map((m) =>
        h("button", { class: m === L.mode ? "on" : "", title: `${MODE_LABEL[m]} view`, onclick: () => setDetail(m) }, MODE_LABEL[m]))),
      h("button", { class: "icon-btn", title: "Personalise", "aria-label": "Personalise", onclick: toggleSettings, html: icon("gear", 20) })));

  const suggestions = h("div", { id: "suggestions" }, renderSuggestions(L.suggestions));
  const grid = h("main", { class: `grid mode-${L.mode}` }, L.modules.map(card));
  const more = renderMore(L);
  const foot = h("footer", { class: "room-foot muted small" },
    iconEl("shield", 14),
    ` All figures are calculated from your ${f.booking_count.toLocaleString("de-CH")} bookings and accounts, as of ${f.today}. Your TrustRoom profile stays inside the bank and is only used to arrange this page.`,
    !isEmbedded ? h("button", { class: "link", onclick: logoutStandalone }, " Switch customer") : null);

  root.replaceChildren(h("div", { class: "room" }, header, suggestions, grid, more, foot), settingsOpen ? renderSettings() : "");
  observe([...grid.querySelectorAll("[data-module]")]);
}

function card(m) {
  let res;
  try {
    res = renderModule(m.id);
  } catch (error) {
    console.error(m.id, error);
    res = { body: h("p", { class: "muted" }, "This part could not be shown.") };
  }
  const hasMenu = m.id !== "status";
  const el = h("section", { class: `module module-${m.id} ${m.wide ? "wide" : ""}`, "data-module": m.id },
    m.id !== "status" ? h("div", { class: "module-head" },
      h("div", {}, h("h3", {}, m.title),
        m.reason ? h("div", { class: `reason ${m.reason.startsWith("Moved up") || m.reason.includes("often") ? "learned" : ""}` },
          m.reason.includes("often") ? iconEl("sparkle", 12) : null, m.reason) : null),
      hasMenu ? h("div", { class: "module-tools" },
        res.widget ? h("button", { class: "icon-btn small", title: "Add to my e-banking dashboard", "aria-label": "Add to dashboard", html: icon("pin", 16), onclick: () => pin(m, res) }) : null,
        h("button", { class: "icon-btn small", title: "Hide this", "aria-label": "Hide", html: icon("hide", 16), onclick: () => hide(m) })) : null) : null,
    h("div", { class: "module-body" }, res.body),
    res.trace?.path ? h("button", { class: "trace", onclick: () => { track("trace", { module: m.id }); navigate(res.trace.path); } }, iconEl("list", 14), res.trace.label) : null);
  return el;
}

function renderSuggestions(list) {
  return (list || []).map((s) =>
    h("div", { class: "suggestion" },
      h("span", { class: "sugg-icon", html: icon("sparkle", 18) }),
      h("div", { class: "sugg-text" }, h("div", { class: "eyebrow" }, "Your TrustRoom noticed"), s.text),
      h("div", { class: "sugg-actions" },
        h("button", { class: "btn btn-primary btn-small", onclick: () => decide(s, true) }, s.accept),
        h("button", { class: "btn btn-ghost btn-small", onclick: () => decide(s, false) }, s.decline))));
}

function renderMore(L) {
  const extra = [...L.more, ...L.unavailable];
  if (!extra.length) return null;
  return h("section", { class: "more-for-you" },
    h("h3", {}, L.mode === "simple" ? "Want to see more?" : "More for you"),
    h("div", { class: "chips" }, extra.map((m) => h("button", { class: "chip", onclick: () => addModule(m) }, iconEl("plus", 14), m.title))));
}

// --- Actions -------------------------------------------------------------------------------------

async function refreshLayout(promise, message) {
  try {
    const result = await promise;
    room = { ...room, ...result, facts: result.facts || room.facts };
    render();
    if (message) toast(message);
  } catch (error) {
    toast(`That didn't work: ${error.message}`);
  }
}

function applyLayoutUpdate(result) {
  if (!result?.layout || !room) return;
  // Only the suggestions update live; the order changes the next time the TrustRoom opens,
  // so nothing jumps around while the customer is reading.
  room.layout.suggestions = result.layout.suggestions;
  room.profile = result.profile;
  const box = document.getElementById("suggestions");
  if (box) box.replaceChildren(...renderSuggestions(result.layout.suggestions));
  if (settingsOpen) document.querySelector(".settings")?.replaceWith(renderSettings());
}

function setDetail(mode) {
  if (mode === room.layout.mode) return;
  refreshLayout(api.patch({ detail: MODE_DETAIL[mode] }), `${MODE_LABEL[mode]} view`);
}

async function decide(s, accept) {
  await flush();
  refreshLayout(api.decide(s.id, accept), accept ? "Done. You can change it back in the settings." : "Okay, I won't ask again.");
}

function hide(m) {
  track("hide", { module: m.id });
  flush().then(() => refreshLayout(api.room(), `“${m.title}” hidden. Bring it back in the settings.`));
}

function addModule(m) {
  refreshLayout(api.patch({ add: m.id }), `“${m.title}” added`);
}

async function pin(m, res) {
  try {
    await addWidget(context, res.widget());
    track("pin", { module: m.id });
    toast(`“${m.title}” is now on your dashboard`);
  } catch (error) {
    toast(`Could not add it: ${error.message}`);
  }
}

function toggleSettings() {
  settingsOpen = !settingsOpen;
  render();
}

// --- Settings: everything the TrustRoom decided is visible and can be changed ---------------------

function renderSettings() {
  const p = room.profile, L = room.layout;
  const section = (title, ...content) => h("section", {}, h("h4", {}, title), ...content);
  return h("aside", { class: "settings", role: "dialog", "aria-label": "Personalise" },
    h("div", { class: "settings-head" }, h("h3", {}, "Personalise your TrustRoom"), h("button", { class: "icon-btn", "aria-label": "Close", html: icon("close", 20), onclick: toggleSettings })),
    section("Level of detail",
      h("div", { class: "seg wide-seg" }, Object.keys(MODE_LABEL).map((m) => h("button", { class: m === L.mode ? "on" : "", onclick: () => setDetail(m) }, MODE_LABEL[m])))),
    section("Tone",
      h("div", { class: "seg wide-seg" }, Object.entries(TONES).map(([id, label]) =>
        h("button", { class: id === p.tone ? "on" : "", onclick: () => { narrative = null; refreshLayout(api.patch({ tone: id })).then(loadNarrative); } }, label)))),
    section("Topics that come first",
      h("div", { class: "chips" }, Object.entries(TOPICS).map(([id, label]) =>
        h("button", { class: `chip ${p.focus.includes(id) ? "on" : ""}`, onclick: () => refreshLayout(api.patch({ focus: p.focus.includes(id) ? p.focus.filter((x) => x !== id) : [...p.focus, id] })) },
          p.focus.includes(id) ? iconEl("check", 14) : null, label)))),
    L.hidden.length ? section("Hidden",
      h("div", { class: "chips" }, L.hidden.map((m) => h("button", { class: "chip", onclick: () => { track("unhide", { module: m.id }); flush().then(() => refreshLayout(api.room())); } }, iconEl("plus", 14), m.title)))) : null,
    section("What your TrustRoom learned",
      p.log.length ? h("ul", { class: "log" }, p.log.slice(0, 8).map((e) => h("li", {}, h("span", { class: `log-kind ${e.kind}` }, e.kind === "learned" ? "learned" : "you"), e.text))) : h("p", { class: "muted small" }, "Nothing yet."),
      p.note ? h("p", { class: "muted small" }, `From your note: ${p.note}`) : null,
      h("p", { class: "muted small" }, "Modules you use often move up. Bigger changes are always suggested first, never made silently.")),
    section("Start over",
      h("div", { class: "row-buttons" },
        h("button", { class: "btn btn-ghost", onclick: () => { settingsOpen = false; startOnboarding(root, room, room.facts.customer.first_name, onboarded); } }, "Answer the questions again"),
        h("button", { class: "btn btn-ghost", onclick: () => refreshLayout(api.reset("learning"), "Forgot what I learned from your usage") }, "Forget my usage"))));
}
