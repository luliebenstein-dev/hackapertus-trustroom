// Top spend (simple): where most of last month's everyday money went, top three categories.
// From facts.categories.last_month; fixed costs (rent, taxes, insurance, instalments) are left out.
import { registerPiece } from "../puzzle.js";
import { chf, h } from "../util.js";

export const FIXED = new Set(["Housing & energy", "Taxes", "Health & insurance", "Instalments & credit", "Savings & investments", "Transfers to own accounts"]);

registerPiece("top_spend", (ctx) => {
  const c = ctx.facts.categories.last_month;
  const rows = c.rows.filter((r) => !FIXED.has(r.category)).sort((a, b) => b.total - a.total).slice(0, 3);
  const max = rows[0]?.total || 1;
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, rows.length ? `Most of your everyday money went to ${rows[0].category.toLowerCase()}: ${chf(rows[0].total, { round: true })} (${c.label}).` : "No everyday spending last month."),
      h("ul", { class: "pc-hbars" }, rows.map((r, i) => h("li", {},
        h("span", {}, r.category), h("span", { class: "num" }, chf(r.total, { round: true })),
        h("span", { class: "pc-hbar" }, h("span", { class: i ? "pc-c4" : "pc-c1", style: { width: `${(r.total / max) * 100}%` } })))))),
    trace: rows[0] ? { label: `Show the ${rows[0].count} bookings`, path: rows[0].path } : null,
  };
});
