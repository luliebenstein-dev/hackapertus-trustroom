// Depot split: how much of the depot is the opening value, the customer's own buys, and the market.
// From facts.portfolio.series (value and paid-in per month); the browser only subtracts.
import { registerPiece } from "../puzzle.js";
import { chf, h, month } from "../util.js";

registerPiece("depot_split", (ctx) => {
  const p = ctx.facts.portfolio, s = p.series;
  const first = s[0], last = s[s.length - 1];
  const opening = first.invested, buys = last.invested - first.invested, market = last.value - last.invested;
  const total = last.value;
  const part = (v) => `${Math.max(v / total, 0) * 100}%`;
  const since = month(first.date.slice(0, 7), { year: true, long: true });
  const rows = [["Value at the start", opening, "pc-c3"], ["Your buys since", buys, "pc-c2"], ["Market (the rest)", market, "pc-c1"]];
  return {
    body: h("div", { class: "pc-split" },
      h("p", { class: "pc-lead" }, `Of the growth since ${since}, ${chf(buys, { round: true })} is your own money and ${chf(market, { round: true, sign: true })} came from the market.`),
      h("div", { class: "pc-split-bar", role: "img", "aria-label": `Start ${chf(opening, { round: true })}, buys ${chf(buys, { round: true })}, market ${chf(market, { round: true })}` },
        rows.map(([, v, c]) => (v > 0 ? h("span", { class: c, style: { width: part(v) } }) : null))),
      h("table", { class: "pc-table" }, h("tbody", {},
        rows.map(([label, v, c]) => h("tr", {}, h("td", {}, h("i", { class: `pc-sw ${c}` }), label), h("td", { class: "num" }, chf(v, { round: true, sign: label !== rows[0][0] })))),
        h("tr", { class: "total" }, h("td", {}, `Value, ${month(last.date.slice(0, 7), { year: true, long: true })}`), h("td", { class: "num" }, chf(total, { round: true }))))),
      h("p", { class: "muted small" }, "Facts, not investment advice.")),
    trace: { label: "Open portfolio", path: p.path },
  };
});
