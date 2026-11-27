// A few questions at the start. Answers the accounts suggest are preselected (and marked as such);
// the customer can change everything, and can answer again any time from the settings.

import { api } from "./api.js";
import { THEMES } from "./dream.js";
import { chf, h, icon, iconEl } from "./util.js";

const VIEWS = [
  ["calm", "Just tell me if everything is okay", "A calm view: what's fine, and what needs doing. No charts.", "check"],
  ["overview", "A clear overview with the key numbers", "Main figures, a few simple charts and what's coming up.", "list"],
  ["deep", "All the details, charts and history", "Trends over years, asset classes, tables you can dig into.", "chart"],
];
const TOPICS = [
  ["month", "Getting through the month"], ["cushion", "Building a safety cushion"], ["goal", "Saving for something special"],
  ["spending", "Understanding where my money goes"], ["invest", "My investments"], ["mortgage", "My mortgage and home"],
];
const TONES = [
  ["reassuring", "Calm and simple", "Short sentences, no jargon."],
  ["factual", "Short and factual", "Plain facts, key numbers first."],
  ["expert", "Precise", "Finance terms are fine."],
];
const GOAL_KINDS = [["car", "A car", "New car"], ["trip", "A trip", "Big trip"], ["home", "A home", "Own home"], ["other", "Something else", ""]];

