// Wealth forecast (detailed): total financial assets over the last 24 months, extrapolated 12 months ahead
// at the average monthly change of the last 12 months (with a band of ± the typical monthly swing).
// From facts.history. An extrapolation, not a forecast of markets.
import { registerPiece } from "../puzzle.js";
import { chf, h, month, short } from "../util.js";
import { trendPlot } from "./plot.js";

const add = (ym, n) => { const y = +ym.slice(0, 4), m = +ym.slice(5, 7) - 1 + n; return `${y + Math.floor(m / 12)}-${String((m % 12) + 1).padStart(2, "0")}`; };

registerPiece("wealth_forecast", (ctx) => {
  const hist = ctx.facts.history.slice(-24), last = hist[hist.length - 1], yearAgo = hist[Math.max(hist.length - 13, 0)];
  const n = hist.length - 1 - hist.indexOf(yearAgo) || 1;
  const step = (last.total - yearAgo.total) / n;
  const diffs = hist.slice(1).map((x, i) => x.total - hist[i].total - step);
  const swing = Math.sqrt(diffs.reduce((s, d) => s + d * d, 0) / Math.max(diffs.length, 1));
  const ahead = 12;
  const labels = [...hist.map((x) => month(x.month, { year: true })), ...Array.from({ length: ahead }, (_, i) => month(add(last.month, i + 1), { year: true }))];
  const actual = [...hist.map((x) => x.total), ...Array(ahead).fill(null)];
  const projected = [...Array(hist.length - 1).fill(null), last.total, ...Array.from({ length: ahead }, (_, i) => last.total + step * (i + 1))];
  const band = [...Array(hist.length - 1).fill(null), [last.total, last.total], ...Array.from({ length: ahead }, (_, i) => {
    const mid = last.total + step * (i + 1), w = swing * Math.sqrt(i + 1); return [mid - w, mid + w]; })];
  const end = last.total + step * ahead;
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, `If the last 12 months continue (${chf(step, { round: true, sign: true })} a month), your assets would be about ${chf(end, { round: true })} in ${month(add(last.month, ahead), { year: true, long: true })}.`),
      h("div", { class: "pc-plot", html: trendPlot({ labels, actual, projected, band, fmt: short, label: "Total assets and extrapolation" }) }),
      h("div", { class: "pc-legend small" }, h("span", {}, h("i", { class: "pc-sw pc-c1" }), "Actual"), h("span", {}, h("i", { class: "pc-sw pc-c2" }), "Extrapolated"), h("span", { class: "muted" }, "band = typical monthly swing")),
      h("p", { class: "muted small" }, "A straight-line extrapolation of your own history: not a market forecast and not investment advice.")),
    trace: { label: "Open accounts", path: "/accounts" },
  };
});
