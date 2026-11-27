// Year compare (detailed): income, spending, what was kept and the savings rate per calendar year,
// added up from facts.months (the current year so far is marked).
import { registerPiece } from "../puzzle.js";
import { h, pct, short } from "../util.js";

registerPiece("year_compare", (ctx) => {
  const by = {};
  ctx.facts.months.forEach((m) => {
    const y = m.month.slice(0, 4);
    by[y] ??= { year: y, income: 0, spending: 0, n: 0, last: m.month };
    by[y].income += m.income; by[y].spending += m.spending; by[y].n += 1; by[y].last = m.month;
  });
  const years = Object.values(by).sort((a, b) => b.year.localeCompare(a.year));
  return {
    body: h("div", {},
      h("div", { class: "pc-scroll" }, h("table", { class: "pc-table" },
        h("thead", {}, h("tr", {}, ["Year", "In", "Out", "Kept", "Rate"].map((t, i) => h("th", { class: i ? "num" : "" }, t)))),
        h("tbody", {}, years.map((y) => {
          const kept = y.income - y.spending;
          return h("tr", {},
            h("td", {}, y.year, y.n < 12 ? h("span", { class: "muted small" }, ` (${y.n} mo.)`) : null),
            h("td", { class: "num" }, short(y.income)), h("td", { class: "num" }, short(y.spending)),
            h("td", { class: `num ${kept < 0 ? "pc-neg-text" : ""}` }, `${kept >= 0 ? "+" : ""}${short(kept)}`), h("td", { class: "num" }, y.income ? pct(kept / y.income) : "–"));
        })))),
      h("p", { class: "muted small" }, "CHF, calendar years from your bookings (k = thousand); transfers between your own accounts are not counted as spending.")),
    trace: { label: "Money in and out", path: "/movements" },
  };
});
