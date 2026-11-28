// Adaptive TrustRoom: the page. Gets the customer from the e-banking, asks a few questions the first
// time, then shows the view the backend arranged for this customer, plus Chat and Memory tabs.
// There is no manual simple/balanced/detailed switch: the view is personal. "Standard view" shows the
// same default view every customer would get, as a fallback if the personalisation got it wrong.
// Layout: a slim status bar, then one section at a time (Overview, the goal, Spending, Wealth), each
// packed on a 12-column grid without gaps, so there is little to scroll.

import { api, setToken } from "./api.js";
import { installTooltip } from "./charts.js";
import { renderCalm } from "./calm.js";
import { renderChat, resetChat } from "./chat.js";
import { dreamHero, THEMES } from "./dream.js";
import { goalLook } from "./goalart.js";
import { closeComposition, composeAttr, composeTarget, initComposer, openComposition } from "./composer.js";
import { addWidget, connect, isEmbedded, logoutStandalone, navigate, standaloneLogin } from "./host.js";
import { animateIn, countUp, nameMorphs, transition } from "./motion.js";
import { analystSections, renderAnalyst } from "./analyst.js";
import { homeSections, isHomeowner, renderBuiltTab, renderHome } from "./homeowner.js";
import { builderToast, builtBar, offerBar, openBarOnce, renderBuilder, restartSurvey, startBuilding, stopBuilding } from "./builder.js";
import { renderDocuments } from "./documents.js";
import { renderMemory } from "./memory.js";
import { renderPay, resetPay } from "./pay.js";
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
let settingsOpen = params.get("settings") === "1";
// ?tab=chat|memory and ?section=goal|spending|wealth open a tab or section directly (demos, links).
let tab = ["chat", "pay", "memory"].includes(params.get("tab")) ? params.get("tab") : "room"; // "room" | "chat" | "pay" | "memory"
let section = params.get("section") || "overview";
let standard = false; // showing the standard (non-personal) view
let chatEl = null; // kept across renders so the conversation stays
let payEl = null; // the Pay tab, kept like the chat so a half-filled transfer stays
// Calm mode (the panic button): a quiet page and gentler chat answers, until the customer leaves it.
let calm = (() => { try { return sessionStorage.getItem("tr-calm") === "1"; } catch { return false; } })() || params.get("calm") === "1";
let calmNarrative = null;

const TOPICS = { month: "Getting through the month", cushion: "Building a safety cushion", goal: "Saving for something special", spending: "Understanding where my money goes", invest: "My investments", mortgage: "My mortgage and home" };
// No separate tone setting: the wording follows the answers about knowledge and losses (app/profile.py, tone_of).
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
      room = null; narrative = null; chatEl = null; payEl = null; tab = "room"; section = "overview"; standard = false;
      resetChat();
      resetPay();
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
  if (calm) loadCalmNarrative();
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
  if (calm) loadCalmNarrative();
}

async function loadNarrative() {
  try {
    narrative = await api.narrative();
  } catch {
    return; // the page works without it
  }
  root.querySelectorAll(".sv-sentence, .sb-narrative").forEach((el) => { el.textContent = narrative.text; });
}

async function loadCalmNarrative() {
  try {
    calmNarrative = await api.narrative(true);
  } catch {
    calmNarrative = { text: "You're doing what you can, and that is enough. Let's look at just one thing." };
  }
  root.querySelectorAll(".calm-sentence").forEach((el) => { el.textContent = calmNarrative.text; });
}

function setCalm(on) {
  calm = on;
  try { sessionStorage.setItem("tr-calm", on ? "1" : "0"); } catch { /* private mode */ }
  track("calm", { on });
  if (on) {
    tab = "room";
    settingsOpen = false;
    if (!calmNarrative) loadCalmNarrative();
  }
  render();
  window.scrollTo(0, 0);
}

