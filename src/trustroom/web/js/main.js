// Adaptive TrustRoom: the page. Gets the customer from the e-banking, asks a few questions the first
// time, then shows the view the backend arranged for this customer, plus Chat and Memory tabs.
// There is no manual simple/balanced/detailed switch: the view is personal. "Standard view" shows the
// same default view every customer would get, as a fallback if the personalisation got it wrong.
// Layout: a slim status bar, then one section at a time (Overview, the goal, Spending, Wealth), each
// packed on a 12-column grid without gaps, so there is little to scroll.

import { api, setToken } from "./api.js";
import { installTooltip } from "./charts.js";
import { renderChat, resetChat } from "./chat.js";
import { dreamMini, THEMES } from "./dream.js";
import { closeComposition, composeAttr, composeTarget, initComposer, openComposition } from "./composer.js";
import { addWidget, connect, isEmbedded, logoutStandalone, navigate, standaloneLogin } from "./host.js";
import { renderMemory } from "./memory.js";
import { MODULES } from "./modules.js";
import { startOnboarding } from "./onboarding.js";
import { renderSimple } from "./simple.js";
import { flush, initTracker, observe, track } from "./tracker.js";
import { chf, h, icon, iconEl, toast } from "./util.js";

const root = document.getElementById("app");
const params = new URLSearchParams(location.search);
let context = null;
let room = null; // { profile, layout, standard_layout, facts, suggested, chat_suggestions, llm }
let narrative = null;
let settingsOpen = false;
// ?tab=chat|memory and ?section=goal|spending|wealth open a tab or section directly (demos, links).
let tab = ["chat", "memory"].includes(params.get("tab")) ? params.get("tab") : "room"; // "room" | "chat" | "memory"
let section = params.get("section") || "overview";
let standard = false; // showing the standard (non-personal) view
let chatEl = null; // kept across renders so the conversation stays

const TOPICS = { month: "Getting through the month", cushion: "Building a safety cushion", goal: "Saving for something special", spending: "Understanding where my money goes", invest: "My investments", mortgage: "My mortgage and home" };
// Complexity: the one style choice. The wording follows it (simple = calm, balanced = factual, detailed = precise).
const VIEWS = [["calm", "simple", "Simple"], ["overview", "balanced", "Balanced"], ["deep", "detailed", "Detailed"]];
const SIMPLE_BUILT_IN = new Set(["status", "actions", "money_left", "upcoming", "support"]); // part of the simple page itself

document.body.classList.add(`frame-${params.get("mode") || "fullpage"}`);
installTooltip();
initTracker((result) => applyLayoutUpdate(result));
initComposer({
  makeCtx: (variant) => ({ ...moduleCtx(), mode: variant }),
  nav: navigate,
  track: (kind, extra) => { if (!standard) track(kind, extra); },
  standard: () => standard,
  llm: () => Boolean(room?.llm),
});
// Any element with data-compose opens the page the pieces make around it (see composer.js).
root.addEventListener("click", (e) => {
  const el = e.target.closest("[data-compose]");
  if (!el || !root.contains(el) || !room) return;
  e.preventDefault();
  openComposition(composeTarget(el));
});

connect({
  onContext: (ctx) => {
    document.body.classList.remove("frame-panel", "frame-fullpage");
    document.body.classList.add(`frame-${ctx.mode}`);
    const changed = !context || ctx.access_token !== context.access_token;
    context = ctx;
    if (changed) {
      closeComposition();
      room = null; narrative = null; chatEl = null; tab = "room"; section = "overview"; standard = false;
      resetChat();
      load();
    }
  },
  onVisible: () => context && load(),
  onStandalone: () => { if (!context) standaloneLogin(root, (ctx) => { context = ctx; load(); }); },
});

async function load() {
  setToken(context.access_token);
  if (!room) root.replaceChildren(h("div", { class: "loading" }, h("span", { class: "spinner" }), "Opening your TrustRoom…"));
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
  standard = false;
  tab = "room";
  section = "overview";
  render();
  if (result.interpretation?.summary) toast(`Understood: ${result.interpretation.summary}`);
  track("session", { visible: room.layout.modules.map((m) => m.id) });
  loadNarrative();
}

async function loadNarrative() {
  try {
    narrative = await api.narrative();
  } catch {
    return; // the page works without it
  }
  root.querySelectorAll(".sv-sentence, .sb-narrative").forEach((el) => { el.textContent = narrative.text; });
}

