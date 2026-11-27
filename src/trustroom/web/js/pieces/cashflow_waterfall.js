// Cash-flow waterfall (advanced): last full month from income, step by step through each spending category,
// to what was left (facts.months[].by_cat).
import { registerPiece } from "../puzzle.js";
import { chf, h, month, short } from "../util.js";
import { PAL, svgOpen, txt } from "./plot.js";

registerPiece("cashflow_waterfall", (ctx) => {
  const m = ctx.facts.months.filter((x) => !x.partial).slice(-1)[0];
  const cats = Object.entries(m.by_cat || {}).sort((a, b) => b[1] - a[1]);
  const top = cats.slice(0, 7), rest = cats.slice(7).reduce((s, [, v]) => s + v, 0);
  const steps = [["Income", m.income, "in"], ...top.map(([c, v]) => [c, -v, "out"]), ...(rest ? [["The rest", -rest, "out"]] : []), ["Left", m.income - m.spending, "end"]];
  const W = 600, H = 250, L = 46, R = W - 10, T = 14, B = H - 60;
  let run = 0; const bars = steps.map(([label, v, kind]) => { const from = kind === "end" ? 0 : run; const to = kind === "end" ? v : run + v; if (kind !== "end") run = to; return { label, v, kind, from, to }; });
  const all = bars.flatMap((b) => [b.from, b.to]); const lo = Math.min(0, ...all), hi = Math.max(...all);
  const y = (v) => B - ((v - lo) / (hi - lo || 1)) * (B - T), band = (R - L) / bars.length;
  let svg = svgOpen(W, H, `Cash flow ${month(m.month, { long: true })}`);
  svg += `<line x1="${L}" x2="${R}" y1="${y(0)}" y2="${y(0)}" stroke="${PAL.muted}"/>`;
  bars.forEach((b, i) => {
    const x0 = L + band * i + band * 0.15, w = band * 0.7, color = b.kind === "in" ? PAL.c1 : b.kind === "end" ? (b.v >= 0 ? PAL.c4 : PAL.red) : PAL.c2;
    svg += `<rect x="${x0}" y="${Math.min(y(b.from), y(b.to))}" width="${w}" height="${Math.max(Math.abs(y(b.from) - y(b.to)), 1)}" fill="${color}"><title>${b.label}: ${chf(b.v, { round: true, sign: true })}</title></rect>`;
    if (i < bars.length - 1 && b.kind !== "end") svg += `<line x1="${x0 + w}" x2="${x0 + band}" y1="${y(b.to)}" y2="${y(b.to)}" stroke="${PAL.muted}" stroke-dasharray="2 2"/>`;
    svg += txt(x0 + w / 2, Math.min(y(b.from), y(b.to)) - 4, (b.v > 0 && b.kind !== "out" ? "" : "") + short(b.v), { size: 10, fill: PAL.ink });
    const words = b.label.split(" ");
    svg += txt(x0 + w / 2, B + 16, words[0], { size: 10 }) + (words.length > 1 ? txt(x0 + w / 2, B + 28, words.slice(1).join(" ").slice(0, 14), { size: 10 }) : "");
  });
  svg += "</svg>";
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, `${month(m.month, { year: true, long: true })}: ${chf(m.income, { round: true })} came in, ${chf(m.spending, { round: true })} went out, ${chf(m.income - m.spending, { round: true, sign: true })} left.`),
      h("div", { class: "pc-plot", html: svg })),
    trace: m.movements_path ? { label: "That month's payments", path: m.movements_path } : null,
  };
});
