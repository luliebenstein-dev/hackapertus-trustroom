// Renewal scenarios (expert): what the next mortgage tranche to renew would cost per year at different interest
// rates, compared with today. Pure arithmetic on facts.loans (balance × rate); scenarios, not offers or forecasts.
import { registerPiece } from "../puzzle.js";
import { chf, h, month } from "../util.js";
import { PAL, svgOpen, txt } from "./plot.js";

const RATES = [0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5];

registerPiece("rate_sensitivity", (ctx) => {
  const t = [...ctx.facts.loans.tranches].sort((a, b) => a.months_to_maturity - b.months_to_maturity)[0];
  const today = t.balance * t.rate / 100, costs = RATES.map((r) => t.balance * r / 100);
  const W = 600, H = 200, L = 60, R = W - 10, T = 14, B = H - 30, hi = Math.max(...costs) * 1.1, band = (R - L) / RATES.length;
  const y = (v) => B - (v / hi) * (B - T);
  let svg = svgOpen(W, H, "Interest per year at different renewal rates");
  svg += `<line x1="${L}" x2="${R}" y1="${y(today)}" y2="${y(today)}" stroke="${PAL.ink}" stroke-dasharray="5 4"/>` + txt(R, y(today) - 6, `today ${t.rate.toFixed(2)}%: ${Math.round(today).toLocaleString("de-CH")}`, { anchor: "end", fill: PAL.ink, size: 10 });
  costs.forEach((c, i) => {
    const x0 = L + band * i + band * 0.2, w = band * 0.6;
    svg += `<rect x="${x0}" y="${y(c)}" width="${w}" height="${B - y(c)}" rx="3" fill="${c > today ? PAL.c2 : PAL.c4}"/>`;
    svg += txt(x0 + w / 2, y(c) - 5, `${Math.round(c / 100) / 10}k`, { size: 10, fill: PAL.ink }) + txt(x0 + w / 2, B + 16, `${RATES[i].toFixed(2)}%`);
  });
  svg += "</svg>";
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, `${t.product}, ${chf(t.balance, { round: true })}, renews in ${month(t.maturity_date.slice(0, 7), { year: true, long: true })}. Every 0.25 percentage points cost about ${chf(t.balance * 0.0025, { round: true })} a year.`),
      h("div", { class: "pc-plot", html: svg }),
      h("p", { class: "muted small" }, "Balance × rate, per year. Scenarios to compare offers with, not offers or rate forecasts.")),
    trace: { label: "Open the tranche", path: t.path },
  };
});
