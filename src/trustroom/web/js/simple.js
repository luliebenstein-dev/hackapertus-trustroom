// The simple view: not the boxes of the other views with less in them, but one calm column you can take in at a
// glance. What matters today in one sentence, the money that is left until payday as one big number, then at most
// three things to do, each with one button. No charts, no tables, no colour fields: status colours are small dots.

import { chf, day, daysUntil, h, iconEl } from "./util.js";

/** "Can I afford this?": type an amount, see what is left until payday and per day. Calculated here, nothing is sent. */
function affordCheck(ml, ctx) {
  const out = h("p", { class: "sp-afford-out", "aria-live": "polite" });
  const input = h("input", { class: "sp-afford-in", type: "text", inputmode: "decimal", autocomplete: "off", placeholder: "e.g. 80", "aria-label": "Amount in francs" });
  const days = Math.max(ml.days, 1);
  const usual = ml.typical_everyday_per_day;
  const say = (tone, ...parts) => { out.className = `sp-afford-out ${tone}`; out.replaceChildren(...parts); };
  input.addEventListener("input", () => {
    const raw = input.value.trim().replace(/[’'\s]/g, "").replace(",", ".");
    if (!raw) { say(""); return; }
    const x = Number(raw);
    if (!Number.isFinite(x) || x <= 0) { say("hint", "Type an amount in francs, for example 80."); return; }
    const left = ml.after_bills - x;
    if (left < 0) {
      say("tight", h("b", {}, `That is ${chf(-left)} more than you have left until payday. `),
        `Payday is ${day(ml.until)}, in ${ml.days} days. If it can wait until then, it is easier.`);
      return;
    }
    const perDay = left / days;
    say(usual && perDay < usual ? "tight" : "ok",
      h("b", {}, `Afterwards ${chf(left)} would be left, about ${chf(perDay)} a day. `),
      usual ? (perDay < usual ? `You usually spend about ${chf(usual)} a day on everyday things.` : `That still covers the ${chf(usual)} a day you usually need.`) : "");
  });
  const el = h("details", { class: "more-details sp-afford" }, h("summary", {}, "Can I afford something?"),
    h("div", { class: "sp-afford-body" },
      h("label", { class: "sp-afford-field" }, h("span", {}, "CHF"), input),
      out,
      h("p", { class: "muted small" }, "Only a quick sum with your own numbers. Nothing is booked or sent.")));
  el.addEventListener("toggle", () => { if (el.open) { ctx.track("expand", { module: "money_left", detail: true }); input.focus(); } });
  return el;
}

const STATUS = {
  good: { label: "All good", title: "Nothing needs doing right now" },
  attention: { label: "Worth a look", title: "A few things are worth a look" },
  urgent: { label: "Act now", title: "One thing needs you today" },
};
const MAX_TODO = 3; // spec §3c: at most three next steps at once

/** ctx: { facts, narrative, nav(path), track(kind, extra), showSupport } */
export function renderSimple(ctx) {
  const f = ctx.facts;
  const st = STATUS[f.status] || STATUS.good;
  const todo = f.alerts.filter((a) => a.severity === "urgent" || a.severity === "attention");
  const fine = f.alerts.filter((a) => a.severity === "good");
  const compose = (piece, alert) => JSON.stringify(alert ? { piece, alert } : { piece });

  // The single most urgent thing is the head of the page, with its own button; everything else follows below.
  const lead = f.status === "urgent" ? todo.find((a) => a.severity === "urgent") : null;
  const status = h("section", { class: `sp-card sp-status sev-${f.status}`, "data-module": "status" },
    h("span", { class: "sp-pill" }, st.label),
    h("h2", { class: "sp-title" }, st.title),
    // With one urgent thing, its box says it all (and the money card the rest): no sentence repeating both.
    lead ? null : h("p", { class: "sp-sentence sv-sentence" }, ctx.narrative?.text || h("span", { class: "skeleton" }, " ")),
    lead ? h("div", { class: "sp-lead", "data-module": "actions" },
      h("div", { class: "sp-todo-text" },
        h("button", { class: "compose-link sp-todo-title", type: "button", "data-compose": compose("actions", lead.id), title: "See how this fits together" }, lead.title),
        h("span", { class: "sp-todo-why" }, lead.simple || lead.why)),
      lead.action ? actionButton(lead) : null) : null);

  const ml = f.money_left;
  const share = Math.max(Math.min(ml.after_bills / Math.max(ml.balance, 1), 1), 0);
  const money = f.payday
    ? h("section", { class: "sp-card sp-money-card", "data-module": "money_left" },
        h("div", { class: "sp-money-label" },
          h("button", { class: "compose-link", type: "button", "data-compose": compose("money_left"), title: "See how this fits together" }, "Left until payday"),
          h("span", {}, day(ml.until))),
        h("div", { class: `sp-money ${ml.after_bills < 0 ? "neg" : ""}` }, chf(ml.after_bills, { round: true })),
        h("div", { class: "sp-money-sub" },
          ml.after_bills >= 0
            ? `for ${ml.days} days, that is about ${chf(ml.per_day, { round: ml.per_day >= 20 })} a day`
            : `more in bills than on your account, ${ml.days} days to go`),
        h("div", { class: "sp-bar", role: "img", "aria-label": `${Math.round(share * 100)}% of your balance is left after the bills` },
          h("span", { style: { width: `${share * 100}%` } })),
        ml.after_bills > 0 ? affordCheck(ml, ctx) : null,
        details("How is this calculated?", h("div", { class: "breakdown" },
          h("div", { class: "row" }, h("span", {}, ml.account_name), h("span", { class: "num" }, chf(ml.balance))),
          ml.bills.map((b) => h("div", { class: "row sub" }, h("span", {}, `− ${b.payee}, ${day(b.due_date, { weekday: false })}`), h("span", { class: "num" }, chf(-b.amount)))),
          h("div", { class: "row total" }, h("span", {}, "Left"), h("span", { class: "num" }, chf(ml.after_bills)))), ctx, "money_left"))
    : null;

  const others = todo.filter((a) => a !== lead);
  const shown = others.slice(0, Math.max(MAX_TODO - (lead ? 1 : 0), others.filter((a) => a.severity === "urgent").length)); // urgent ones never fold away
  const rest = others.slice(shown.length);
  function actionButton(a) {
    return h("button", { class: "btn btn-primary btn-small", type: "button", onclick: () => {
      ctx.track("trace", { module: "actions" });
      if (a.action.url) window.open(a.action.url, "_blank", "noopener"); else ctx.nav(a.action.path);
    } }, a.action.label);
  }
  const todoItem = (a) => h("li", { class: `sev-${a.severity}` },
    h("div", { class: "sp-todo-text" },
      h("button", { class: "compose-link sp-todo-title", type: "button", "data-compose": compose("actions", a.id), title: "See how this fits together" }, a.title),
      // clarity first: the title and its button; the explanation only when no lead box above already speaks
      lead ? null : h("span", { class: "sp-todo-why" }, a.simple || a.why)),
    a.action ? actionButton(a) : null);
  const todoSection = lead && !others.length ? null : h("section", { class: "sp-card sp-todo-card", "data-module": lead ? null : "actions" },
    h("h3", { class: "sp-h" }, lead ? "Also on your list" : todo.length === 0 ? "Nothing to do right now" : todo.length === 1 ? "One thing to do" : "What to do"),
    others.length
      ? [h("ol", { class: "sp-todo" }, shown.map(todoItem)),
         rest.length ? details(`${rest.length} more, not urgent`, h("ol", { class: "sp-todo" }, rest.map(todoItem)), ctx, "actions") : null]
      : h("p", { class: "muted" }, "Enjoy your day."));

  const soon = f.upcoming_30.filter((u) => daysUntil(u.due_date, f.today) <= 7);
  const week = soon.length
    ? h("section", { class: "sp-card sp-week", "data-module": "upcoming" },
        h("div", { class: "sp-h-row" }, h("h3", { class: "sp-h" }, "This week"),
          h("span", { class: "sp-h-total" }, chf(soon.reduce((s, u) => s + u.amount, 0), { round: true }))),
        h("ul", {}, soon.map((u) => h("li", {},
          h("span", { class: "sp-week-day" }, day(u.due_date, { weekday: true })),
          h("span", { class: "sp-week-payee" }, u.payee),
          h("b", {}, chf(u.amount, { round: u.amount >= 100 }))))))
    : null;

  const good = fine.length
    ? h("section", { class: "sp-fine" }, fine.slice(0, 2).map((a) => h("span", {}, iconEl("check", 16), a.title)))
    : null;

  const help = ctx.showSupport
    ? h("section", { class: "sp-help", "data-module": "support" },
        iconEl("heart", 18),
        h("div", {},
          "Free advice: ",
          h("a", { href: "https://www.budgetberatung.ch", target: "_blank", rel: "noopener" }, "Budgetberatung Schweiz"), " · ",
          h("a", { href: "https://www.schulden.ch", target: "_blank", rel: "noopener" }, "Schuldenberatung Schweiz")))
    : null;

  return h("div", { class: "sp simple-view" }, status, money, todoSection, week, good, help);
}

function details(summary, content, ctx, module) {
  const el = h("details", { class: "more-details" }, h("summary", {}, summary), content);
  el.addEventListener("toggle", () => el.open && ctx.track("expand", { module, detail: true }));
  return el;
}
