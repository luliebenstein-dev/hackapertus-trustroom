// Mortgage ladder (detailed): each tranche on a time line until it has to be renewed, with rate and interest
// per year (facts.loans.tranches).
import { registerPiece } from "../puzzle.js";
import { chf, h, month } from "../util.js";
import { PAL, svgOpen, txt } from "./plot.js";

registerPiece("loan_maturity", (ctx) => {
  const l = ctx.facts.loans, ts = [...l.tranches].sort((a, b) => a.months_to_maturity - b.months_to_maturity);
  const maxM = Math.max(...ts.map((t) => t.months_to_maturity), 12), W = 600, L = 150, R = W - 20, rowH = 38, H = 40 + ts.length * rowH;
  const x = (m) => L + (m / maxM) * (R - L);
  let svg = svgOpen(W, H, "Mortgage tranches until renewal");
  for (let y = 0; y <= maxM; y += 12) svg += `<line x1="${x(y)}" x2="${x(y)}" y1="18" y2="${H - 6}" stroke="${PAL.grid}"/>` + txt(x(y), 12, y ? `+${y / 12}y` : "today");
  ts.forEach((t, i) => {
    const y = 30 + i * rowH, soon = t.months_to_maturity <= 6;
    svg += txt(L - 10, y + 14, `${t.rate.toFixed(2)}% · ${t.rate_type}`, { anchor: "end", fill: PAL.ink });
    svg += `<rect x="${L}" y="${y + 2}" width="${Math.max(x(t.months_to_maturity) - L, 3)}" height="18" rx="4" fill="${soon ? PAL.c2 : PAL.c4}"/>`;
    svg += txt(Math.min(x(t.months_to_maturity) + 6, R - 70), y + 15, `${(t.balance / 1000).toFixed(0)}k · ${month(t.maturity_date.slice(0, 7), { year: true })}`, { anchor: "start", fill: PAL.ink });
  });
  svg += "</svg>";
  return {
    body: h("div", {},
      h("div", { class: "pc-plot", html: svg }),
      h("div", { class: "pc-scroll" }, h("table", { class: "pc-table" },
        h("thead", {}, h("tr", {}, ["Tranche", "Balance", "Interest/yr", "Renews"].map((t, i) => h("th", { class: i ? "num" : "" }, t)))),
        h("tbody", {}, ts.map((t) => h("tr", {}, h("td", {}, t.product, h("div", { class: "muted small" }, `${t.rate.toFixed(2)}% ${t.rate_type}`)), h("td", { class: "num" }, chf(t.balance, { round: true })),
          h("td", { class: "num" }, chf(t.annual_interest, { round: true })), h("td", { class: "num" }, month(t.maturity_date.slice(0, 7), { year: true }))))),
        h("tfoot", {}, h("tr", { class: "total" }, h("td", {}, "Total"), h("td", { class: "num" }, chf(l.total, { round: true })), h("td", { class: "num" }, chf(l.annual_interest, { round: true })), h("td"))))),
      h("p", { class: "muted small" }, `Loan-to-value ${l.loan_to_value_pct}%. Interest booked last year: ${chf(l.interest_last_year, { round: true })}.`)),
    trace: { label: "Open loans", path: l.path },
  };
});
