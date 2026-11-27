// Savings rate (advanced): share of income kept, month by month over 24 months, with a 3-month rolling average
// and the overall average (facts.months).
import { registerPiece } from "../puzzle.js";
import { h, month, pct } from "../util.js";
import { edge, PAL, svgOpen, txt } from "./plot.js";

registerPiece("savings_rate", (ctx) => {
  const ms = ctx.facts.months.filter((m) => !m.partial).slice(-24), rates = ms.map((m) => (m.income ? (m.income - m.spending) / m.income : 0));
  const avg = rates.reduce((s, r) => s + r, 0) / Math.max(rates.length, 1);
  const roll = rates.map((_, i) => { const w = rates.slice(Math.max(0, i - 2), i + 1); return w.reduce((s, r) => s + r, 0) / w.length; });
  const W = 600, H = 220, L = 44, R = W - 10, T = 12, B = H - 26;
  const lo = Math.min(-0.2, ...rates), hi = Math.max(0.4, ...rates), y = (v) => B - ((v - lo) / (hi - lo)) * (B - T);
  const band = (R - L) / rates.length, x = (i) => L + band * i + band / 2;
  let svg = svgOpen(W, H, "Savings rate per month");
  [lo, 0, hi].forEach((v) => { svg += `<line x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke="${v === 0 ? PAL.muted : PAL.grid}"/>` + txt(L - 6, y(v) + 4, pct(v), { anchor: "end" }); });
  rates.forEach((r, i) => { svg += `<rect x="${x(i) - band * 0.35}" y="${Math.min(y(r), y(0))}" width="${band * 0.7}" height="${Math.abs(y(r) - y(0))}" fill="${r >= 0 ? PAL.c4 : PAL.red}" opacity="0.85"><title>${month(ms[i].month, { year: true })}: ${pct(r)}</title></rect>`; });
  svg += `<path d="${roll.map((r, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(r).toFixed(1)}`).join("")}" fill="none" stroke="${PAL.c1}" stroke-width="2.4"/>`;
  svg += `<line x1="${L}" x2="${R}" y1="${y(avg)}" y2="${y(avg)}" stroke="${PAL.c2}" stroke-dasharray="5 4"/>`;
  ms.forEach((m, i) => { if (i % 3 === 0) svg += txt(x(i), H - 8, month(m.month, { year: true }), { anchor: i === 0 ? "start" : "middle" }); });
  svg += "</svg>";
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, `On average you keep ${pct(avg)} of your income. Last 3 months: ${pct(roll[roll.length - 1])}.`),
      h("div", { class: "pc-plot", html: svg }),
      h("div", { class: "pc-legend small" }, h("span", {}, h("i", { class: "pc-sw pc-c4" }), "Month"), h("span", {}, h("i", { class: "pc-sw pc-c1" }), "3-month average"), h("span", {}, h("i", { class: "pc-sw pc-c2" }), `Average ${pct(avg)}`), h("span", {}, h("i", { class: "pc-sw pc-neg" }), "Spent more than came in"))),
    trace: { label: "Money in and out", path: "/movements" },
  };
});
