// Balance forecast (balanced): the salary account day by day until payday, extrapolated from today's balance,
// the scheduled bills on their due dates and the usual everyday spending per day (all from facts.money_left).
import { registerPiece } from "../puzzle.js";
import { chf, day, h } from "../util.js";
import { trendPlot } from "./plot.js";

registerPiece("balance_forecast", (ctx) => {
  const f = ctx.facts, ml = f.money_left;
  const start = new Date(`${f.today}T12:00:00`);
  const iso = (i) => new Date(start.getTime() + i * 864e5).toISOString().slice(0, 10);
  let bal = ml.balance, low = { v: bal, d: f.today };
  const labels = [], line = [];
  for (let i = 0; i <= ml.days; i++) {
    const d = iso(i);
    if (i > 0) bal -= ml.typical_everyday_per_day;
    bal -= ml.bills.filter((b) => b.due_date === d).reduce((s, b) => s + b.amount, 0);
    labels.push(day(d, { weekday: false })); line.push(bal);
    if (bal < low.v) low = { v: bal, d };
  }
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, low.v < 0
        ? `If you spend as usual, the ${ml.account_name} goes below zero around ${day(low.d)}.`
        : `If you spend as usual, the ${ml.account_name} stays above zero until payday; lowest point about ${chf(low.v, { round: true })}.`),
      h("div", { class: "pc-plot fit", html: trendPlot({ labels, actual: [], projected: line, zero: true, label: "Expected balance until payday", width: 380 }) }),
      h("div", { class: "pc-legend small" }, h("span", {}, h("i", { class: "pc-sw pc-c2" }), "Expected balance (extrapolated)"), h("span", { class: "muted" }, "red line = zero")),
      h("p", { class: "muted small" }, `${ml.bills.length} scheduled bills on their dates + about ${chf(ml.typical_everyday_per_day, { round: true })} a day (last 90 days). An estimate, not a promise.`)),
    trace: { label: "Scheduled payments", path: "/payments?tab=pending" },
  };
});
