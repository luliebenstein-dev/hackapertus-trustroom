// Spending heatmap (expert): every spending category × the last 12 full months, coloured by how far each cell
// is from that category's own average. Shows seasonal patterns and outliers at a glance (facts.months[].by_cat).
import { registerPiece } from "../puzzle.js";
import { chf, h, month } from "../util.js";
import { PAL, svgOpen, txt } from "./plot.js";

registerPiece("spending_heatmap", (ctx) => {
  const ms = ctx.facts.months.filter((m) => !m.partial).slice(-12), tot = {};
  ms.forEach((m) => Object.entries(m.by_cat || {}).forEach(([c, v]) => { tot[c] = (tot[c] || 0) + v; }));
  const cats = Object.keys(tot).sort((a, b) => tot[b] - tot[a]).slice(0, 12);
  const W = 600, L = 170, R = W - 60, T = 22, rowH = 20, H = T + cats.length * rowH + 8, cw = (R - L) / ms.length;
  let svg = svgOpen(W, H, "Spending per category and month compared with each category's average");
  ms.forEach((m, i) => { if (i % 2 === 0) svg += txt(L + cw * i + cw / 2, 14, month(m.month, { year: true }), { size: 10 }); });
  svg += txt(R + 30, 14, "avg/mo", { size: 10 });
  cats.forEach((c, r) => {
    const vals = ms.map((m) => (m.by_cat || {})[c] || 0), avg = tot[c] / ms.length, y = T + r * rowH;
    svg += txt(L - 8, y + 14, c.length > 26 ? `${c.slice(0, 25)}…` : c, { anchor: "end", fill: PAL.ink });
    vals.forEach((v, i) => {
      const d = avg ? v / avg - 1 : 0, a = Math.min(Math.abs(d), 1);
      const fill = d >= 0 ? `rgba(201,138,27,${(0.12 + a * 0.85).toFixed(2)})` : `rgba(46,107,102,${(0.12 + a * 0.85).toFixed(2)})`;
      svg += `<rect x="${L + cw * i + 1}" y="${y + 1}" width="${cw - 2}" height="${rowH - 2}" rx="3" fill="${fill}"><title>${c} · ${month(ms[i].month, { year: true })}: ${chf(v, { round: true })} (${d >= 0 ? "+" : ""}${Math.round(d * 100)}% vs. average)</title></rect>`;
    });
    svg += txt(R + 30, y + 14, Math.round(avg).toLocaleString("de-CH"), { size: 10, fill: PAL.ink });
  });
  svg += "</svg>";
  return {
    body: h("div", {},
      h("div", { class: "pc-plot", html: svg }),
      h("div", { class: "pc-legend small" }, h("span", {}, h("i", { class: "pc-sw pc-c1" }), "below the category's average"), h("span", {}, h("i", { class: "pc-sw pc-c2" }), "above it"), h("span", { class: "muted" }, "darker = further away; hover a cell for the amount"))),
    trace: { label: "Spending by category", path: "/movements?direction=debit" },
  };
});