/** What the modules get. In the standard view: neutral tone, and nothing is learned from usage. */
function moduleCtx() {
  const layout = standard ? room.standard_layout : room.layout;
  return {
    facts: room.facts, mode: layout.mode, tone: standard ? "factual" : room.layout.tone, narrative,
    nav: navigate, track: standard ? () => {} : (kind, extra) => track(kind, extra),
  };
}

/** Fill 12-column rows in order without gaps: later cards move up into free space, the last card of a row stretches. */
function pack(modules) {
  const rest = [...modules];
  const out = [];
  while (rest.length) {
    const row = [rest.shift()];
    let used = row[0].size;
    for (let i = 0; i < rest.length && used < 12;) {
      if (used + rest[i].size <= 12) { used += rest[i].size; row.push(rest.splice(i, 1)[0]); } else i++;
    }
    if (used < 12) row[row.length - 1] = { ...row[row.length - 1], size: row[row.length - 1].size + 12 - used };
    out.push(...row);
  }
  return out;
}

// --- Page --------------------------------------------------------------------------------------

function render() {
  const f = room.facts;
  const layout = standard ? room.standard_layout : room.layout;
  document.body.dataset.mode = tab === "room" ? layout.mode : tab;

  const tabButton = (id, label, ic) => h("button", { class: `tab ${tab === id ? "on" : ""}`, role: "tab", "aria-selected": tab === id ? "true" : "false",
    onclick: () => { if (tab !== id) { tab = id; settingsOpen = false; render(); } } }, iconEl(ic, 16), h("span", { class: "label" }, label));
  const header = h("header", { class: "room-header" },
    h("div", { class: "room-id" },
      h("div", { class: "eyebrow" }, iconEl("shield", 14), " Your TrustRoom"),
      h("div", { class: "room-title" }, tab === "chat" ? "Chat" : tab === "memory" ? "Memory" : standard ? "Standard view" : `For ${f.customer.first_name}`)),
    h("div", { class: "header-actions" },
      h("div", { class: "tabs", role: "tablist" }, tabButton("room", "My TrustRoom", "grid"), tabButton("chat", "Chat", "chat"), tabButton("memory", "Memory", "memory")),
      tab === "room" ? h("button", { class: `std-toggle ${standard ? "on" : ""}`, title: standard ? "Back to my personal view" : "Show the standard view (the same for every customer)",
        onclick: () => { standard = !standard; settingsOpen = false; section = "overview"; render(); window.scrollTo(0, 0); } },
        iconEl(standard ? "sparkle" : "grid", 16), h("span", { class: "label" }, standard ? "My view" : "Standard view")) : null,
      h("button", { class: "icon-btn", title: "Personalise", "aria-label": "Personalise", onclick: toggleSettings, html: icon("gear", 20) })));

  let content;
  if (tab === "chat") {
    chatEl ||= renderChat({
      firstName: f.customer.first_name, suggestions: room.chat_suggestions || [], llm: room.llm,
      nav: navigate, track: (kind, extra) => track(kind, extra),
    });
    content = [h("div", { class: "view-chat" }, chatEl)];
  } else if (tab === "memory") {
    content = [h("div", { class: "view-memory" }, renderMemory({ nav: navigate, llm: room.llm }))];
  } else if (!standard && layout.mode === "simple") {
    const extra = layout.modules.filter((m) => !SIMPLE_BUILT_IN.has(m.id));
    content = [
      h("div", { id: "suggestions" }, renderSuggestions(layout.suggestions)),
      renderSimple({ ...moduleCtx(), showSupport: layout.modules.some((m) => m.id === "support") }),
      extra.length ? h("main", { class: "grid12 simple-extra" }, extra.map((m) => card({ ...m, size: 12 }, { personal: true }))) : null,
      renderMore(layout),
    ];
  } else {
    content = sectionedRoom(layout);
  }

  const foot = tab !== "room" ? null : h("footer", { class: "room-foot muted small" },
    iconEl("shield", 14),
    ` Calculated from your ${f.booking_count.toLocaleString("de-CH")} bookings and accounts, as of ${f.today}. Your TrustRoom profile stays inside the bank.`,
    !isEmbedded ? h("button", { class: "link", onclick: logoutStandalone }, " Switch customer") : null);

  root.replaceChildren(h("div", { class: `room room-${tab}` }, header, ...content.filter(Boolean), foot), settingsOpen ? renderSettings() : "");
  if (tab === "room" && !standard) observe([...root.querySelectorAll(".room [data-module]")]);
  else observe([]);
}

