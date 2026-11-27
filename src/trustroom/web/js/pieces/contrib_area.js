// Paid in vs. market over time (advanced): the depot value month by month, split into what was paid in and
// what the market added or took away (facts.portfolio.series).
import { registerPiece } from "../puzzle.js";
import { chf, h, month, short } from "../util.js";
import { edge, PAL, svgOpen, txt } from "./plot.js";

registerPiece("contrib_area", (ctx) => {
  const s = ctx.facts.portfolio.series, W = 600, H = 220, L = 48, R = W - 10, T = 12, B = H - 26;
  const hi = Math.max(...s.map((p) => Math.max(p.value, p.invested))) * 1.05;
  const x = (i) => L + ((R - L) * i) / (s.length - 1), y = (v) => B - (v / hi) * (B - T);
  const line = (k) => s.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
  let svg = svgOpen(W, H, "Depot value split into paid in and market");
  [0, hi / 2, hi].forEach((v) => { svg += `<line x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke="${PAL.grid}"/>` + txt(L - 6, y(v) + 4, short(v), { anchor: "end" }); });
  svg += `<path d="${line("invested")}L${x(s.length - 1)},${y(0)}L${x(0)},${y(0)}Z" fill="${PAL.c3}"/>`;
  // market part: between paid-in and value (green above, red below)
  svg += `<path d="${line("value")}${s.map((p, i) => `L${x(s.length - 1 - i).toFixed(1)},${y(s[s.length - 1 - i].invested).toFixed(1)}`).join("")}Z" fill="${PAL.c1}" opacity="0.55"/>`;
  svg += `<path d="${line("value")}" fill="none" stroke="${PAL.c1}" stroke-width="2.2"/><path d="${line("invested")}" fill="none" stroke="${PAL.c5}" stroke-width="1.6" stroke-dasharray="5 4"/>`;
  s.forEach((p, i) => { if (i % 6 === 0 || i === s.length - 1) svg += txt(x(i), H - 8, month(p.date.slice(0, 7), { year: true }), { anchor: edge(i, s.length) }); });
  svg += "</svg>";
  const last = s[s.length - 1];
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, `${chf(last.invested, { round: true })} paid in (incl. the start value), ${chf(last.value - last.invested, { round: true, sign: true })} from the market.`),
      h("div", { class: "pc-plot", html: svg }),
      h("div", { class: "pc-legend small" }, h("span", {}, h("i", { class: "pc-sw pc-c3" }), "Paid in"), h("span", {}, h("i", { class: "pc-sw pc-c1" }), "Market on top"), h("span", { class: "muted" }, "Facts, not investment advice"))),
    trace: { label: "Open portfolio", path: ctx.facts.portfolio.path },
  };
});
