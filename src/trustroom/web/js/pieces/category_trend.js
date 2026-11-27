// Category trend (detailed): spending on one kind of thing (eating out, groceries, shopping, …) month by
// month over the last 12 full months, with its average and whether it's going up. From facts.months[].by_cat.
import { barChart } from "../charts.js";
import { registerPiece } from "../puzzle.js";
import { chf, fill, h, month } from "../util.js";
import { FIXED } from "./top_spend.js";

registerPiece("category_trend", (ctx) => {
  const months = ctx.facts.months.filter((m) => !m.partial).slice(-12);
  const totals = {};
  months.forEach((m) => Object.entries(m.by_cat || {}).forEach(([c, v]) => { totals[c] = (totals[c] || 0) + v; }));
  const cats = Object.keys(totals).filter((c) => !FIXED.has(c)).sort((a, b) => totals[b] - totals[a]);
  const rows12 = Object.fromEntries(ctx.facts.categories.last_12_months.rows.map((r) => [r.category, r]));
  const box = h("div");
  const draw = (cat) => {
    const vals = months.map((m) => (m.by_cat || {})[cat] || 0);
    const avg = vals.reduce((s, v) => s + v, 0) / Math.max(vals.length, 1);
    const recent = vals.slice(-3).reduce((s, v) => s + v, 0) / 3;
    const change = avg ? recent / avg - 1 : 0;
    fill(box,
      h("p", { class: "pc-lead" }, `${cat}: about ${chf(avg, { round: true })} a month. The last 3 months were ${Math.abs(change) < 0.1 ? "about the same" : change > 0 ? `${Math.round(change * 100)}% higher` : `${Math.round(-change * 100)}% lower`}.`),
      barChart({ labels: months.map((m) => month(m.month, { year: true })), series: [{ name: cat, color: "#2E6B66", values: vals }], height: 180, tipFmt: (v) => chf(v, { round: true }), highlightLast: false }),
      rows12[cat] ? h("a", { class: "trace", href: "#", onclick: (e) => { e.preventDefault(); ctx.nav(rows12[cat].path); } }, `Show the ${rows12[cat].count} bookings`) : null);
  };
  const pick = h("select", { class: "pc-select", "aria-label": "Category", onchange: (e) => { ctx.track("toggle", { module: "category_trend" }); draw(e.target.value); } },
    cats.map((c) => h("option", { value: c }, c)));
  if (cats.length) draw(cats[0]);
  return { body: h("div", {}, h("label", { class: "pc-select-label small muted" }, "Spending on ", pick), box) };
});