function sectionedRoom(layout) {
  const personal = !standard;
  const sections = layout.sections || [{ id: "overview", label: "Overview" }];
  if (!sections.some((s) => s.id === section)) section = "overview";
  const status = MODULES.status(moduleCtx()).body;
  const nav = sections.length > 1 ? h("nav", { class: "sections", "aria-label": "Sections" }, sections.map((s) =>
    h("button", { class: `section-tab ${s.id === section ? "on" : ""} ${s.id === "goal" ? "goal-tab" : ""}`, type: "button",
      onclick: () => { section = s.id; if (personal) track("toggle", { module: s.id === "goal" ? "dream" : "status" }); render(); } },
      s.id === "goal" && room.facts.dream ? h("span", { class: "section-art", html: (THEMES[room.facts.dream.kind] || THEMES.other).art }) : null,
      s.label))) : null;
  const mods = layout.modules.filter((m) => m.section === section);
  const mini = section === "overview" && room.facts.dream && sections.some((s) => s.id === "goal")
    ? dreamMini(room.facts.dream, () => { section = "goal"; if (personal) track("expand", { module: "dream" }); render(); })
    : null;
  return [
    personal ? h("div", { id: "suggestions" }, renderSuggestions(layout.suggestions)) : h("div", { class: "std-banner" }, iconEl("info", 16),
      h("span", {}, " The standard view, the same for every customer. Your personal view is unchanged. "),
      h("button", { class: "link", onclick: () => { standard = false; section = "overview"; render(); } }, "Back to my view")),
    h("div", { "data-module": "status" }, status),
    nav,
    mini,
    h("main", { class: `grid12 mode-${layout.mode}` }, pack(mods).map((m) => card(m, { personal }))),
    section === "overview" && personal ? renderMore(layout) : null,
  ];
}

