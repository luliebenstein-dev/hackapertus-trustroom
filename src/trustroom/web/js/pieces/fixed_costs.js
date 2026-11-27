// Fixed costs (balanced): how much of the income is already spoken for by fixed costs (rent, insurance, taxes,
// instalments), average of the last 3 months (facts.categories.last_3_months and facts.months).
import { registerPiece } from "../puzzle.js";
import { chf, h, pct } from "../util.js";
import { FIXED } from "./top_spend.js";

registerPiece("fixed_costs", (ctx) => {
  const rows = ctx.facts.categories.last_3_months.rows.filter((r) => FIXED.has(r.category)).sort((a, b) => b.monthly_avg - a.monthly_avg);
  const ms = ctx.facts.months.filter((m) => !m.partial).slice(-3);
  const income = ms.reduce((s, m) => s + m.income, 0) / Math.max(ms.length, 1);
  const fixed = rows.reduce((s, r) => s + r.monthly_avg, 0), share = income ? fixed / income : 0;
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, `${pct(share)} of what comes in goes to fixed costs: about ${chf(fixed, { round: true })} a month.`),
      h("div", { class: "pc-split-bar", role: "img", "aria-label": `Fixed costs ${pct(share)} of income` },
        h("span", { class: share > 0.7 ? "pc-neg" : "pc-c5", style: { width: `${Math.min(share, 1) * 100}%` } }), h("span", { class: "pc-c3", style: { width: `${Math.max(1 - share, 0) * 100}%` } })),
      h("table", { class: "pc-table" }, h("tbody", {}, rows.map((r) => h("tr", {}, h("td", {}, r.category), h("td", { class: "num" }, `${chf(r.monthly_avg, { round: true })} / month`))))),
      h("p", { class: "muted small" }, `Average of the last 3 months; income ${chf(income, { round: true })} a month.`)),
    trace: rows[0] ? { label: `Show the ${rows[0].category.toLowerCase()} bookings`, path: rows[0].path } : null,
  };
});
