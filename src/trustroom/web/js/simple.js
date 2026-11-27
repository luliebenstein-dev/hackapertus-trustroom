// The simple view: not the boxes of the other views with less in them, but one calm page you can take in
// at a glance. A traffic light (fine / worth noting / act now), then only what needs doing, in plain words.
// On a wide screen: traffic light and money on the left, the to-dos on the right; everything fits one screen.

import { chf, day, daysUntil, h, icon, iconEl } from "./util.js";

const LIGHT = {
  good: { word: "You're doing fine", icon: "check", step: 0 },
  attention: { word: "A few things worth noting", icon: "eye", step: 1 },
  urgent: { word: "This needs your attention now", icon: "alert", step: 2 },
};
const STEPS = ["Fine", "Worth noting", "Act now"];

/** ctx: { facts, narrative, nav(path), track(kind, extra), showSupport } */
export function renderSimple(ctx) {
  const f = ctx.facts;
  const light = LIGHT[f.status];
  const todo = f.alerts.filter((a) => a.severity === "urgent" || a.severity === "attention");
  const info = f.alerts.filter((a) => a.severity === "info");
  const fine = f.alerts.filter((a) => a.severity === "good");
  const go = (path, module) => () => { ctx.track("trace", { module }); ctx.nav(path); };

  const status = h("section", { class: `sv-status sev-${f.status}`, "data-module": "status" },
    h("div", { class: "sv-light", html: icon(light.icon, 44) }),
    h("h2", { class: "sv-word" }, light.word),
    h("p", { class: "sv-sentence" }, ctx.narrative?.text || h("span", { class: "skeleton" }, " ")),
    h("div", { class: "sv-scale", "aria-hidden": "true" }, STEPS.map((s, i) => h("span", { class: i === light.step ? "on" : "" }, s))));

  const ml = f.money_left;
  const payday = f.payday
    ? h("section", { class: "sv-block sv-payday", "data-module": "money_left" },
        h("div", { class: "sv-payday-line" },
          h("button", { class: "compose-link", type: "button", "data-compose": JSON.stringify({ piece: "money_left" }), title: "See how this fits together" }, "Left until payday"),
          h("b", { class: ml.after_bills < 0 ? "neg" : "" }, chf(ml.after_bills, { round: true }))),
        h("div", { class: "sv-bar" }, h("div", { style: { width: `${Math.max(Math.min(ml.after_bills / Math.max(ml.balance, 1), 1), 0) * 100}%` } })),
        h("p", { class: "muted small" }, `After all your bills, until ${day(ml.until)} (${ml.days} days).`),
        details("How is this calculated?", h("div", { class: "breakdown" },
          h("div", { class: "row" }, h("span", {}, ml.account_name), h("span", { class: "num" }, chf(ml.balance))),
          ml.bills.map((b) => h("div", { class: "row sub" }, h("span", {}, `− ${b.payee}, ${day(b.due_date, { weekday: false })}`), h("span", { class: "num" }, chf(-b.amount)))),
          h("div", { class: "row total" }, h("span", {}, "Left"), h("span", { class: "num" }, chf(ml.after_bills)))), ctx, "money_left"))
    : null;

  const soon = f.upcoming_30.filter((u) => daysUntil(u.due_date, f.today) <= 7);
  const coming = soon.length
    ? h("section", { class: "sv-block sv-coming", "data-module": "upcoming" },
        details(`This week: ${soon.length} payment${soon.length > 1 ? "s" : ""}, ${chf(soon.reduce((s, u) => s + u.amount, 0), { round: true })}`,
          h("ul", { class: "sv-list" }, soon.map((u) => h("li", {}, h("span", {}, `${day(u.due_date)} · ${u.payee}`), h("b", {}, chf(u.amount, { round: u.amount >= 100 }))))), ctx, "upcoming"))
    : null;

  const fineSection = fine.length || info.length
    ? h("section", { class: "sv-block sv-fine" },
        h("ul", {}, fine.map((a) => h("li", {}, iconEl("check", 18), a.title)),
          info.map((a) => h("li", { class: "info" }, iconEl("info", 18), a.title))))
    : null;

  const todoSection = h("section", { class: "sv-block sv-todo-block", "data-module": "actions" },
    h("h3", {}, todo.length === 0 ? "Nothing to do right now" : todo.length === 1 ? "One thing to do" : `${todo.length} things to look at`),
    todo.length
      ? h("ol", { class: "sv-todo" }, todo.map((a) =>
          h("li", { class: `sev-${a.severity}` },
            h("div", { class: "sv-todo-text" }, h("b", {}, h("button", { class: "compose-link", type: "button", "data-compose": JSON.stringify({ piece: "actions", alert: a.id }), title: "See how this fits together" }, a.title)), h("span", {}, a.simple)),
            a.action ? h("button", { class: "btn btn-primary btn-small", onclick: go(a.action.path, "actions") }, a.action.label, iconEl("arrow", 14)) : null)))
      : h("p", { class: "muted" }, "Enjoy your day."));

  const help = ctx.showSupport
    ? h("section", { class: "sv-help", "data-module": "support" },
        iconEl("heart", 18),
        h("div", {},
          h("b", {}, "You don't have to do this alone."),
          h("span", {}, " Free, confidential advice: "),
          h("a", { href: "https://www.budgetberatung.ch", target: "_blank", rel: "noopener" }, "Budgetberatung Schweiz"), " and ",
          h("a", { href: "https://www.schulden.ch", target: "_blank", rel: "noopener" }, "Schuldenberatung Schweiz"), "."))
    : null;

  return h("div", { class: "simple-view" },
    h("div", { class: "sv-grid" },
      h("div", { class: "sv-col" }, status, payday, coming, fineSection),
      h("div", { class: "sv-col" }, todoSection, help)));
}

function details(summary, content, ctx, module) {
  const el = h("details", { class: "more-details" }, h("summary", {}, summary), content);
  el.addEventListener("toggle", () => el.open && ctx.track("expand", { module, detail: true }));
  return el;
}
