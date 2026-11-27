// Drawdown (expert): how far the depot fell below its previous high, month by month, and the largest fall.
// Value from facts.portfolio.series; contributions are taken out first, so buying more doesn't hide a fall
// (market value index = value / paid in).
import { registerPiece } from "../puzzle.js";
import { h, month, pct } from "../util.js";
import { edge, PAL, svgOpen, txt } from "./plot.js";

registerPiece("drawdown", (ctx) => {
  const s = ctx.facts.portfolio.series, idx = s.map((p) => (p.invested ? p.value / p.invested : 1));
  let peak = idx[0]; const dd = idx.map((v) => { peak = Math.max(peak, v); return v / peak - 1; });
  const worst = dd.reduce((a, v, i) => (v < a.v ? { v, i } : a), { v: 0, i: 0 });
  const W = 600, H = 190, L = 44, R = W - 10, T = 12, B = H - 26, lo = Math.min(worst.v * 1.2, -0.05);
  const x = (i) => L + ((R - L) * i) / (s.length - 1), y = (v) => T + (v / lo) * (B - T);
  let svg = svgOpen(W, H, "Drawdown of the depot");
  [0, lo / 2, lo].forEach((v) => { svg += `<line x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke="${PAL.grid}"/>` + txt(L - 6, y(v) + 4, pct(v), { anchor: "end" }); });
  svg += `<path d="M${x(0)},${y(0)}${dd.map((v, i) => `L${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("")}L${x(s.length - 1)},${y(0)}Z" fill="${PAL.red}" opacity="0.18"/>`;
  svg += `<path d="${dd.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("")}" fill="none" stroke="${PAL.red}" stroke-width="2"/>`;
  if (worst.v < 0) svg += `<circle cx="${x(worst.i)}" cy="${y(worst.v)}" r="4" fill="${PAL.red}"/>` + txt(x(worst.i), y(worst.v) + 16, pct(worst.v, 1), { fill: PAL.red, weight: 700 });
  s.forEach((p, i) => { if (i % 6 === 0 || i === s.length - 1) svg += txt(x(i), H - 8, month(p.date.slice(0, 7), { year: true }), { anchor: edge(i, s.length) }); });
  svg += "</svg>";
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, worst.v < 0 ? `Largest fall from a previous high: ${pct(worst.v, 1)} (${month(s[worst.i].date.slice(0, 7), { year: true, long: true })}). Today: ${pct(dd[dd.length - 1], 1)}.` : "The depot never fell below a previous high in this period."),
      h("div", { class: "pc-plot", html: svg }),
      h("p", { class: "muted small" }, "Measured on value ÷ paid in, so new buys don't hide a fall. Past values, not a forecast; not investment advice.")),
    trace: { label: "Open portfolio", path: ctx.facts.portfolio.path },
  };
});
