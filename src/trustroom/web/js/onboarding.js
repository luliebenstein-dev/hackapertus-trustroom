// Onboarding: six questions in about a minute (spec §1), then the consent screen.
// Each question can be skipped. Hints from the accounts exist only for Q1, Q5 and Q6 and are shown as
// "suggested from your accounts", never pre-ticked. Q2 (knowledge) and Q4 (feelings about losses) are never
// guessed from data. Everything can be changed later in the settings.

import { api } from "./api.js";
import { THEMES } from "./dream.js";
import { chf, h, icon, iconEl } from "./util.js";

const QUESTIONS = [
  { key: "depth", title: (n) => `Hi ${n}! When you open this page, what do you want to see first?`,
    options: [["ok", "Just whether everything is OK", "A calm view: what's fine, and what needs doing.", "check"],
              ["overview", "A short overview with the main numbers", "Key figures, a few simple charts, what's coming up.", "list"],
              ["all", "All the details and charts", "Trends over years, asset classes, tables to dig into.", "chart"]] },
  { key: "literacy", title: () => "How comfortable are you with money terms like interest, ETF or budget?",
    options: [["low", "Not really, keep it simple"], ["mid", "I know the basics"], ["high", "Very, use the proper terms"]] },
  { key: "time", title: () => "How much time do you want to spend on your money?",
    options: [["low", "As little as possible"], ["mid", "A few minutes a week"], ["high", "I enjoy taking time for it"]] },
  { key: "losses", title: () => "If your balance or investments drop, how does that feel?",
    options: [["stress", "It stresses me", "Tell me gently, and only when something needs doing."],
              ["calm", "I want to know, calmly"], ["all", "Show me every number", "Ups and downs."]] },
  { key: "focus", title: () => "What's on your mind? (up to 3)", multi: true },
  { key: "contact", title: () => "When should we get in touch?",
    options: [["on_demand", "Only when I need to do something"], ["weekly", "A short weekly summary"], ["daily", "Whenever something changes"]] },
];
const TOPICS = [
  ["month", "Getting through the month"], ["cushion", "A safety cushion"], ["goal", "Saving for something"],
  ["spending", "Where my money goes"], ["invest", "Growing my investments"], ["mortgage", "Home and mortgage"],
];
const GOAL_KINDS = [["car", "A car", "New car"], ["trip", "A trip", "Big trip"], ["home", "A home", "Own home"], ["other", "Something else", ""]];

