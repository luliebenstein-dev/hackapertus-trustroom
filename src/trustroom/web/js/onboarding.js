// A few questions at the start. Answers the accounts suggest are preselected (and marked as such);
// the customer can change everything, and can answer again any time from the settings.

import { api } from "./api.js";
import { h, icon, iconEl } from "./util.js";

const VIEWS = [
  ["calm", "Just tell me if everything is okay", "A calm view: what's fine, and what needs doing. No charts.", "check"],
  ["overview", "A clear overview with the key numbers", "Main figures, a few simple charts and what's coming up.", "list"],
  ["deep", "All the details, charts and history", "Trends over years, asset classes, tables you can dig into.", "chart"],
];
const TOPICS = [
  ["month", "Getting through the month"], ["cushion", "Building a safety cushion"], ["goal", "Saving for something"],
  ["spending", "Understanding where my money goes"], ["invest", "My investments"], ["mortgage", "My mortgage and home"],
];
const TONES = [
  ["reassuring", "Calm and simple", "Short sentences, no jargon."],
  ["factual", "Short and factual", "Plain facts, key numbers first."],
  ["expert", "Precise", "Finance terms are fine."],
];

export function startOnboarding(root, room, firstName, onDone) {
  const s = room.suggested;
  const prev = room.profile.answers || {};
  const answers = { view: prev.view || s.view, focus: [...(prev.focus || s.focus)], tone: prev.tone || s.tone, free_text: prev.free_text || "" };
  let step = 0;

  const tag = (on) => (on ? h("span", { class: "suggested" }, "suggested from your accounts") : null);

  const steps = [
    () => h("div", {},
      h("h2", {}, `Hi ${firstName}! How would you like to see your money?`),
      h("p", { class: "muted" }, "Your TrustRoom arranges itself around you. You can change this any time."),
      h("div", { class: "choices" }, VIEWS.map(([id, title, text, ic]) =>
        h("button", { class: `choice ${answers.view === id ? "on" : ""}`, onclick: () => { answers.view = id; render(); } },
          h("span", { class: "choice-icon", html: icon(ic, 26) }), h("span", { class: "choice-text" }, h("b", {}, title), h("span", { class: "muted small" }, text), tag(s.view === id)))))),
    () => h("div", {},
      h("h2", {}, "What's on your mind at the moment?"),
      h("p", { class: "muted" }, "Pick up to three. These come first in your TrustRoom."),
      h("div", { class: "chips" }, TOPICS.map(([id, label]) =>
        h("button", { class: `chip ${answers.focus.includes(id) ? "on" : ""}`, onclick: () => {
          answers.focus = answers.focus.includes(id) ? answers.focus.filter((x) => x !== id) : [...answers.focus, id].slice(-3);
          render();
        } }, answers.focus.includes(id) ? iconEl("check", 14) : null, label, s.focus.includes(id) ? h("span", { class: "dot-suggested", title: "suggested from your accounts" }) : null))),
      h("p", { class: "muted small" }, h("span", { class: "dot-suggested" }), " suggested from your accounts")),
    () => h("div", {},
      h("h2", {}, "How should your TrustRoom talk to you?"),
      h("div", { class: "choices" }, TONES.map(([id, title, text]) =>
        h("button", { class: `choice ${answers.tone === id ? "on" : ""}`, onclick: () => { answers.tone = id; render(); } },
          h("span", { class: "choice-text" }, h("b", {}, title), h("span", { class: "muted small" }, text), tag(s.tone === id)))))),
    () => {
      const ta = h("textarea", { rows: 3, placeholder: "e.g. “Numbers stress me out, just tell me what to do” or “I want to retire at 55”", oninput: (e) => { answers.free_text = e.target.value; } });
      ta.value = answers.free_text;
      return h("div", {},
        h("h2", {}, "Anything else I should know?"),
        h("p", { class: "muted" }, `Optional. In your own words; ${room.llm ? "Apertus, the bank's own AI," : "your TrustRoom"} reads it to fine-tune the view. It stays inside the bank.`),
        ta);
    },
  ];

  function render() {
    const last = step === steps.length - 1;
    root.replaceChildren(
      h("div", { class: "onboarding" },
        h("div", { class: "progress-dots" }, steps.map((_, i) => h("span", { class: i <= step ? "on" : "" }))),
        steps[step](),
        h("div", { class: "ob-nav" },
          step ? h("button", { class: "btn btn-ghost", onclick: () => { step--; render(); } }, "Back") : h("span"),
          h("button", { class: "btn btn-primary btn-big", disabled: step === 1 && !answers.focus.length ? true : null, onclick: () => (last ? finish() : (step++, render())) },
            last ? "Build my TrustRoom" : "Next", iconEl("arrow", 18)))));
  }

  async function finish() {
    const lines = ["Reading your accounts", "Understanding what matters to you", "Arranging your TrustRoom"];
    const list = h("ul", { class: "building" }, lines.map((l) => h("li", {}, h("span", { class: "spinner" }), l)));
    root.replaceChildren(h("div", { class: "onboarding center" }, h("div", { class: "build-icon", html: icon("sparkle", 40) }), h("h2", {}, "Building your TrustRoom…"), list));
    const tick = (i) => list.children[i]?.classList.add("done");
    const timers = [setTimeout(() => tick(0), 500), setTimeout(() => tick(1), 1100)];
    try {
      const [result] = await Promise.all([api.onboarding(answers), new Promise((r) => setTimeout(r, 1700))]);
      timers.forEach(clearTimeout); tick(0); tick(1); tick(2);
      setTimeout(() => onDone(result), 350);
    } catch (error) {
      root.replaceChildren(h("div", { class: "onboarding" }, h("h2", {}, "Something went wrong"), h("p", { class: "error" }, error.message), h("button", { class: "btn btn-primary", onclick: render }, "Try again")));
    }
  }

  render();
}