/** What the modules get. In the standard view: neutral tone, and nothing is learned from usage. */
function moduleCtx() {
  const layout = standard ? room.standard_layout : room.layout;
  return {
    facts: room.facts, mode: layout.mode, tone: standard ? "factual" : room.layout.tone, narrative, profile: room.profile,
    desks: !standard && layout.mode === "detailed",  // the analyst's desks: their cockpit tiles show the key figures
    nav: navigate, track: standard ? () => {} : (kind, extra) => track(kind, extra),
    patch: (changes, message) => refreshLayout(api.patch(changes), message),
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

// Every change of what is on screen morphs (see motion.js); a new tab or section also lets charts grow in.
let shown = null;
function render() {
  const key = `${tab}|${section}|${standard}|${calm}|${settingsOpen}`;
  const moved = key.split("|").slice(0, 4).join() !== (shown || "").split("|").slice(0, 4).join();
  if (shown === null) {
    shown = key;
    animateIn();
    document.body.classList.add("first-paint");  // cards rise in one after another, once
    setTimeout(() => document.body.classList.remove("first-paint"), 1800);
    renderNow();
    root.querySelectorAll(".room > *, .grid12 > .module, .sp > *").forEach((el, i) => el.style.setProperty("--i", Math.min(i, 12)));
    nameMorphs(root);
    countUp(root);
    return;
  }
  shown = key;
  if (moved) animateIn();
  transition(renderNow);
}

function renderNow() {
  const f = room.facts;
  const layout = standard ? room.standard_layout : room.layout;
  // Apertus' room has its own width and density (the survey asked how much to show), whatever the view's mode
  document.body.dataset.mode = tab === "room" ? (calm ? "calm" : apertusHome() ? "built" : layout.mode) : tab;
  document.body.classList.toggle("calm", calm);
  document.body.classList.toggle("large-text", Boolean(room.profile.ui?.large_text));

  // The header: who it is for on the left; three quiet tools of one kind on the right.
  const tool = (cls, label, ic, onclick, extra = {}) => h("button", { class: `util-btn ${cls}`, type: "button", onclick, ...extra },
    iconEl(ic, 16), label ? h("span", { class: "label" }, label) : null);
  const header = h("header", { class: "room-header", "data-vt": "room-header" },
    h("div", { class: "room-id" },
      h("div", { class: "eyebrow" }, iconEl("shield", 13), "Private, inside your bank"),
      h("h1", { class: "room-title" }, standard && tab === "room" ? "Standard view" : `${f.customer.first_name}'s TrustRoom`)),
    h("div", { class: "header-actions" },
      tool(`calm-btn ${calm ? "on" : ""}`, calm ? "Leave calm view" : "Calm view", "heart", () => setCalm(!calm),
        { "aria-pressed": calm ? "true" : "false", title: calm ? "Back to the full TrustRoom" : "A quiet page with only what matters now" }),
      !calm ? tool(`std-toggle ${standard ? "on" : ""}`, standard ? "My view" : "Standard view", standard ? "user" : "grid",
        () => { standard = !standard; tab = "room"; settingsOpen = false; section = "overview"; render(); window.scrollTo(0, 0); },
        { "aria-pressed": standard ? "true" : "false", title: standard ? "Back to my personal view" : "Show the standard view (the same for every customer)" }) : null,
      tool("icon-only", null, "gear", toggleSettings, { title: "Personalise", "aria-label": "Personalise" })));
  // Inside the e-banking the page already says "TrustRoom": no second title row; the three tools join the tab row.
  const navTools = isEmbedded ? [
    h("span", { class: "nav-divider", "aria-hidden": "true" }),
    navTool(calm ? "Leave calm view" : "Calm view", "heart", () => setCalm(!calm), calm),
    !calm ? navTool(standard ? "My view" : "Standard view", standard ? "user" : "grid",
      () => { standard = !standard; tab = "room"; settingsOpen = false; section = "overview"; render(); window.scrollTo(0, 0); }, standard) : null,
    navTool("Personalise", "gear", toggleSettings, settingsOpen, true),
  ] : null;

  let content;
  if (tab === "room" && calm) {
    content = [renderCalm({
      facts: f, narrative: calmNarrative, nav: navigate, track: (kind, extra) => track(kind, extra),
      onExit: () => setCalm(false),
      onCalmer: () => { setCalm(false); refreshLayout(api.patch({ feedback: "less" }), "Okay, your TrustRoom stays calmer"); },
      openChat: () => { tab = "chat"; render(); },
    })];
  } else if (tab === "chat") {
    chatEl ||= renderChat({
      firstName: f.customer.first_name, suggestions: room.chat_suggestions || [], llm: room.llm,
      storeKey: `tr-chat-${f.customer.id}`,
      nav: navigate, track: (kind, extra) => track(kind, extra),
      calm: () => calm, openMemory: () => { tab = "memory"; render(); }, onSent: afterTransfer,
      initial: params.get("ask") || null,
      // A new goal replaces the old one: its picture follows the new goal (js/goalart.js), the account stays.
      onGoal: (goal) => api.patch({ goal: { ...goal, account_id: room.profile.goal?.account_id || goal.account_id, target_date: null } })
        .then((r) => { room = { ...room, ...r, facts: r.facts || room.facts }; render(); toast(`Goal saved: ${goal.name}`); }),
      // The goal changed in the chat: the room follows at once. Not "fresh" (that asks the bank for every booking again
      // and took ~5 s, so the old goal stayed in the tab and it looked as if the chat hadn't understood).
      onRoomChanged: () => api.room().then((r) => { room = r; narrative = null; render(); loadNarrative(); }).catch(() => {}),
      onDocument: (doc) => { room = { ...room, documents: [...(room.documents || []), doc] }; },
      // A widget asked for in the chat: previewed with the module's own body, pinned to the e-banking dashboard on a click.
      widgetPreview: (spec) => {
        const res = MODULES[spec.module]?.({ ...moduleCtx(), days: spec.days });
        return res?.widget ? { title: res.widget().title, body: res.body } : null;
      },
      pinChart: async (widget) => {
        await addWidget(context, widget);
        if (!standard) track("pin", { module: "cashflow" });
      },
      pinWidget: async (spec) => {
        const res = MODULES[spec.module]({ ...moduleCtx(), days: spec.days });
        await addWidget(context, res.widget());
        if (!standard) track("pin", { module: spec.module });
      },
    });
    content = [h("div", { class: "view-chat", "data-vt": "view" }, chatEl)];
  } else if (tab === "pay") {
    payEl ||= renderPay({ nav: navigate, onSent: afterTransfer });
    content = [h("div", { class: "view-pay", "data-vt": "view" }, payEl)];
  } else if (tab === "memory") {
    content = [h("div", { class: "view-memory", "data-vt": "view" }, renderDocuments(), renderMemory({ nav: navigate, llm: room.llm }))];
  } else if (!standard && layout.mode === "simple" && !apertusHome()) {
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

  const surveying = tab === "room" && section === "build";  // the survey or the wait: nothing to rate yet
  const feedbackBar = tab === "room" && !standard && !surveying ? renderFeedback() : null;
  const foot = tab !== "room" || surveying ? null : h("footer", { class: "room-foot muted small" },
    iconEl("shield", 14),
    ` Calculated from your ${f.booking_count.toLocaleString("de-CH")} bookings and accounts, as of ${f.today}. Your TrustRoom profile stays inside the bank.`,
    !isEmbedded ? h("button", { class: "link", onclick: logoutStandalone }, " Switch customer") : null);

  const nav = calm && tab === "room" ? (isEmbedded ? h("nav", { class: "room-nav calm-nav" }, h("div", { class: "nav-group nav-tools" }, navTools)) : null) : renderNav(layout, navTools);
  root.replaceChildren(h("div", { class: `room room-${tab}${isEmbedded ? " embedded" : ""}` }, isEmbedded ? null : header, nav, ...content.filter(Boolean), feedbackBar, foot),
    settingsOpen ? renderSettings() : "");
  fitNav(root.querySelector(".room-nav"));
  if (tab === "room" && !standard) observe([...root.querySelectorAll(".room [data-module]")]);
  else observe([]);
}

/** The tab row never cuts a tab off ("Men…" for Memory): if it doesn't fit, the tools (Chat, Pay, Memory) show only
 *  their icons (their name on hover), then everything gets tighter. Measured, so it works embedded and full screen. */
let navObserver = null;
function fitNav(nav) {
  if (!nav) return;
  const fit = () => {
    nav.classList.remove("tight", "tighter");
    if (nav.scrollWidth > nav.clientWidth + 1) nav.classList.add("tight");
    if (nav.scrollWidth > nav.clientWidth + 1) nav.classList.add("tighter");
  };
  fit();
  navObserver?.disconnect();
  navObserver = new ResizeObserver(fit);
  navObserver.observe(nav);
}

const SECTION_ICON = { overview: "home", today: "sun", spending: "receipt", wealth: "trend", month: "calendar", pension: "shield" };

/** One navigation row: the sections of the room on the left, the two tools (Chat, Memory) on the right. */
/** A tool in the tab row (embedded): like a tab, but it toggles something instead of opening a page. */
function navTool(label, ic, onclick, on = false, iconOnly = false) {
  return h("button", { class: `nav-tab nav-util${on ? " on-util" : ""}${iconOnly ? " icon-only" : ""}`, type: "button", onclick,
    "aria-pressed": on ? "true" : "false", "aria-label": label, title: label },
    iconEl(ic, 15), iconOnly ? null : h("span", { class: "nav-label" }, label));
}

function renderNav(layout, tools = null) {
  const personal = !standard;
  const simple = !standard && layout.mode === "simple" && !apertusHome();
  const analyst = personal && layout.mode === "detailed";  // the analyst's desks (analyst.js)
  const home = personal && !simple && isHomeowner(room.facts);  // the homeowner's desks (homeowner.js)
  const sections = simple ? [{ id: "overview", label: "Today" }] : home ? homeNav() : analyst ? analystSections(room.facts)
    : (layout.sections?.length ? layout.sections : [{ id: "overview", label: "Overview" }]);
  const item = (label, on, onclick, lead) => h("button", { class: `nav-tab ${on ? "on" : ""}`, type: "button", "aria-current": on ? "page" : null,
    "aria-label": label, title: label, onclick }, lead, h("span", { class: "nav-label" }, label),
    on ? h("span", { class: "nav-ink", "data-vt": "nav-ink", "aria-hidden": "true" }) : null);  // the underline glides to the new tab
  const lead = (id) => id === "goal" ? goalArt : SECTION_ICON[id] ? iconEl(SECTION_ICON[id], 15) : null;
  const goalArt = room.facts.dream ? h("span", { class: "nav-art", html: goalLook(room.facts.dream).art }) : null;
  return h("nav", { class: `room-nav${simple ? " one-row" : ""}`, "aria-label": "Your TrustRoom", "data-vt": "room-nav" },  // simple: one page, so one row of four, not a lone tab
    h("div", { class: "nav-group" }, sections.map((s) => item(s.label, tab === "room" && section === s.id, () => {
      tab = "room"; section = s.id; settingsOpen = false;
      if (personal) track("toggle", { module: s.id === "goal" ? "dream" : "status" });
      render(); window.scrollTo(0, 0);
    }, s.icon ? iconEl(s.icon, 15) : lead(simple ? "today" : s.id)))),
    h("div", { class: "nav-group nav-tools" },
      item("Chat", tab === "chat", () => openTool("chat"), iconEl("chat", 15)),
      item("Pay", tab === "pay", () => openTool("pay"), iconEl("send", 15)),
      item("Memory", tab === "memory", () => openTool("memory"), iconEl("memory", 15)),
      tools));
}

/** Chat, Pay, Memory: open at the top, never somewhere down the page where the last tab was scrolled to. In the chat
 *  the cursor is in the input at once (in the e-banking's frame, the input used to be below the visible area). */
function openTool(name) {
  if (tab !== name) {
    tab = name;
    settingsOpen = false;
    render();
  }
  window.scrollTo(0, 0);
  if (name === "chat") requestAnimationFrame(() => root.querySelector(".chat-input textarea")?.focus({ preventScroll: true }));
}

function sectionedRoom(layout) {
  const personal = !standard;
  const sections = layout.sections || [{ id: "overview", label: "Overview" }];
  const status = MODULES.status(moduleCtx()).body;
  const deskCtx = {
    facts: room.facts, nav: navigate, documents: room.documents || [],
    card: (id, size) => { const m = layout.modules.find((x) => x.id === id); return m ? card({ ...m, size }, { personal }) : null; },
    go: (id) => { section = id; render(); window.scrollTo(0, 0); },
    rerender: () => render(),
  };
  if (personal && isHomeowner(room.facts)) {
    const built = room.profile.built_room || {};
    // Not built yet: the survey, and Apertus builds the room from it (builder.js, app/builder.py)
    if (!built.plan && !built.skipped) {
      section = "build";
      return [
        room.facts.status === "urgent" ? h("div", { "data-module": "status", "data-vt": "status" }, status) : null,  // the bank never hides what is urgent
        ...renderBuilder({ rerender: () => render(), build: buildRoom, skip: skipBuilder }),
      ];
    }
    if (built.plan) {
      const tabs = built.plan.tabs;
      let i = tabs.findIndex((t, k) => `t${k}` === section);
      if (i < 0) { i = 0; section = "t0"; }
      const builtCtx = { ...deskCtx,
        hasBlock: (id) => tabs.some((t) => t.blocks.some((b) => b.id === id)),
        // "open the tab that has this block": a click in one block can lead to another (a month in the chart → the month taken apart)
        goBlock: (id) => { const k = tabs.findIndex((t) => t.blocks.some((b) => b.id === id)); if (k < 0) return false; section = `t${k}`; render(); window.scrollTo(0, 0); return true; } };
      return [
        builtBar(built, tabs[i], { onChange: () => restartBuilder(built.answers), onRebuild: () => buildRoom(built.answers) }),
        // no "shall I hide …" suggestions here: the customer just chose this room; changes go through their answers
        h("div", { "data-module": "status", "data-vt": "status" }, status),
        ...renderBuiltTab(tabs[i], builtCtx),
      ];
    }
    if (!homeSections().some((s) => s.id === section)) section = "overview";
    return [
      offerBar(() => restartBuilder(built.answers)),
      h("div", { id: "suggestions" }, renderSuggestions(layout.suggestions)),
      h("div", { "data-module": "status", "data-vt": "status" }, status),
      ...renderHome(section, deskCtx),
    ];
  }
  if (personal && layout.mode === "detailed") {
    if (!analystSections(room.facts).some((s) => s.id === section)) section = "overview";
    return [
      h("div", { id: "suggestions" }, renderSuggestions(layout.suggestions)),
      h("div", { "data-module": "status", "data-vt": "status" }, status),
      ...renderAnalyst(section, deskCtx),
    ];
  }
  if (!sections.some((s) => s.id === section)) section = "overview";
  const mods = layout.modules.filter((m) => m.section === section);
  // A goal the customer named as a topic is the centre of their overview, not a strip above it.
  const hero = section === "overview" && room.facts.dream && sections.some((s) => s.id === "goal")
    ? dreamHero(room.facts.dream, () => { section = "goal"; if (personal) track("expand", { module: "dream" }); render(); window.scrollTo(0, 0); })
    : null;
  return [
    personal ? h("div", { id: "suggestions" }, renderSuggestions(layout.suggestions)) : h("div", { class: "std-banner" }, iconEl("info", 16),
      h("span", {}, " The standard view, the same for every customer. Your personal view is unchanged. "),
      h("button", { class: "link", onclick: () => { standard = false; section = "overview"; render(); } }, "Back to my view")),
    h("div", { "data-module": "status", "data-vt": "status" }, status),
    hero ? ((hero.dataset.vt = "goal"), hero) : null,
    h("main", { class: `grid12 mode-${layout.mode}` }, pack(mods).map((m) => card(m, { personal }))),
    section === "overview" && personal ? renderMore(layout) : null,
  ];
}

// --- Apertus builds the homeowner's room ---------------------------------------------------------------------------

/** The homeowner's room is Apertus' (built, or the survey to build it): it wins over the simple page, which would
 *  otherwise replace it when the view drifts to "simpler" (the survey already asked how much they want to see). */
function apertusHome() {
  if (standard || !isHomeowner(room.facts)) return false;
  const built = room.profile.built_room || {};
  return Boolean(built.plan || !built.skipped);
}

/** The tabs of the homeowner's room: Apertus' tabs once built, the survey before, the ready-made desks if skipped. */
function homeNav() {
  const built = room.profile.built_room || {};
  if (built.plan) return built.plan.tabs.map((t, k) => ({ id: `t${k}`, label: t.label, icon: t.icon }));
  if (!built.skipped) return [{ id: "build", label: "Build my room", icon: "sparkle" }];
  return homeSections();
}

let buildingNow = false;
async function buildRoom(answers) {
  if (buildingNow) return;
  buildingNow = true;
  startBuilding();
  tab = "room";
  room = { ...room, profile: { ...room.profile, built_room: { answers } } };  // the wait is shown in the room's place
  render();
  window.scrollTo(0, 0);
  try {
    const r = await api.builder.build(answers);
    stopBuilding();
    room = { ...room, ...r, facts: r.facts || room.facts };
    section = "t0";
    openBarOnce();
    render();
    builderToast(room.profile.built_room);
  } catch (error) {
    stopBuilding();
    toast(`The room could not be built: ${error.message}`);
    render();
  } finally {
    buildingNow = false;
  }
}

async function restartBuilder(lastAnswers) {
  restartSurvey(lastAnswers);
  const r = await api.builder.restart();
  room = { ...room, ...r, facts: r.facts || room.facts };
  section = "build";
  render();
  window.scrollTo(0, 0);
}

async function skipBuilder() {
  const r = await api.builder.skip();
  room = { ...room, ...r, facts: r.facts || room.facts };
  section = "overview";
  render();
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
  return h("section", { class: `module module-${m.id}`, style: { gridColumn: `span ${m.size || 12}` }, "data-module": m.id, "data-vt": m.id === "dream" ? "goal" : `m-${m.id}` },
    h("div", { class: "module-head" },
      h("h3", {}, h("button", { class: "compose-link", type: "button", "data-compose": composeAttr(m.id), title: "See how this fits together" }, m.title, iconEl("arrow", 14))),
      personal && m.reason ? h("span", { class: `reason ${learned ? "learned" : ""}`, title: m.reason }, learned ? iconEl("sparkle", 12) : null, m.reason) : h("span", { class: "reason" }),
      h("div", { class: "module-tools" },
        res.widget ? h("button", { class: "icon-btn small", title: "Add to my e-banking dashboard", "aria-label": "Add to dashboard", html: icon("pin", 15), onclick: () => pin(m, res) }) : null,
        personal && !m.protected ? h("button", { class: "icon-btn small", title: "Hide this", "aria-label": "Hide", html: icon("hide", 15), onclick: () => hide(m) }) : null)),
    h("div", { class: "module-body" }, res.body),
    res.trace?.path ? h("button", { class: "trace", onclick: () => { if (personal) track("trace", { module: m.id }); navigate(res.trace.path); } }, iconEl("list", 14), res.trace.label) : null);
}

function renderSuggestions(list) {
  return (list || []).slice(0, 1).map((s) =>  // one suggestion at a time; the next comes once this one is answered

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
  if (L.mode === "simple") {  // calm: one link, the choices only when asked for
    return h("details", { class: "more-for-you more-simple" }, h("summary", {}, "Show more on this page"),
      h("div", { class: "more-chips" }, extra.map((m) => h("button", { class: "chip small-chip", onclick: () => addModule(m) }, iconEl("plus", 13), m.title))));
  }
  return h("section", { class: "more-for-you" },
    h("span", { class: "muted small" }, L.mode === "simple" ? "Want to see more?" : "Add to your TrustRoom:"),
    extra.map((m) => h("button", { class: "chip small-chip", onclick: () => addModule(m) }, iconEl("plus", 13), m.title)));
}

// --- Actions -------------------------------------------------------------------------------------

/** A transfer was sent or taken back: balances and upcoming payments changed. Quietly, without re-rendering the tab. */
function afterTransfer() {
  api.room(true).then((r) => { room = { ...room, ...r }; }).catch(() => {});
}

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
  if (s.id === "review" && accept) {
    await api.decide(s.id, true);
    startOnboarding(root, room, room.facts.customer.first_name, onboarded);
    return;
  }
  refreshLayout(api.decide(s.id, accept), accept ? "Done. You can change it back in the settings." : "Okay, I won't ask again for a while.");
}

/** Explicit feedback, the strongest signal: moves the view one step at once (and is logged). */
function renderFeedback() {
  if (room.profile.ui?.view_locked) {
    return h("div", { class: "feedback-bar muted small" }, iconEl("lock", 14), " Your view is locked. ",
      h("button", { class: "link", onclick: () => refreshLayout(api.patch({ view_locked: false }), "View unlocked") }, "Unlock"));
  }
  const send = (direction, message) => refreshLayout(api.patch({ feedback: direction }), message);
  return h("div", { class: "feedback-bar" },
    h("span", { class: "muted small" }, "Is this view right for you?"),
    h("button", { class: "chip small-chip", onclick: () => send("less", "Okay, a calmer view") }, "Too much"),
    h("button", { class: "chip small-chip", onclick: () => toast("Thanks! Nothing changes.") }, "Just right"),
    h("button", { class: "chip small-chip", onclick: () => send("more", "Okay, more detail") }, "Too little"));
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

const SOURCE_LABEL = { stated: "your answer", inferred: "learned", data: "from your data", default: "not set yet" };
const STEPS = {
  depth: [["Calm", 0.1], ["Overview", 0.5], ["All details", 0.9]],
  literacy: [["Simple words", 0.15], ["Basics", 0.5], ["Proper terms", 0.9]],
  time_budget: [["Little", 0.1], ["Some", 0.4], ["Lots", 0.85]],
  loss_sensitivity: [["Show all", 0.15], ["Calmly", 0.45], ["Gently", 0.85]],
};

async function downloadExport() {
  try {
    const data = await api.exportProfile();
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = h("a", { href: url, download: `trustroom-profile-${room.profile.customer_id}.json` });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    toast("Your profile was downloaded");
  } catch (error) {
    toast(`Export failed: ${error.message}`);
  }
}

async function deleteEverything() {
  if (!window.confirm("Delete your TrustRoom profile, memories and everything it learned? Your bank data is not affected. This cannot be undone.")) return;
  try {
    const result = await api.deleteProfile();
    room = result;
    narrative = null;
    settingsOpen = false;
    toast("Deleted. You can set up your TrustRoom again.");
    startOnboarding(root, room, room.facts.customer.first_name, onboarded);
  } catch (error) {
    toast(`Delete failed: ${error.message}`);
  }
}

/** "Why does my view look like this?": every dimension with its value, source, confidence and reasons. */
function whyPanel() {
  const p = room.profile, dims = p.dimensions || {};
  const level = p.detail;
  const row = (name) => {
    const d = dims[name];
    if (!d) return null;
    const steps = STEPS[name];
    return h("div", { class: "dim" },
      h("div", { class: "dim-head" },
        h("b", {}, d.label),
        h("span", { class: `dim-src src-${d.source}` }, SOURCE_LABEL[d.source] || d.source),
        h("span", { class: "muted small" }, `confidence ${Math.round(d.confidence * 100)}%`)),
      h("div", { class: "dim-bar" }, h("div", { style: { width: `${Math.round(d.value * 100)}%` } }),
        d.inferred_value !== null && d.inferred_value !== undefined && d.source === "stated"
          ? h("span", { class: "dim-learned", style: { left: `${Math.round(d.inferred_value * 100)}%` }, title: "What your usage suggests" }) : null),
      d.reasons?.length ? h("div", { class: "muted small" }, "Recently: ", d.reasons.join(" · ")) : null,
      h("div", { class: "dim-actions" },
        steps ? h("div", { class: "seg small-seg" }, steps.map(([label, value]) =>
          h("button", { class: Math.abs(d.value - value) < 0.13 ? "on" : "", onclick: () => refreshLayout(api.patch({ dimensions: { [name]: value } }), "Saved") }, label))) : null,
        d.source === "inferred" || (d.inferred_value !== null && d.inferred_value !== undefined)
          ? h("button", { class: "link small", onclick: () => refreshLayout(api.patch({ reset_dimension: name }), "Back to your answer") }, "Reset to my answer") : null,
        name !== "complexity" ? h("button", { class: "link small", onclick: () => refreshLayout(api.patch({ lock: { [name]: !d.locked } }), d.locked ? "Unlocked" : "Locked") },
          iconEl("lock", 12), d.locked ? " Unlock" : " Lock") : null));
  };
  return h("div", { class: "why" },
    h("p", { class: "small" }, "Your view is ", h("b", {}, room.layout.mode), ` (level ${Math.round(level * 100)}%: 60% detail + 25% time + 15% knowledge). `,
      "Your answers always win; what your usage suggests is only ever offered, never applied silently."),
    ["depth", "time_budget", "literacy", "loss_sensitivity", "notification_tolerance", "complexity"].map(row));
}

function renderSettings() {
  const p = room.profile, L = room.layout;
  const consent = Boolean(p.consent?.behavioural_profiling?.granted);
  const section_ = (title, ...content) => h("section", {}, h("h4", {}, title), ...content);
  const toggle = (label, on, onChange, hint) => h("label", { class: "toggle" },
    h("input", { type: "checkbox", checked: on ? true : null, onchange: (e) => onChange(e.target.checked) }),
    h("span", {}, h("b", {}, label), hint ? h("span", { class: "muted small" }, ` ${hint}`) : null));
  return h("aside", { class: "settings", role: "dialog", "aria-label": "Personalise" },
    h("div", { class: "settings-head" }, h("h3", {}, "Personalise your TrustRoom"), h("button", { class: "icon-btn", "aria-label": "Close", html: icon("close", 20), onclick: toggleSettings })),
    section_("Why does my view look like this?", whyPanel()),
    section_("Your controls",
      toggle("Lock my view", p.ui?.view_locked, (v) => refreshLayout(api.patch({ view_locked: v }), v ? "View locked" : "View unlocked"), "Nothing changes by itself."),
      toggle("Large text", p.ui?.large_text, (v) => refreshLayout(api.patch({ large_text: v }))),
      toggle("Offer to look general facts up on the web (asks you each time, shows the exact words)", p.ui?.web_search !== false, (v) => refreshLayout(api.patch({ web_search: v }), v ? "The chat may offer web lookups" : "No web lookups"),
        "Only the general question is searched, never your name, amounts or accounts. You see each search under the answer."),
      h("div", { class: "setting-row" }, h("span", { class: "small" }, "Get in touch"),
        h("div", { class: "seg small-seg" }, [["on_demand", "Only when needed"], ["weekly", "Weekly"], ["daily", "On changes"]].map(([id, label]) =>
          h("button", { class: p.checkin?.rhythm === id ? "on" : "", onclick: () => refreshLayout(api.patch({ rhythm: id }), "Saved") }, label)))),
      h("button", { class: "btn btn-ghost btn-small", onclick: () => { settingsOpen = false; standard = true; section = "overview"; render(); } }, iconEl("grid", 14), "Show the standard view")),
    section_("Topics that come first",
      h("div", { class: "chips" }, Object.entries(TOPICS).map(([id, label]) =>
        h("button", { class: `chip ${p.focus.includes(id) ? "on" : ""}`, onclick: () => refreshLayout(api.patch({ focus: p.focus.includes(id) ? p.focus.filter((x) => x !== id) : [...p.focus, id] })) },
          p.focus.includes(id) ? iconEl("check", 14) : null, label)))),
    section_(p.goal ? `Your goal: ${p.goal.name}` : "Something you're saving for?", goalEditor()),
    L.hidden.length ? section_("Hidden",
      h("div", { class: "chips" }, L.hidden.map((m) => h("button", { class: "chip", onclick: () => { track("unhide", { module: m.id }); flush().then(() => refreshLayout(api.room())); } }, iconEl("plus", 14), m.title)))) : null,
    section_("What changed, and why",
      p.log.length ? h("ul", { class: "log" }, p.log.slice(0, 8).map((e) => h("li", {}, h("span", { class: `log-kind ${e.kind}` }, e.kind === "learned" ? "learned" : "you"), e.text))) : h("p", { class: "muted small" }, "Nothing yet."),
      h("p", { class: "muted small" }, "Parts you use often move up. Anything that needs your attention can never be hidden. Everything it remembers is in the Memory tab.")),
    section_("Privacy",
      toggle("Learn from how I use my TrustRoom", consent, (v) => refreshLayout(api.patch({ consent: v }), v ? "Learning switched on" : "Learning switched off"),
        consent ? "On. Stays inside the bank." : "Off. Your view only changes when you change it."),
      h("div", { class: "row-buttons" },
        h("button", { class: "btn btn-ghost btn-small", onclick: downloadExport }, iconEl("download", 14), "Export my profile"),
        h("button", { class: "btn btn-ghost btn-small danger", onclick: deleteEverything }, iconEl("trash", 14), "Delete everything"))),
    section_("Start over",
      h("div", { class: "row-buttons" },
        h("button", { class: "btn btn-ghost", onclick: () => { settingsOpen = false; standard = false; tab = "room"; startOnboarding(root, room, room.facts.customer.first_name, onboarded); } }, "Answer the questions again"),
        h("button", { class: "btn btn-ghost", onclick: () => refreshLayout(api.reset("learning"), "Forgot what I learned from your usage") }, "Forget my usage"))));
}
