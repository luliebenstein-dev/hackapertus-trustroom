// Alert box: the one most important open point as a big card with one button (design system: ActionCard).
// Simple view first; in balanced/detailed it stays compact. Numbers and texts come from facts.alerts.
// Every 🔴/🟡 shows its one next step and the effort (spec §4); free counselling opens as an external link.
import { registerPiece } from "../puzzle.js";
import { h, icon, iconEl } from "../util.js";

const RANK = { urgent: 0, attention: 1, info: 2 };
const PILL = { urgent: ["Act now", "alert"], attention: ["Look into this", "eye"], info: ["Good to know", "info"] };

export const topAlert = (facts) =>
  (facts.alerts || []).filter((a) => a.severity in RANK).sort((a, b) => RANK[a.severity] - RANK[b.severity])[0] || null;

registerPiece("alert_box", (ctx) => {
  const a = topAlert(ctx.facts);
  if (!a) return { body: h("p", { class: "muted" }, "Nothing needs your attention right now.") };
  const [label, ic] = PILL[a.severity];
  const others = (ctx.facts.alerts || []).filter((x) => x !== a && x.severity in RANK).length;
  const go = () => {
    ctx.track("trace", { module: "alert_box" });
    if (a.action.url) window.open(a.action.url, "_blank", "noopener");
    else ctx.nav(a.action.path);
  };
  return {
    body: h("div", { class: `pc-alert sev-${a.severity} ${ctx.mode === "simple" ? "pc-big" : ""}` },
      h("span", { class: "pc-pill", html: `${icon(ic, 14)}<span>${label}</span>` }),
      h("h4", { class: "pc-alert-title" }, a.title),
      h("p", {}, a.why || a.simple),
      a.step ? h("p", { class: "alert-step" }, h("b", {}, "Next step: "), a.step,
        a.effort ? h("span", { class: "effort" }, iconEl("clock", 12), a.effort) : null) : null,
      ctx.mode === "detailed" && a.detail && a.detail !== a.title ? h("p", { class: "muted small" }, a.detail) : null,
      h("div", { class: "pc-actions" },
        a.action ? h("button", { class: "btn btn-primary", type: "button", onclick: go }, a.action.label) : null,
        others ? h("button", { class: "btn btn-ghost", type: "button", "data-compose": JSON.stringify({ piece: "actions" }) },
          `${others} more ${others === 1 ? "point" : "points"}`) : null)),
    trace: a.action?.path ? { label: "Show where this comes from", path: a.action.path } : null,
  };
});
