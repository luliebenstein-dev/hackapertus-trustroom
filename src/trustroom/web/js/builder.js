// Apertus builds the room: a short survey to tap (suggestions from the customer's own situation, plus their own
// words), then Apertus arranges the room from a catalogue of building blocks (app/builder.py). This file is the survey,
// the wait while Apertus builds, and the bar above the built room that says who built it and why.

import { api } from "./api.js";
import { h, iconEl, toast } from "./util.js";

const S = { qs: null, loading: false, failed: false, step: 0, answers: {}, phase: "survey", started: 0, timer: null };

const BUILD_STEPS = ["Reading your answers", "Looking through the building blocks", "Choosing what goes on each tab",
  "Arranging sizes and order", "Checking every block against your answers"];

function load(rerender) {
  if (S.qs || S.loading) return;
  S.loading = true;
  api.builder.questions().then((r) => {
    S.qs = r.questions;
    S.blocks = r.blocks;
    S.llm = r.llm;
    if (r.last_answers && !Object.keys(S.answers).length) S.answers = structuredClone(r.last_answers);
    for (const q of S.qs) S.answers[q.id] ||= { picked: [], text: "" };
  }).catch(() => { S.failed = true; }).finally(() => { S.loading = false; rerender(); });
}

/** Back to the first question, keeping what was answered (after "Change my answers"). */
export function restartSurvey(lastAnswers) {
  S.step = 0;
  S.phase = "survey";
  if (lastAnswers) S.answers = structuredClone(lastAnswers);
}

const said = (q) => {
  const a = S.answers[q.id] || { picked: [], text: "" };
  const labels = q.options.filter((o) => a.picked.includes(o.id)).map((o) => o.label);
  return [...labels, ...(a.text ? [`“${a.text}”`] : [])];
};

