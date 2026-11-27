// Income trend (balanced): money coming in per month over the last 12 full months, with the average.
import { barChart } from "../charts.js";
import { registerPiece } from "../puzzle.js";
import { chf, h, month } from "../util.js";

registerPiece("income_trend", (ctx) => {
  const ms = ctx.facts.months.filter((m) => !m.partial).slice(-12);
  const avg = ms.reduce((s, m) => s + m.income, 0) / Math.max(ms.length, 1);
  const lo = ms.reduce((a, m) => (m.income < a.income ? m : a), ms[0]);
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, `About ${chf(avg, { round: true })} comes in per month. Lowest: ${month(lo.month, { year: true, long: true })} (${chf(lo.income, { round: true })}).`),
      barChart({ labels: ms.map((m) => month(m.month, { year: true })), series: [{ name: "Income", color: "#1F5C55", values: ms.map((m) => m.income) }], height: 170, tipFmt: (v) => chf(v, { round: true }) })),
    trace: { label: "Money in", path: "/movements?direction=credit" },
  };
});
