// Apertus builds the room: a short survey (simple questions that fit every kind of customer, answers to tap or to
// write in their own words, and optionally a file with what Claude knows about them), then Apertus arranges the room
// from a catalogue of building blocks (app/builder.py). On the page there is only the white card with the questions;
// while Apertus builds, the same card shows the progress. Above the built room, a bar says who built it and why.

import { api } from "./api.js";
import { h, iconEl, toast } from "./util.js";

const S = { qs: null, loading: false, failed: false, step: 0, answers: {}, phase: "survey", started: 0, timer: null,
  reading: false, memoryError: null };

const BUILD_STEPS = ["Reading your answers", "Looking through the building blocks", "Choosing what goes on each tab",
  "Arranging sizes and order", "Checking every block against your answers"];
const MEMORY_TYPES = ".md,.txt,.json,.markdown,text/plain,text/markdown,application/json";
const MEMORY_MAX = 1_000_000;  // bytes per file

function load(rerender) {
  if (S.qs || S.loading) return;
  S.loading = true;
  api.builder.questions().then((r) => {
    S.qs = r.questions;
    if (r.last_answers && !Object.keys(S.answers).length) S.answers = structuredClone(r.last_answers);
    for (const q of S.qs) S.answers[q.id] ||= { picked: [], text: "" };
    for (const q of S.qs) S.answers[q.id].picked = S.answers[q.id].picked.filter((id) => q.options.some((o) => o.id === id));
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
  return a.picked.length > 0 || Boolean(a.text.trim()) || (q.id === "note" && Boolean(S.answers.memory));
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

// --- the Claude memory file (question 5) ---------------------------------------------------------------------------

async function readMemory(files, rerender) {
  const list = [...(files || [])];
  if (!list.length) return;
  S.memoryError = null;
  const tooBig = list.find((f) => f.size > MEMORY_MAX);
  if (tooBig) { S.memoryError = `“${tooBig.name}” is too large (at most 1 MB).`; rerender(); return; }
  S.reading = true;
  rerender();
  try {
    const items = [];
    let origin = null;
    for (const file of list) {
      const r = await api.memories.preview(await file.text(), file.name);  // read inside the bank, nothing is stored yet
      origin ||= r.origin;
      for (const it of r.items) if (!items.some((x) => x.text === it.text)) items.push(it);
    }
    if (!items.length) S.memoryError = "We couldn't find any entries in this file. A Claude memory file is usually .md or .txt.";
    else S.answers.memory = { name: list.length > 1 ? `${list.length} files` : list[0].name, origin: origin === "another AI assistant" ? "Claude" : origin,
      items: items.map((x) => x.text), money: items.filter((x) => x.relevant).length };
  } catch (error) {
    S.memoryError = `The file could not be read: ${error.message}`;
  } finally {
    S.reading = false;
    rerender();
  }
}

function memoryBox(rerender) {
  const m = S.answers.memory;
  const input = h("input", { type: "file", accept: MEMORY_TYPES, multiple: true, class: "bd-file", id: "bd-memory-file",
    onchange: (e) => readMemory(e.target.files, rerender) });
  if (m) {
    return h("div", { class: "bd-mem has" },
      h("span", { class: "bd-mem-icon" }, iconEl("doc", 18)),
      h("div", { class: "bd-mem-text" },
        h("b", {}, m.name),
        h("span", {}, `${m.items.length} ${m.items.length === 1 ? "entry" : "entries"} from ${m.origin}` +
          (m.money ? ` · ${m.money} about money, kept in your Memory for the chat` : ""))),
      h("button", { class: "icon-btn small", type: "button", title: "Remove the file", "aria-label": "Remove the file",
        onclick: () => { delete S.answers.memory; rerender(); }, html: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>' }));
  }
  const zone = h("label", { class: `bd-mem${S.reading ? " busy" : ""}`, for: "bd-memory-file",
    ondragover: (e) => { e.preventDefault(); zone.classList.add("over"); },
    ondragleave: () => zone.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); zone.classList.remove("over"); readMemory(e.dataTransfer.files, rerender); } },
    input,
    h("span", { class: "bd-mem-icon" }, iconEl("upload", 18)),
    h("div", { class: "bd-mem-text" },
      h("b", {}, S.reading ? "Reading the file…" : "Add your Claude memory"),
      h("span", {}, "Optional. A file with what Claude knows about you (.md, .txt or .json). Apertus reads it to build your room.")),
    h("span", { class: "btn btn-ghost btn-small bd-mem-btn" }, "Choose file"));
  return h("div", {}, zone, S.memoryError ? h("p", { class: "bd-mem-error" }, S.memoryError) : null);
}

// --- the card ------------------------------------------------------------------------------------------------------

function question(q, rerender, ctx) {
  const a = S.answers[q.id];
  const input = h(q.free_only ? "textarea" : "input", {
    class: "bd-input", rows: q.free_only ? 3 : null, type: q.free_only ? null : "text", maxlength: 300, value: a.text,
    placeholder: q.placeholder, "aria-label": q.placeholder,
    oninput: (e) => { a.text = e.target.value; },
    onkeydown: (e) => { if (e.key === "Enter" && !q.free_only) { e.preventDefault(); next(ctx); } },
  });
  if (q.free_only) input.textContent = a.text;
  // The ideas under "Anything else?" are sentences to tap: they go into the text, where they can be changed.
  const idea = (o) => {
    const on = a.text.includes(o.label);
    return h("button", { class: `bd-suggest${on ? " on" : ""}`, type: "button", onclick: () => {
      a.text = on ? a.text.replace(o.label, "").replace(/(\.\s*){2,}/g, ". ").replace(/^[\s.]+|[\s.]+$/g, "")
        : [a.text.replace(/[\s.]+$/, ""), o.label].filter(Boolean).join(". ");
      rerender();
    } }, iconEl(on ? "check" : "plus", 13), o.label);
  };
  const last = S.step === S.qs.length - 1;
  return h("section", { class: "bd-card", "data-vt": "bd-card" },
    h("div", { class: "bd-card-top" },
      h("span", { class: "bd-brand" }, iconEl("sparkle", 13), "Apertus builds your TrustRoom"),
      h("span", { class: "bd-count" }, `${S.step + 1} of ${S.qs.length}`)),
    h("div", { class: "bd-progress", role: "progressbar", "aria-valuemin": "1", "aria-valuemax": String(S.qs.length), "aria-valuenow": String(S.step + 1) },
      S.qs.map((x, i) => h("button", { class: `bd-dot${i === S.step ? " now" : ""}${said(x) ? " done" : ""}`, type: "button", title: x.title, "aria-label": x.title,
        onclick: () => { S.step = i; rerender(); } }))),
    h("h2", { class: "bd-q-title" }, q.title),
    q.free_only
      ? [input, h("div", { class: "bd-suggests" }, q.options.map(idea)), h("div", { class: "bd-sep" }), memoryBox(rerender)]
      : [h("div", { class: `bd-chips${q.multi ? "" : " single"}` }, q.options.map((o) => chip(q, o, rerender))),
         h("label", { class: "bd-own" }, iconEl("chat", 14), input)],
    h("div", { class: "bd-q-nav" },
      S.step > 0 ? h("button", { class: "btn btn-ghost", type: "button", onclick: () => { S.step -= 1; rerender(); } }, "Back")
        : h("button", { class: "link bd-skip", type: "button", onclick: ctx.skip }, "Use the ready-made room instead"),
      last
        ? h("button", { class: "btn btn-primary bd-go", type: "button", disabled: S.reading ? true : null, onclick: () => ctx.build(S.answers) }, iconEl("sparkle", 16), "Build my TrustRoom")
        : h("button", { class: "btn btn-primary", type: "button", onclick: () => next(ctx) }, "Next", iconEl("arrow", 15))));
}

function next(ctx) {
  if (S.step < S.qs.length - 1) { S.step += 1; ctx.rerender(); }
  else ctx.build(S.answers);
}

/** The survey (or the wait while Apertus builds): only the card. ctx: { rerender, build(answers), skip() } */
export function renderBuilder(ctx) {
  load(ctx.rerender);
  if (S.phase === "building") return [h("div", { class: "bd" }, building())];
  if (!S.qs) {
    return [h("div", { class: "bd" }, h("section", { class: "bd-card" }, S.failed
      ? h("p", { class: "muted" }, "The questions could not be loaded. ", h("button", { class: "link", type: "button", onclick: () => { S.failed = false; ctx.rerender(); } }, "Try again"))
      : h("div", { class: "skeleton", style: { height: "300px" } })))];
  }
  return [h("div", { class: "bd" }, question(S.qs[S.step], ctx.rerender, ctx))];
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
    [...lines.children].forEach((li, i) => { li.className = i < k ? "done" : i === k ? "now" : ""; });
  };
  clearInterval(S.timer);
  S.timer = setInterval(paint, 500);
  paint();
  return h("section", { class: "bd-card bd-building", "data-vt": "bd-card", "aria-live": "polite" },
    h("div", { class: "bd-card-top" }, h("span", { class: "bd-brand" }, iconEl("sparkle", 13), "Apertus is building your TrustRoom"), clock),
    h("h2", { class: "bd-q-title" }, "One moment, I'm putting it together."),
    h("div", { class: "bd-build" }, lines, tiles),
    h("p", { class: "bd-wait muted small" }, "This usually takes ten to thirty seconds."));
}

// --- above the built room -------------------------------------------------------------------------------------------

let barOpen = false;
/** Right after a build the bar opens once, so Apertus' reasons are seen; later it stays a slim line. */
export const openBarOnce = () => { barOpen = true; };

/** Who built the room, from what, and the way back to the survey: one slim line, the details on request.
 *  built: profile.built_room. tab: the tab shown (its intro is the line's text). */
export function builtBar(built, tab, { onChange, onRebuild }) {
  const apertus = built.source === "apertus";
  const how = [
    apertus ? `Built by Apertus in ${built.seconds} s` : "Built by fixed rules",
    built.memory ? `Read your ${built.memory.name.endsWith("files") ? "memory files" : "Claude memory"} (${built.memory.entries} entries)` : null,
    built.rounds > 1 ? (built.fixed?.length ? `${built.fixed.length} thing${built.fixed.length > 1 ? "s" : ""} the bank's checks corrected` : "Apertus corrected its plan once after the bank's checks") : null,
  ].filter(Boolean).join(" · ");
  const details = h("div", { class: "bd-bar-details" },
    h("p", { class: "bd-bar-text" }, built.plan.summary || "Arranged from your answers."),
    built.plan.not_possible?.length ? h("p", { class: "bd-bar-np" }, "Not possible yet: ",
      built.plan.not_possible.map((x, i) => [i ? " · " : "", h("span", { title: `You wrote: “${x.asked}”` }, x.what)])) : null,
    h("p", { class: "bd-bar-how" }, how));
  const bar = h("section", { class: `bd-bar${apertus ? "" : " rules"}${barOpen ? " open" : ""}`, "data-vt": "bd-bar" },
    h("div", { class: "bd-bar-row" },
      h("span", { class: "bd-bar-kicker" }, iconEl("sparkle", 13), apertus ? "Built by Apertus" : "Built by rules"),
      h("span", { class: "bd-bar-intro" }, tab?.intro || "Arranged from your answers."),
      h("span", { class: "bd-bar-actions" },
        h("button", { class: "link bd-bar-why", type: "button", "aria-expanded": barOpen ? "true" : "false", onclick: (e) => {
          barOpen = !barOpen;
          bar.classList.toggle("open", barOpen);
          e.currentTarget.setAttribute("aria-expanded", barOpen ? "true" : "false");
          e.currentTarget.textContent = barOpen ? "Hide" : "Why this room?";
        } }, barOpen ? "Hide" : "Why this room?"),
        h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: onChange }, iconEl("edit", 13), "Change answers"),
        h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: onRebuild, title: "Same answers, built again" }, iconEl("sparkle", 13), apertus ? "Build again" : "Try Apertus"))),
    details);
  barOpen = false;  // open only once
  return bar;
}

/** For the ready-made desks: a quiet line offering the survey. */
export function offerBar(onStart) {
  return h("section", { class: "bd-offer" }, iconEl("sparkle", 15),
    h("span", {}, "Want a room that fits you better? Answer five short questions and Apertus builds it."),
    h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: onStart }, "Start"));
}

export const builderToast = (built) => toast(built.source === "apertus" ? "Apertus built your TrustRoom" : "Built by rules: Apertus was not reachable");
