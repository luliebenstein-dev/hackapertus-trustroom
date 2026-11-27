// Category mix over time (advanced): each month's spending as 100%, split into the six biggest categories,
// over the last 12 full months (facts.months[].by_cat).
import { registerPiece } from "../puzzle.js";
import { h, month, pct } from "../util.js";
import { PAL, svgOpen, txt } from "./plot.js";

const COLORS = [PAL.c1, PAL.c2, PAL.c4, PAL.c5, "#8C6C88", "#7F9A5C", PAL.c3];

registerPiece("category_share", (ctx) => {
  const ms = ctx.facts.months.filter((m) => !m.partial).slice(-12), tot = {};
  ms.forEach((m) => Object.entries(m.by_cat || {}).forEach(([c, v]) => { tot[c] = (tot[c] || 0) + v; }));
  const top = Object.keys(tot).sort((a, b) => tot[b] - tot[a]).slice(0, 6), keys = [...top, "Other"];
  const W = 600, H = 230, L = 40, R = W - 10, T = 10, B = H - 24, band = (R - L) / ms.length;
  let svg = svgOpen(W, H, "Spending mix per month");
  [0, 0.5, 1].forEach((v) => { svg += txt(L - 6, B - v * (B - T) + 4, pct(v), { anchor: "end" }); });
  ms.forEach((m, i) => {
    const sum = Object.values(m.by_cat || {}).reduce((s, v) => s + v, 0) || 1; let acc = 0;
    keys.forEach((k, ki) => {
      const v = k === "Other" ? Object.entries(m.by_cat || {}).filter(([c]) => !top.includes(c)).reduce((s, [, x]) => s + x, 0) : (m.by_cat || {})[k] || 0;
      const hgt = (v / sum) * (B - T);
      svg += `<rect x="${L + band * i + 2}" y="${B - acc - hgt}" width="${band - 4}" height="${hgt}" fill="${COLORS[ki]}"><title>${month(m.month, { year: true })} · ${k}: ${pct(v / sum)}</title></rect>`;
      acc += hgt;
    });
    if (i % 2 === 0) svg += txt(L + band * i + band / 2, H - 8, month(m.month, { year: true }));
  });
  svg += "</svg>";
  return {
    body: h("div", {},
      h("div", { class: "pc-plot", html: svg }),
      h("div", { class: "pc-legend small" }, keys.map((k, i) => h("span", {}, h("i", { class: "pc-sw", style: { background: COLORS[i] } }), k)))),
    trace: { label: "Spending by category", path: "/movements?direction=debit" },
  };
});