function card(m, { personal }) {
  let res;
  try {
    res = MODULES[m.id](moduleCtx());
  } catch (error) {
    console.error(m.id, error);
    res = { body: h("p", { class: "muted" }, "This part could not be shown.") };
  }
  const learned = personal && m.reason && m.reason.includes("often");
  return h("section", { class: `module module-${m.id}`, style: { gridColumn: `span ${m.size || 12}` }, "data-module": m.id },
    h("div", { class: "module-head" },
      h("h3", {}, h("button", { class: "compose-link", type: "button", "data-compose": composeAttr(m.id), title: "See how this fits together" }, m.title, iconEl("arrow", 14))),
      personal && m.reason ? h("span", { class: `reason ${learned ? "learned" : ""}`, title: m.reason }, learned ? iconEl("sparkle", 12) : null, m.reason) : h("span", { class: "reason" }),
      h("div", { class: "module-tools" },
        res.widget ? h("button", { class: "icon-btn small", title: "Add to my e-banking dashboard", "aria-label": "Add to dashboard", html: icon("pin", 15), onclick: () => pin(m, res) }) : null,
        personal ? h("button", { class: "icon-btn small", title: "Hide this", "aria-label": "Hide", html: icon("hide", 15), onclick: () => hide(m) }) : null)),
    h("div", { class: "module-body" }, res.body),
    res.trace?.path ? h("button", { class: "trace", onclick: () => { if (personal) track("trace", { module: m.id }); navigate(res.trace.path); } }, iconEl("list", 14), res.trace.label) : null);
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
  const extra = [...L.more, ...L.unavailable].filter((m) => !(L.mode === "simple" && SIMPLE_BUILT_IN.has(m.id)));
  if (!extra.length) return null;
  return h("section", { class: "more-for-you" },
    h("span", { class: "muted small" }, L.mode === "simple" ? "Want to see more?" : "Add to your TrustRoom:"),
    extra.map((m) => h("button", { class: "chip small-chip", onclick: () => addModule(m) }, iconEl("plus", 13), m.title)));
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
    if (!standard) track("pin", { module: m.id });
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

function goalEditor() {
  const accounts = room.facts.accounts.filter((a) => a.type !== "pillar3a");
  const current = room.profile.goal;
  const g = current ? { ...current, target_date: current.target_date || "" } : { kind: "car", name: "", target: "", target_date: "", account_id: "" };
  const field = (label, input) => h("label", { class: "field" }, h("span", {}, label), input);
  const kinds = h("div", { class: "goal-kinds" }, Object.entries({ car: "A car", trip: "A trip", home: "A home", other: "Other" }).map(([id, label]) => {
    const b = h("button", { class: `goal-kind ${g.kind === id ? "on" : ""}`, style: { "--accent": THEMES[id].accent }, type: "button" },
      h("span", { class: `goal-kind-art kind-${id}`, html: THEMES[id].art }), label);
    b.addEventListener("click", () => { g.kind = id; kinds.querySelectorAll(".goal-kind").forEach((x) => x.classList.toggle("on", x === b)); });
    return b;
  }));
  const name = h("input", { type: "text", value: g.name, maxlength: 60, placeholder: "e.g. Sports car", oninput: (e) => { g.name = e.target.value; } });
  const target = h("input", { type: "number", min: 1, step: 100, value: g.target, placeholder: "e.g. 40000", oninput: (e) => { g.target = e.target.value; } });
  const date = h("input", { type: "month", value: g.target_date, oninput: (e) => { g.target_date = e.target.value; } });
  const account = h("select", { onchange: (e) => { g.account_id = e.target.value; } },
    h("option", { value: "" }, "Nowhere yet, start from zero"),
    accounts.map((a) => h("option", { value: a.account_id, selected: a.account_id === g.account_id ? true : null }, `${a.name} (${chf(a.balance, { round: true })})`)));
  const save = () => {
    if (!g.name.trim() || !(Number(g.target) > 0)) { toast("Please enter a name and an amount."); return; }
    refreshLayout(api.patch({ goal: { ...g, target: Number(g.target), target_date: g.target_date || null, account_id: g.account_id || null } }), "Goal saved");
  };
  return h("div", { class: "goal-editor" }, kinds,
    h("div", { class: "goal-form" }, field("Name", name), field("Amount (CHF)", target), field("By when? (optional)", date), field("Saved on", account)),
    h("div", { class: "row-buttons" },
      h("button", { class: "btn btn-primary btn-small", onclick: save }, current ? "Save goal" : "Set goal"),
      current ? h("button", { class: "btn btn-ghost btn-small", onclick: () => refreshLayout(api.patch({ remove_goal: true }), "Goal removed") }, "Remove goal") : null));
}

function renderSettings() {
  const p = room.profile, L = room.layout;
  const section_ = (title, ...content) => h("section", {}, h("h4", {}, title), ...content);
  return h("aside", { class: "settings", role: "dialog", "aria-label": "Personalise" },
    h("div", { class: "settings-head" }, h("h3", {}, "Personalise your TrustRoom"), h("button", { class: "icon-btn", "aria-label": "Close", html: icon("close", 20), onclick: toggleSettings })),
    section_("Complexity",
      h("div", { class: "seg wide-seg" }, VIEWS.map(([id, mode, label]) =>
        h("button", { class: mode === L.mode ? "on" : "", "aria-pressed": mode === L.mode ? "true" : "false", onclick: () => { narrative = null; refreshLayout(api.patch({ view: id })).then(loadNarrative); } }, label))),
      h("p", { class: "muted small" }, "Simple: calm and short. Balanced: key numbers. Detailed: all charts and finance terms.")),
    section_("Topics that come first",
      h("div", { class: "chips" }, Object.entries(TOPICS).map(([id, label]) =>
        h("button", { class: `chip ${p.focus.includes(id) ? "on" : ""}`, onclick: () => refreshLayout(api.patch({ focus: p.focus.includes(id) ? p.focus.filter((x) => x !== id) : [...p.focus, id] })) },
          p.focus.includes(id) ? iconEl("check", 14) : null, label)))),
    section_(p.goal ? `Your goal: ${p.goal.name}` : "Something you're saving for?", goalEditor()),
    L.hidden.length ? section_("Hidden",
      h("div", { class: "chips" }, L.hidden.map((m) => h("button", { class: "chip", onclick: () => { track("unhide", { module: m.id }); flush().then(() => refreshLayout(api.room())); } }, iconEl("plus", 14), m.title)))) : null,
    section_("What your TrustRoom changed",
      p.log.length ? h("ul", { class: "log" }, p.log.slice(0, 8).map((e) => h("li", {}, h("span", { class: `log-kind ${e.kind}` }, e.kind === "learned" ? "learned" : "you"), e.text))) : h("p", { class: "muted small" }, "Nothing yet."),
      h("p", { class: "muted small" }, "Things you use often move up. Bigger changes are always suggested first. Everything it remembers about you is in the Memory tab.")),
    section_("Start over",
      h("div", { class: "row-buttons" },
        h("button", { class: "btn btn-ghost", onclick: () => { settingsOpen = false; standard = false; tab = "room"; startOnboarding(root, room, room.facts.customer.first_name, onboarded); } }, "Answer the questions again"),
        h("button", { class: "btn btn-ghost", onclick: () => refreshLayout(api.reset("learning"), "Forgot what I learned from your usage") }, "Forget my usage"))));
}
