// Goal pace: today's pace vs. the plan vs. the customer's own date, side by side (car, trip, home, …).
// All amounts and months come from facts.dream (insights.plan_goal).
import { registerPiece } from "../puzzle.js";
import { chf, h, month } from "../util.js";

const when = (ym) => (ym ? month(ym, { year: true, long: true }) : "not reachable");

registerPiece("goal_pace", (ctx) => {
  const d = ctx.facts.dream;
  const lateNow = d.target_date && d.eta_current && d.eta_current > d.target_date;
  const row = (label, perMonth, eta, cls) => h("div", { class: `pc-pace-row ${cls}` },
    h("span", { class: "pc-pace-label" }, label),
    h("span", { class: "num" }, perMonth === null ? "–" : `${chf(perMonth, { round: true })} / month`),
    h("b", { class: "num" }, eta));
  return {
    body: h("div", { class: "pc-pace" },
      h("p", { class: "pc-lead" }, lateNow
        ? `At today's pace “${d.name}” arrives in ${when(d.eta_current)}, later than you wanted.`
        : `You're on track for “${d.name}”.`),
      row("Today's pace", d.capacity, when(d.eta_current), "now"),
      row("With the plan", d.plan_capacity, when(d.eta_plan), "plan"),
      d.target_date ? row("Your date", d.required_per_month, when(d.target_date), "target") : null,
      ctx.mode !== "simple" ? h("p", { class: "muted small" }, `Today's pace = average of the last 12 months after pillar 3a. Saved so far: ${chf(d.saved)} of ${chf(d.target, { round: true })}.`) : null,
      h("button", { class: "btn btn-ghost btn-small", type: "button", "data-compose": JSON.stringify({ piece: "dream" }) }, "See the plan")),
    trace: d.account_path ? { label: `Open ${d.account_name}`, path: d.account_path } : null,
  };
});
