// "What does it cost, can I afford it, how do I save for it?" — the answer as one card in the chat (app/purchase.py).
// Every figure comes from the bank: prices from the quoted sources, the rest from the customer's own accounts.
//
//   Porsche Panamera                         [Not affordable today]
//   new from CHF 151'200 [1] · used from CHF 17'000 [2]
//   On your accounts  CHF 13'439  ███░░░░░░░░░  short CHF 153'961
//   When you'd have it   at today's pace  ─────────────── Nov 2083
//                        with your plan   ───────── Feb 2046
//                        used, with plan  ──── Jul 2034  ★
//   Your levers  [40% less shopping +CHF 206] …
//   [Make it my goal]  [Used one as my goal]

import { goalLook } from "./goalart.js";
import { h, iconEl } from "./util.js";

/** opts: { onGoal(goal) → Promise, nav(path) } */
export function purchaseCard(c, opts = {}) {
  const theme = goalLook({ name: c.product, kind: c.kind });  // a ship for a cruise, a watch for a Rolex
  const maxMonths = Math.max(...c.routes.map((r) => r.months || 0), 1);
  const goalButton = (offer, label, primary) => offer ? h("button", {
    class: `btn ${primary ? "btn-primary" : "btn-ghost"} btn-small`, type: "button",
    onclick: async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      try {
        await opts.onGoal?.(offer);
        b.replaceChildren(iconEl("check", 14), c.lang === "de" ? " Als Sparziel gespeichert" : " Saved as your goal");
      } catch { b.disabled = false; }
    },
  }, iconEl(primary ? "sparkle" : "plus", 14), ` ${label}`) : null;

  return h("div", { class: `buy v-${c.verdict}`, style: { "--accent": theme.accent || "var(--primary)" } },
    h("div", { class: "buy-head" },
      h("span", { class: "buy-art", html: theme.art }),
      h("div", { class: "buy-title" },
        h("b", {}, c.product),
        h("span", { class: "buy-prices" },
          c.price ? h("span", {}, `${c.price_label} `, h("b", { class: "num" }, c.price), c.price_src ? h("sup", {}, `[${c.price_src}]`) : null) : null,
          c.used_from ? h("span", {}, ` · ${c.lang === "de" ? "gebraucht ab" : "used from"} `, h("b", { class: "num" }, c.used_from), h("sup", {}, `[${c.used_src}]`)) : null)),
      h("span", { class: `buy-pill v-${c.verdict}` }, c.verdict_label)),

    h("div", { class: "buy-have" },
      h("div", { class: "buy-have-row" },
        h("span", { class: "muted" }, c.have_label),
        h("b", { class: "num" }, c.have)),
      h("div", { class: "buy-bar", title: `${Math.round(c.progress * 100)}%` }, h("span", { style: { width: `${Math.max(c.progress * 100, 1.5)}%` } })),
      h("div", { class: "buy-have-row small" },
        h("span", { class: "muted" }, `${c.reserve_label}: `, h("b", { class: "num" }, c.need)),
        c.missing ? h("span", { class: "buy-missing" }, `${c.missing_label} `, h("b", { class: "num" }, c.missing)) : null)),

    c.routes.length ? h("div", { class: "buy-routes" },
      h("div", { class: "buy-label" }, c.routes_label),
      c.routes.map((r) => h("div", { class: `buy-route ${r.best ? "best" : ""}` },
        h("div", { class: "buy-route-name" }, h("span", {}, r.label),
          h("span", { class: "muted num" }, r.price ? [r.price, h("sup", {}, `[${r.price_src}]`)] : null,
            r.price && r.per_month ? " · " : null, r.per_month ? `${r.per_month}${c.lang === "de" ? "/Mt." : "/mo"}` : null)),
        h("div", { class: "buy-track" }, h("span", { style: { width: `${Math.max((r.months / maxMonths) * 100, 4)}%` } })),
        h("div", { class: "buy-when" }, h("b", {}, r.when), h("span", { class: "muted" }, r.span))))) : null,

    c.levers.length ? h("div", { class: "buy-levers" },
      h("div", { class: "buy-label" }, c.levers_label),
      h("div", { class: "buy-lever-list" }, c.levers.map((l) => h("button", {
        class: "buy-lever", type: "button", title: c.lang === "de" ? "Die Buchungen dazu" : "The bookings behind it",
        onclick: () => l.path && opts.nav?.(l.path),
      }, h("span", {}, l.label), h("b", { class: "num" }, l.saving))))) : null,

    c.offer || c.alt_offer ? h("div", { class: "buy-actions" },
      goalButton(c.offer, c.offer_label, true), goalButton(c.alt_offer, c.alt_offer_label, false)) : null,
    h("p", { class: "buy-note muted" }, iconEl("shield", 12), ` ${c.note}`));
}