export function startOnboarding(root, room, firstName, onDone) {
  const hint = room.suggested || {};
  const prev = room.profile.answers || {};
  const accounts = room.facts.accounts.filter((a) => a.type !== "pillar3a");
  const bestSavings = [...accounts].filter((a) => a.type === "savings").sort((a, b) => b.balance - a.balance)[0];
  const prevGoal = room.profile.goal;
  const answers = {
    depth: prev.depth ?? null, literacy: prev.literacy ?? null, time: prev.time ?? null, losses: prev.losses ?? null,
    focus: [...(prev.focus || [])], contact: prev.contact ?? null,
    consent: Boolean(room.profile.consent?.behavioural_profiling?.granted), free_text: prev.free_text || "",
    goal: prevGoal ? { ...prevGoal, target_date: prevGoal.target_date || "" }
      : { kind: null, name: "", target: "", target_date: "", account_id: bestSavings?.account_id || "" },
  };
  let step = 0;

  const suggested = (key, value) => (key === "focus" ? (hint.focus || []).includes(value) : hint[key] === value);
  const tag = (on) => (on ? h("span", { class: "suggested" }, "suggested from your accounts") : null);

  const questionStep = (q) => () => {
    if (q.multi) {
      return h("div", {},
        h("h2", {}, q.title(firstName)),
        h("p", { class: "muted" }, "These come first in your TrustRoom."),
        h("div", { class: "chips" }, TOPICS.map(([id, label]) =>
          h("button", { class: `chip ${answers.focus.includes(id) ? "on" : ""}`, onclick: () => {
            answers.focus = answers.focus.includes(id) ? answers.focus.filter((x) => x !== id) : [...answers.focus, id].slice(-3);
            render();
          } }, answers.focus.includes(id) ? iconEl("check", 14) : null, label,
            suggested("focus", id) ? h("span", { class: "dot-suggested", title: "suggested from your accounts" }) : null))),
        (hint.focus || []).length ? h("p", { class: "muted small" }, h("span", { class: "dot-suggested" }), " suggested from your accounts") : null);
    }
    return h("div", {},
      h("h2", {}, q.title(firstName)),
      h("div", { class: "choices" }, q.options.map(([id, title, text, ic]) =>
        h("button", { class: `choice ${answers[q.key] === id ? "on" : ""}`, onclick: () => { answers[q.key] = id; step++; render(); } },
          ic ? h("span", { class: "choice-icon", html: icon(ic, 24) }) : null,
          h("span", { class: "choice-text" }, h("b", {}, title), text ? h("span", { class: "muted small" }, text) : null,
            tag(suggested(q.key, id)))))));
  };

  const goalStep = () => {
    const g = answers.goal;
    const field = (label, input) => h("label", { class: "field" }, h("span", {}, label), input);
    return h("div", {},
      h("h2", {}, "What are you saving for?"),
      h("p", { class: "muted" }, "Your TrustRoom builds a plan for it from your own numbers. Optional."),
      h("div", { class: "goal-kinds" }, GOAL_KINDS.map(([id, label, defaultName]) =>
        h("button", { class: `goal-kind ${g.kind === id ? "on" : ""}`, style: { "--accent": THEMES[id].accent }, onclick: () => {
          if (!g.name || GOAL_KINDS.some(([, , n]) => n && n === g.name)) g.name = defaultName;
          g.kind = id; render();
        } }, h("span", { class: `goal-kind-art kind-${id}`, html: THEMES[id].art }), label))),
      g.kind ? h("div", { class: "goal-form" },
        field("Name", h("input", { type: "text", value: g.name, maxlength: 60, placeholder: "e.g. Sports car", oninput: (e) => { g.name = e.target.value; navState(); } })),
        field("Amount (CHF)", h("input", { type: "number", min: 1, step: 100, value: g.target, placeholder: "e.g. 40000", inputmode: "numeric", oninput: (e) => { g.target = e.target.value; navState(); } })),
        field("By when? (optional)", h("input", { type: "month", value: g.target_date, min: room.facts.today.slice(0, 7), oninput: (e) => { g.target_date = e.target.value; } })),
        field("Saved on", h("select", { onchange: (e) => { g.account_id = e.target.value; } },
          h("option", { value: "" }, "Nowhere yet, start from zero"),
          accounts.map((a) => h("option", { value: a.account_id, selected: a.account_id === g.account_id ? true : null }, `${a.name} (${chf(a.balance, { round: true })})`))))) : null);
  };

  const consentStep = () => {
    const ta = h("textarea", { rows: 2, placeholder: "Optional: anything else? e.g. “Numbers stress me out”", oninput: (e) => { answers.free_text = e.target.value; } });
    ta.value = answers.free_text;
    const box = h("input", { type: "checkbox", checked: answers.consent ? true : null, onchange: (e) => { answers.consent = e.target.checked; } });
    return h("div", {},
      h("h2", {}, "One last thing: may your TrustRoom learn from how you use it?"),
      h("p", { class: "muted" }, "If you say yes, it notices which parts you open and which you skip, and slowly arranges itself around that. "
        + "Bigger changes are always suggested first. You can see, lock and reset everything at any time, and switch this off."),
      h("label", { class: "consent" }, box, h("span", {}, h("b", {}, "Yes, learn from my usage"), h("span", { class: "muted small" }, " Stays inside the bank. Never used for advertising or anything else."))),
      ta,
      h("p", { class: "muted small" }, `Your answers and memories stay inside the bank. ${room.llm ? "Apertus, the bank's own AI, reads the note." : ""}`));
  };

  const steps = () => [...QUESTIONS.slice(0, 4).map(questionStep), questionStep(QUESTIONS[4]),
    ...(answers.focus.includes("goal") ? [goalStep] : []), questionStep(QUESTIONS[5]), consentStep];

  let nextBtn = null;
  function canGo() {
    const current = steps()[step];
    if (current === goalStep) {
      const g = answers.goal;
      return !g.kind || Boolean(g.name.trim() && Number(g.target) > 0);
    }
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
          h("div", { class: "ob-nav-right" },
            !last ? h("button", { class: "link", onclick: () => { step++; render(); } }, "Skip") : null,
            nextBtn))));
    navState();
  }

  async function finish() {
    const lines = ["Reading your accounts", "Understanding what matters to you", "Arranging your TrustRoom"];
    const list = h("ul", { class: "building" }, lines.map((l) => h("li", {}, h("span", { class: "spinner" }), l)));
    root.replaceChildren(h("div", { class: "onboarding center" }, h("div", { class: "build-icon", html: icon("sparkle", 40) }), h("h2", {}, "Building your TrustRoom…"), list));
    const tick = (i) => list.children[i]?.classList.add("done");
    const timers = [setTimeout(() => tick(0), 500), setTimeout(() => tick(1), 1100)];
    const g = answers.goal;
    const payload = {
      ...Object.fromEntries(["depth", "literacy", "time", "losses", "contact"].filter((k) => answers[k]).map((k) => [k, answers[k]])),
      focus: answers.focus, consent: answers.consent, free_text: answers.free_text,
      goal: answers.focus.includes("goal") && g.kind && Number(g.target) > 0
        ? { ...g, target: Number(g.target), target_date: g.target_date || null, account_id: g.account_id || null } : null,
    };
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