function chip(q, o, rerender) {
  const a = S.answers[q.id];
  const on = a.picked.includes(o.id);
  return h("button", { class: `bd-chip${on ? " on" : ""}${o.hint ? " big" : ""}`, type: "button", "aria-pressed": on ? "true" : "false",
    onclick: () => {
      if (q.multi) a.picked = on ? a.picked.filter((x) => x !== o.id) : [...a.picked, o.id];
      else a.picked = on ? [] : [o.id];
      rerender();
    } },
    h("span", { class: "bd-tick", "aria-hidden": "true", html: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.2 4.2L19 7.2"/></svg>' }),
    h("span", { class: "bd-chip-text" }, h("b", {}, o.label), o.hint ? h("small", {}, o.hint) : null));
}

function question(q, rerender, ctx) {
  const a = S.answers[q.id];
  const input = h(q.free_only ? "textarea" : "input", {
    class: "bd-input", rows: q.free_only ? 3 : null, type: q.free_only ? null : "text", maxlength: 300, value: a.text,
    placeholder: q.placeholder, "aria-label": q.placeholder,
    oninput: (e) => { a.text = e.target.value; paintSummary(); },
    onkeydown: (e) => { if (e.key === "Enter" && !q.free_only) { e.preventDefault(); next(ctx); } },
  });
  if (q.free_only) input.textContent = a.text;
  // The suggestions under "anything else" are sentences to tap: they go into the text, the customer can edit them.
  const suggestion = (o) => h("button", { class: "bd-suggest", type: "button", onclick: () => {
    a.text = a.text.includes(o.label) ? a.text.replace(o.label, "").replace(/\s*\.\s*\./g, ".").replace(/^[\s.]+|[\s.]+$/g, "")
      : [a.text.replace(/[\s.]+$/, ""), o.label].filter(Boolean).join(". ");
    rerender();
  } }, iconEl(a.text.includes(o.label) ? "check" : "plus", 13), o.label);
  return h("section", { class: "bd-q", "data-vt": "bd-q" },
    h("div", { class: "bd-q-num" }, `Question ${S.step + 1} of ${S.qs.length}`),
    h("h3", { class: "bd-q-title" }, q.title),
    q.free_only
      ? [input, h("div", { class: "bd-suggests" }, h("span", { class: "muted small" }, "Ideas:"), q.options.map(suggestion))]
      : [h("div", { class: `bd-chips${q.multi ? "" : " single"}` }, q.options.map((o) => chip(q, o, rerender))),
         h("label", { class: "bd-own" }, iconEl("chat", 14), input)],
    h("div", { class: "bd-q-nav" },
      S.step > 0 ? h("button", { class: "btn btn-ghost", type: "button", onclick: () => { S.step -= 1; rerender(); } }, "Back") : h("span"),
      S.step < S.qs.length - 1
        ? h("button", { class: "btn btn-primary", type: "button", onclick: () => next(ctx) }, said(q).length ? "Next" : "Skip this one", iconEl("arrow", 15))
        : h("button", { class: "btn btn-primary bd-go", type: "button", onclick: () => ctx.build(S.answers) }, iconEl("sparkle", 16), "Let Apertus build my TrustRoom")));
}

function next(ctx) {
  if (S.step < S.qs.length - 1) { S.step += 1; ctx.rerender(); }
  else ctx.build(S.answers);
}

let summaryEl = null;
function summary() {
  summaryEl = h("aside", { class: "bd-heard", "aria-live": "polite" });
  paintSummary();
  return summaryEl;
}
function paintSummary() {
  if (!summaryEl || !S.qs) return;
  const rows = S.qs.map((q, i) => ({ q, i, items: said(q) }));
  summaryEl.replaceChildren(
    h("div", { class: "bd-heard-head" }, iconEl("sparkle", 14), "What Apertus hears from you"),
    h("ol", {}, rows.map(({ q, i, items }) => h("li", { class: `${i === S.step ? "now" : ""}${items.length ? " has" : ""}` },
      h("span", { class: "bd-heard-q" }, q.title),
      items.length ? h("span", { class: "bd-heard-a" }, items.join(" · ")) : h("span", { class: "bd-heard-a muted" }, i < S.step ? "skipped" : "…")))),
    h("p", { class: "bd-heard-foot" }, `Apertus picks from ${S.blocks || "about twenty"} building blocks made from your own accounts. It decides what you see; every figure comes from the bank.`));
}

/** The survey page (or the wait while Apertus builds). ctx: { rerender, build(answers), skip(), firstName } */
export function renderBuilder(ctx) {
  load(ctx.rerender);
  if (S.phase === "building") return [building()];
  if (!S.qs) {
    return [h("section", { class: "bd bd-loading" }, S.failed
      ? h("p", { class: "muted" }, "The questions could not be loaded. ", h("button", { class: "link", type: "button", onclick: () => { S.failed = false; ctx.rerender(); } }, "Try again"))
      : h("div", { class: "skeleton", style: { height: "260px" } }))];
  }
  const q = S.qs[S.step];
  return [h("section", { class: "bd", "data-vt": "builder" },
    h("header", { class: "bd-head" },
      h("div", { class: "bd-eyebrow" }, iconEl("sparkle", 14), "Apertus builds your TrustRoom"),
      h("h2", { class: "bd-title" }, `${ctx.firstName}, tell me what you want to see. I'll build the rest.`),
      h("p", { class: "bd-lead" }, "Five short questions. Tap what fits, or say it in your own words. You can change it all later.")),
    h("div", { class: "bd-progress", role: "progressbar", "aria-valuemin": "1", "aria-valuemax": String(S.qs.length), "aria-valuenow": String(S.step + 1) },
      S.qs.map((x, i) => h("button", { class: `bd-dot${i === S.step ? " now" : ""}${said(x).length ? " done" : ""}`, type: "button", title: x.title, "aria-label": x.title,
        onclick: () => { S.step = i; ctx.rerender(); } }))),
    h("div", { class: "bd-body" }, question(q, ctx.rerender, ctx), summary()),
    h("p", { class: "bd-skip" }, "Rather not? ", h("button", { class: "link", type: "button", onclick: ctx.skip }, "Use the ready-made desks"), " (you can let Apertus build it any time)."))];
}

// --- while Apertus builds -------------------------------------------------------------------------------------------

export function startBuilding() {
  S.phase = "building";
  S.started = Date.now();
}
export function stopBuilding() {
  S.phase = "survey";
  clearInterval(S.timer);
  S.timer = null;
}

function building() {
  const lines = h("ol", { class: "bd-steps" }, BUILD_STEPS.map((s) => h("li", {}, h("span", { class: "bd-step-dot" }), s)));
  const clock = h("span", { class: "bd-clock" }, "0 s");
  const tiles = h("div", { class: "bd-tiles", "aria-hidden": "true" }, [12, 8, 4, 7, 5, 6, 6, 12].map((w, i) => h("i", { style: { gridColumn: `span ${w}`, "--d": `${i * 0.35}s` } })));
  const paint = () => {
    const secs = Math.floor((Date.now() - S.started) / 1000);
    clock.textContent = `${secs} s`;
    const k = Math.min(BUILD_STEPS.length - 1, Math.floor(secs / 4));
    [...lines.children].forEach((li, i) => li.className = i < k ? "done" : i === k ? "now" : "");
  };
  clearInterval(S.timer);
  S.timer = setInterval(paint, 500);
  paint();
  return h("section", { class: "bd bd-building", "data-vt": "builder", "aria-live": "polite" },
    h("div", { class: "bd-eyebrow" }, iconEl("sparkle", 14), "Apertus is building your TrustRoom"),
    h("h2", { class: "bd-title" }, "One moment, I'm putting it together."),
    h("div", { class: "bd-build" }, lines, tiles),
    h("p", { class: "bd-lead muted" }, "Usually ten to thirty seconds. ", clock));
}

// --- above the built room -------------------------------------------------------------------------------------------

/** Who built the room, from what, and the way back to the survey. built: profile.built_room. tab: the tab shown. */
export function builtBar(built, tab, { onChange, onRebuild }) {
  const apertus = built.source === "apertus";
  const how = [
    apertus ? `Built by Apertus in ${built.seconds} s` : "Built by fixed rules",
    built.rounds > 1 ? (built.fixed?.length ? `${built.fixed.length} thing${built.fixed.length > 1 ? "s" : ""} the bank's checks corrected` : "Apertus corrected its plan once after the bank's checks") : null,
  ].filter(Boolean).join(" · ");
  return h("section", { class: `bd-bar${apertus ? "" : " rules"}`, "data-vt": "bd-bar" },
    h("div", { class: "bd-bar-main" },
      h("div", { class: "bd-bar-kicker" }, iconEl("sparkle", 13), apertus ? "Your TrustRoom, built by Apertus from your answers" : "Apertus was not reachable: built from your answers by rules"),
      h("p", { class: "bd-bar-text" }, built.plan.summary || "Arranged from your answers."),
      built.plan.not_possible?.length ? h("p", { class: "bd-bar-np" }, "Not possible yet: ",
        built.plan.not_possible.map((x, i) => [i ? " · " : "", h("span", { title: `You wrote: “${x.asked}”` }, x.what)])) : null,
      h("p", { class: "bd-bar-how" }, how)),
    h("div", { class: "bd-bar-actions" },
      h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: onChange }, iconEl("edit", 14), "Change my answers"),
      h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: onRebuild, title: "Same answers, built again" }, iconEl("sparkle", 14), apertus ? "Build again" : "Try Apertus again")),
    tab?.intro ? h("p", { class: "bd-bar-intro" }, tab.intro) : null);
}

/** For the ready-made desks: a quiet line offering the survey. */
export function offerBar(onStart) {
  return h("section", { class: "bd-offer" }, iconEl("sparkle", 15),
    h("span", {}, "Want a room that fits you better? Answer five short questions and Apertus builds it."),
    h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: onStart }, "Start"));
}

export const builderToast = (built) => toast(built.source === "apertus" ? "Apertus built your TrustRoom" : "Built by rules: Apertus was not reachable");
