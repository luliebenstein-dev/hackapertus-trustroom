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

  const fact = (label, value, sub, path) => h(path ? "button" : "div", { class: `cv-fact${path ? " linked" : ""}`, type: path ? "button" : null,
    onclick: path ? go(path) : null, title: path ? "Show the details" : null },
    h("span", { class: "cv-fact-label" }, label), h("b", { class: `cv-fact-value${typeof value === "string" && value.startsWith("−") ? " neg" : ""}` }, value),
    sub ? h("span", { class: "cv-fact-sub" }, sub) : null);

  const situation = h("section", { class: "cv-card cv-situation" },
    h("h3", { class: "cv-h" }, "Where you stand"),
    h("div", { class: "cv-facts" },
      f.payday && ml.until ? fact("Left until payday", chf(ml.after_bills, { round: true }),
        `after all scheduled bills · ${ml.days} days`, own?.path) : null,
      f.payday ? fact("Next salary", day(f.payday.next_date), `in ${daysUntil(f.payday.next_date, f.today)} days`) : null,
      next ? fact("Next payment", chf(next.amount, { round: next.amount >= 100 }), `${next.payee} · ${day(next.due_date)}`, "/payments?tab=pending") : null));

  const today = first
    ? h("section", { class: "cv-card cv-today" },
        h("div", { class: "cv-kicker urgent" }, "Today"),
        h("h3", { class: "cv-today-title" }, first.title),
        first.step ? h("p", { class: "cv-step" }, first.step,
          first.effort ? h("span", { class: "cv-effort" }, iconEl("clock", 12), ` about ${first.effort}`) : null) : null,
        first.action ? h("button", { class: "btn btn-primary", type: "button", onclick: () => act(first) }, first.action.label, iconEl("arrow", 15)) : null,
        open.length > 1 ? h("p", { class: "cv-later" }, `The other ${open.length - 1} point${open.length > 2 ? "s are" : " is"} saved in your TrustRoom and can wait.`) : null)
    : null;  // nothing urgent: the line at the top says so, no second card repeating it

  const inOrder = fine.length ? h("section", { class: "cv-card cv-fine" },
    h("h3", { class: "cv-h" }, "Already in order"),
    h("ul", {}, fine.slice(0, 3).map((a) => h("li", {}, iconEl("check", 15), h("span", {}, a.title))))) : null;

  // Free counselling where it fits (money is tight, or something is urgent); the bank's own contact always.
  const counselling = Boolean(f.flags?.tight_budget || first);
  const people = h("section", { class: "cv-card cv-help" },
    h("h3", { class: "cv-h" }, "Talk to someone"),
    h("ul", { class: "cv-people" },
      advisor.phone ? h("li", {},
        h("div", {}, h("b", {}, advisor.name || "Your bank"), h("span", {}, "Your contact at the bank")),
        h("a", { class: "btn btn-ghost btn-small", href: `tel:${advisor.phone.replace(/\s/g, "")}` }, iconEl("phone", 14), advisor.phone)) : null,
      counselling ? h("li", {},
        h("div", {}, h("b", {}, "Budgetberatung Schweiz"), h("span", {}, "Free help with the household budget")),
        h("a", { class: "btn btn-ghost btn-small", href: "https://www.budgetberatung.ch", target: "_blank", rel: "noopener" }, "Website", iconEl("arrow", 13))) : null,
      counselling ? h("li", {},
        h("div", {}, h("b", {}, "Schuldenberatung Schweiz"), h("span", {}, "Free and confidential, also when bills pile up")),
        h("a", { class: "btn btn-ghost btn-small", href: "https://www.schulden.ch", target: "_blank", rel: "noopener" }, "Website", iconEl("arrow", 13))) : null));

  return h("div", { class: "calm-view cv" },
    h("div", { class: "cv-head" },
      h("div", { class: "cv-eyebrow" }, iconEl("shield", 13), "Calm view · only what matters now"),
      h("p", { class: "cv-lead" }, ctx.narrative?.text || h("span", { class: "skeleton" }, " "))),
    situation,
    today,
    inOrder,
    people,
    h("div", { class: "cv-actions" },
      h("button", { class: "btn btn-ghost", type: "button", onclick: ctx.openChat }, iconEl("chat", 15), "Ask a question"),
      h("button", { class: "btn btn-primary", type: "button", onclick: ctx.onExit }, "Back to my TrustRoom")),
    h("p", { class: "cv-foot" }, "Would a simpler TrustRoom help every day? ",
      h("button", { class: "link", type: "button", onclick: ctx.onCalmer }, "Keep it simpler from now on"),
      " (you can change it back any time)."));
}
