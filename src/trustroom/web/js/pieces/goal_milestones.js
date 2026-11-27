// Goal milestones: 25 / 50 / 75 / 100 % as steps, each with the month the plan reaches it.
import { registerPiece } from "../puzzle.js";
import { chf, h, icon, month } from "../util.js";

registerPiece("goal_milestones", (ctx) => {
  const d = ctx.facts.dream;
  const next = d.milestones.find((m) => !m.reached);
  return {
    body: h("div", {},
      h("ol", { class: "pc-steps" }, d.milestones.map((m) => h("li", { class: m.reached ? "done" : m === next ? "next" : "" },
        h("span", { class: "pc-step-dot", html: m.reached ? icon("check", 14) : "" }),
        h("b", {}, `${Math.round(m.share * 100)}%`),
        h("span", { class: "num small" }, chf(m.amount, { round: true })),
        h("span", { class: "muted small" }, m.reached ? "reached" : m.plan_month ? month(m.plan_month, { year: true }) : "–")))),
      next ? h("p", { class: "muted small" }, `Next step: ${chf(next.amount, { round: true })}, with the plan in ${next.plan_month ? month(next.plan_month, { year: true, long: true }) : "–"}.`) : h("p", { class: "small" }, "Goal reached.")),
    trace: d.account_path ? { label: `Open ${d.account_name}`, path: d.account_path } : null,
  };
});
