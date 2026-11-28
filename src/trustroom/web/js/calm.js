// Calm view: for the moment money feels like too much. A quiet, factual page instead of the full room: where they
// stand (money until payday, the next salary, the next payment), the one thing that needs them today with its step,
// what is already in order, and people who can help. No exercises, no talk about feelings: calm comes from clarity.
// Nothing is hidden for good: "Back to my TrustRoom" brings the room back.

import { chf, day, daysUntil, h, iconEl } from "./util.js";

/** ctx: { facts, narrative, nav(path), track(kind, extra), onExit(), onCalmer(), openChat() } */
export function renderCalm(ctx) {
  const f = ctx.facts;
  const open = f.alerts.filter((a) => a.severity === "urgent" || a.severity === "attention");
  const first = open.find((a) => a.severity === "urgent");
  const fine = f.alerts.filter((a) => a.severity === "good");
  const advisor = f.customer?.advisor || {};
  const ml = f.money_left || {};
  const next = (f.upcoming_30 || []).find((u) => !u.to_own_account);
  const go = (path) => () => { ctx.track("calm-act", { module: "calm" }); ctx.nav(path); };
  const act = (a) => {
    ctx.track("calm-act", { module: "calm" });
    if (a.action?.url) window.open(a.action.url, "_blank", "noopener");
    else if (a.action?.path) ctx.nav(a.action.path);
  };
  const own = (f.accounts || []).find((a) => a.account_id === ml.account_id);

  const fact = (label, value, sub, path) => h(path ? "button" : "div", { class: `cq-fact${path ? " linked" : ""}`, type: path ? "button" : null,
    onclick: path ? go(path) : null, title: path ? "Show the details" : null },
    h("span", { class: "cq-fact-label" }, label), h("span", { class: "cq-fact-value" }, value),
    sub ? h("span", { class: "cq-fact-sub" }, sub) : null);

  // The one thing, if there is one: a soft panel with a single action, and the reassurance that the rest can wait.
  const today = first ? h("section", { class: "cq-today" },
    h("span", { class: "cq-label" }, "One thing for today"),
    h("h3", { class: "cq-today-title" }, first.title),
    first.step ? h("p", { class: "cq-step" }, first.step, first.effort ? h("span", { class: "cq-effort" }, ` · about ${first.effort}`) : null) : null,
    h("div", { class: "cq-today-foot" },
      first.action ? h("button", { class: "btn btn-primary", type: "button", onclick: () => act(first) }, first.action.label) : null,
      open.length > 1 ? h("span", { class: "cq-later" }, `The other ${open.length - 1} point${open.length > 2 ? "s" : ""} can wait. They are saved.`) : null)) : null;

  const situation = h("section", { class: "cq-section" },
    h("span", { class: "cq-label" }, "Where you stand"),
    h("div", { class: "cq-facts" },
      f.payday && ml.until ? fact("Left until payday", chf(ml.after_bills, { round: true }), `after all scheduled bills`, own?.path) : null,
      f.payday ? fact("Next salary", day(f.payday.next_date), `in ${daysUntil(f.payday.next_date, f.today)} days`) : null,
      next ? fact("Next payment", chf(next.amount, { round: next.amount >= 100 }), `${next.payee}, ${day(next.due_date)}`, "/payments?tab=pending") : null),
    fine.length ? h("ul", { class: "cq-fine" }, fine.slice(0, 3).map((a) => h("li", {}, iconEl("check", 14), a.title))) : null);

  // Free counselling where it fits (money is tight, or something is urgent); the bank's own contact always.
  const counselling = Boolean(f.flags?.tight_budget || first);
  const person = (name, what, link) => h("li", {}, h("span", { class: "cq-person" }, h("b", {}, name), h("span", {}, what)), link);
  const people = h("section", { class: "cq-section" },
    h("span", { class: "cq-label" }, "If you'd like to talk to someone"),
    h("ul", { class: "cq-people" },
      advisor.phone ? person(advisor.name || "Your bank", "Your contact at the bank",
        h("a", { class: "cq-link", href: `tel:${advisor.phone.replace(/\s/g, "")}` }, advisor.phone)) : null,
      counselling ? person("Budgetberatung Schweiz", "Free help with the household budget",
        h("a", { class: "cq-link", href: "https://www.budgetberatung.ch", target: "_blank", rel: "noopener" }, "budgetberatung.ch")) : null,
      counselling ? person("Schuldenberatung Schweiz", "Free and confidential",
        h("a", { class: "cq-link", href: "https://www.schulden.ch", target: "_blank", rel: "noopener" }, "schulden.ch")) : null));

  return h("div", { class: "calm-view cq" },
    h("p", { class: "cq-eyebrow" }, "Calm view"),
    h("h2", { class: "cq-lead" }, ctx.narrative?.text || h("span", { class: "skeleton" }, " ")),
    today,
    situation,
    people,
    h("div", { class: "cq-actions" },
      h("button", { class: "btn btn-primary", type: "button", onclick: ctx.onExit }, "Back to my TrustRoom"),
      h("button", { class: "link cq-ask", type: "button", onclick: ctx.openChat }, "Ask a question")),
    h("p", { class: "cq-foot" }, "Would a simpler TrustRoom help every day? ",
      h("button", { class: "link", type: "button", onclick: ctx.onCalmer }, "Keep it simpler"),
      ". You can change it back any time."));
}