export function startOnboarding(root, room, firstName, onDone) {
  const s = room.suggested;
  const prev = room.profile.answers || {};
  const accounts = room.facts.accounts.filter((a) => a.type !== "pillar3a");
  const bestSavings = [...accounts].filter((a) => a.type === "savings").sort((a, b) => b.balance - a.balance)[0];
  const prevGoal = room.profile.goal;
  const answers = {
    view: prev.view || s.view, focus: [...(prev.focus || s.focus)], tone: prev.tone || s.tone, free_text: prev.free_text || "",
    goal: prevGoal ? { ...prevGoal, target_date: prevGoal.target_date || "" }
      : { kind: null, name: "", target: "", target_date: "", account_id: bestSavings?.account_id || "" },
  };
  let step = 0;

  const tag = (on) => (on ? h("span", { class: "suggested" }, "suggested from your accounts") : null);

  const viewStep = () => h("div", {},
    h("h2", {}, `Hi ${firstName}! How would you like to see your money?`),
    h("p", { class: "muted" }, "Your TrustRoom arranges itself around you."),
    h("div", { class: "choices" }, VIEWS.map(([id, title, text, ic]) =>
      h("button", { class: `choice ${answers.view === id ? "on" : ""}`, onclick: () => { answers.view = id; render(); } },
        h("span", { class: "choice-icon", html: icon(ic, 26) }),
        h("span", { class: "choice-text" }, h("b", {}, title), h("span", { class: "muted small" }, text), tag(s.view === id))))));

  const topicStep = () => h("div", {},
    h("h2", {}, "What's on your mind at the moment?"),
    h("p", { class: "muted" }, "Pick up to three. These come first in your TrustRoom."),
    h("div", { class: "chips" }, TOPICS.map(([id, label]) =>
      h("button", { class: `chip ${answers.focus.includes(id) ? "on" : ""}`, onclick: () => {
        answers.focus = answers.focus.includes(id) ? answers.focus.filter((x) => x !== id) : [...answers.focus, id].slice(-3);
        render();
      } }, answers.focus.includes(id) ? iconEl("check", 14) : null, label,
        s.focus.includes(id) ? h("span", { class: "dot-suggested", title: "suggested from your accounts" }) : null))),
    h("p", { class: "muted small" }, h("span", { class: "dot-suggested" }), " suggested from your accounts"));

  const goalStep = () => {
    const g = answers.goal;
    const field = (label, input) => h("label", { class: "field" }, h("span", {}, label), input);
    const name = h("input", { type: "text", value: g.name, maxlength: 60, placeholder: "e.g. Sports car", oninput: (e) => { g.name = e.target.value; navState(); } });
    const target = h("input", { type: "number", min: 1, step: 100, value: g.target, placeholder: "e.g. 40000", inputmode: "numeric", oninput: (e) => { g.target = e.target.value; navState(); } });
    const date = h("input", { type: "month", value: g.target_date, min: room.facts.today.slice(0, 7), oninput: (e) => { g.target_date = e.target.value; } });
    const account = h("select", { onchange: (e) => { g.account_id = e.target.value; } },
      h("option", { value: "" }, "Nowhere yet, start from zero"),
      accounts.map((a) => h("option", { value: a.account_id, selected: a.account_id === g.account_id ? true : null }, `${a.name} (${chf(a.balance, { round: true })})`)));
    return h("div", {},
      h("h2", {}, "What are you saving for?"),
      h("p", { class: "muted" }, "Your TrustRoom builds a plan for it from your own numbers."),
      h("div", { class: "goal-kinds" }, GOAL_KINDS.map(([id, label, defaultName]) =>
        h("button", { class: `goal-kind ${g.kind === id ? "on" : ""}`, style: { "--accent": THEMES[id].accent }, onclick: () => {
          if (!g.name || GOAL_KINDS.some(([, , n]) => n && n === g.name)) g.name = defaultName;
          g.kind = id; render();
        } }, h("span", { class: `goal-kind-art kind-${id}`, html: THEMES[id].art }), label))),
      g.kind ? h("div", { class: "goal-form" },
        field("Name", name), field("Amount (CHF)", target), field("By when? (optional)", date), field("Saved on", account)) : null);
  };

  const toneStep = () => h("div", {},
    h("h2", {}, "How should your TrustRoom talk to you?"),
    h("div", { class: "choices" }, TONES.map(([id, title, text]) =>
      h("button", { class: `choice ${answers.tone === id ? "on" : ""}`, onclick: () => { answers.tone = id; render(); } },
        h("span", { class: "choice-text" }, h("b", {}, title), h("span", { class: "muted small" }, text), tag(s.tone === id))))));

  const noteStep = () => {
    const ta = h("textarea", { rows: 3, placeholder: "e.g. “Numbers stress me out, just tell me what to do”", oninput: (e) => { answers.free_text = e.target.value; } });
    ta.value = answers.free_text;
    return h("div", {},
      h("h2", {}, "Anything else I should know?"),
      h("p", { class: "muted" }, `Optional. In your own words; ${room.llm ? "Apertus, the bank's own AI," : "your TrustRoom"} reads it to fine-tune the view. It stays inside the bank.`),
      ta);
  };

  const steps = () => [viewStep, topicStep, ...(answers.focus.includes("goal") ? [goalStep] : []), toneStep, noteStep];

  let nextBtn = null;
  function canGo() {
    const current = steps()[step];
    if (current === topicStep) return answers.focus.length > 0;
    if (current === goalStep) return Boolean(answers.goal.kind && answers.goal.name.trim() && Number(answers.goal.target) > 0);
    return true;
  }
  function navState() { if (nextBtn) nextBtn.disabled = !canGo(); }

  function render() {
    const list = steps();
    step = Math.min(step, list.length - 1);
    const last = step === list.length - 1;
    nextBtn = h("button", { class: "btn btn-primary btn-big", onclick: () => (last ? finish() : (step++, render())) },
      last ? "Build my TrustRoom" : "Next", iconEl("arrow", 18));
    root.replaceChildren(
      h("div", { class: "onboarding" },
        h("div", { class: "progress-dots" }, list.map((_, i) => h("span", { class: i <= step ? "on" : "" }))),
        list[step](),
        h("div", { class: "ob-nav" },
          step ? h("button", { class: "btn btn-ghost", onclick: () => { step--; render(); } }, "Back") : h("span"),
          nextBtn)));
    navState();
  }

  async function finish() {
    const lines = ["Reading your accounts", "Understanding what matters to you", "Arranging your TrustRoom"];
    const list = h("ul", { class: "building" }, lines.map((l) => h("li", {}, h("span", { class: "spinner" }), l)));
    root.replaceChildren(h("div", { class: "onboarding center" }, h("div", { class: "build-icon", html: icon("sparkle", 40) }), h("h2", {}, "Building your TrustRoom…"), list));
    const tick = (i) => list.children[i]?.classList.add("done");
    const timers = [setTimeout(() => tick(0), 500), setTimeout(() => tick(1), 1100)];
    const g = answers.goal;
    const payload = { view: answers.view, focus: answers.focus, tone: answers.tone, free_text: answers.free_text,
      goal: answers.focus.includes("goal") && g.kind ? { ...g, target: Number(g.target), target_date: g.target_date || null, account_id: g.account_id || null } : null };
    try {
      const [result] = await Promise.all([api.onboarding(payload), new Promise((r) => setTimeout(r, 1700))]);
      timers.forEach(clearTimeout); tick(0); tick(1); tick(2);
      setTimeout(() => onDone(result), 350);
    } catch (error) {
      root.replaceChildren(h("div", { class: "onboarding" }, h("h2", {}, "Something went wrong"), h("p", { class: "error" }, error.message), h("button", { class: "btn btn-primary", onclick: render }, "Try again")));
    }
  }

  render();
}
