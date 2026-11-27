// Calm mode (the panic button): for the moment money feels like too much. One quiet page instead of the room:
// breathe, the one thing that matters today (with its step and how long it takes), everything else can wait,
// free help and a person to talk to. Nothing is hidden for good: leaving calm mode brings the room back.

import { h, iconEl } from "./util.js";

/** ctx: { facts, narrative, nav(path), track(kind, extra), onExit(), onCalmer(), openChat() } */
export function renderCalm(ctx) {
  const f = ctx.facts;
  const open = f.alerts.filter((a) => a.severity === "urgent" || a.severity === "attention");
  const urgent = open.filter((a) => a.severity === "urgent");
  const first = urgent[0];
  const small = !first ? open.find((a) => a.step) : null; // nothing urgent: at most one optional small step
  const advisor = f.customer?.advisor || {};
  const act = (a) => {
    ctx.track("calm-act", { module: "calm" });
    if (a.action?.url) window.open(a.action.url, "_blank", "noopener");
    else if (a.action?.path) ctx.nav(a.action.path);
  };

  const breathe = h("div", { class: "calm-breathe", "aria-hidden": "true" },
    h("div", { class: "calm-circle" }),
    h("div", { class: "calm-breathe-text" }, h("span", { class: "in" }, "Breathe in"), h("span", { class: "out" }, "Breathe out")));

  const oneThing = first
    ? h("section", { class: "calm-card calm-one" },
        h("div", { class: "calm-label" }, "The one thing for today"),
        h("h3", {}, first.title),
        first.step ? h("p", { class: "calm-step" }, first.step,
          first.effort ? h("span", { class: "effort" }, iconEl("clock", 12), first.effort) : null) : null,
        first.action ? h("button", { class: "btn btn-primary btn-big", onclick: () => act(first) }, first.action.label, iconEl("arrow", 16)) : null,
        open.length > 1 ? h("p", { class: "calm-later" }, iconEl("check", 14), " Everything else can wait. It's all saved for later, nothing gets lost.") : null)
    : h("section", { class: "calm-card calm-one" },
        h("div", { class: "calm-label" }, "Today"),
        h("h3", {}, "Nothing is urgent today."),
        h("p", { class: "calm-step" }, f.alerts.some((a) => a.id === "money-lasts")
          ? "Your bills until payday are covered. You can close this and rest."
          : "You can close this and rest. Everything is saved for later."),
        small ? h("p", { class: "calm-later" }, iconEl("sparkle", 14), ` Only if you feel like it: ${small.step}`,
          small.effort ? h("span", { class: "effort" }, iconEl("clock", 12), small.effort) : null) : null);

  const help = h("section", { class: "calm-card calm-help" },
    h("div", { class: "calm-label" }, iconEl("heart", 14), " You don't have to do this alone"),
    h("ul", {},
      h("li", {}, h("a", { href: "https://www.budgetberatung.ch", target: "_blank", rel: "noopener" }, "Budgetberatung Schweiz"),
        h("span", { class: "muted small" }, " · free help with the household budget")),
      h("li", {}, h("a", { href: "https://www.schulden.ch", target: "_blank", rel: "noopener" }, "Schuldenberatung Schweiz"),
        h("span", { class: "muted small" }, " · free and confidential, also when bills pile up")),
      advisor.phone ? h("li", {}, h("a", { href: `tel:${advisor.phone.replace(/\s/g, "")}` }, advisor.name || "Your bank"),
        h("span", { class: "muted small" }, ` · ${advisor.phone}`)) : null));

  return h("div", { class: "calm-view" },
    breathe,
    h("h2", { class: "calm-title" }, "Take a breath. One thing at a time."),
    h("p", { class: "calm-sentence" }, ctx.narrative?.text || h("span", { class: "skeleton" }, " ")),
    oneThing,
    help,
    h("div", { class: "calm-actions" },
      h("button", { class: "btn btn-ghost btn-big", onclick: ctx.openChat }, iconEl("chat", 16), "Talk to me"),
      h("button", { class: "btn btn-primary btn-big", onclick: ctx.onExit }, "I feel better, back to my TrustRoom")),
    h("p", { class: "calm-foot muted small" },
      "Would a calmer TrustRoom help every day? ",
      h("button", { class: "link", onclick: ctx.onCalmer }, "Keep it calmer from now on"),
      " (you can change it back any time)."));
}

