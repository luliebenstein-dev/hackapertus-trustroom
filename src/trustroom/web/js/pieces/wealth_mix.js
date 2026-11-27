// Wealth mix: today's split of the assets by asset class, and how each class changed since the first year end.
// From facts.yearly (year-end values per class); the browser only works out shares and differences.
import { registerPiece } from "../puzzle.js";
import { chf, h, pct } from "../util.js";

const CLS = { "Cash & savings": "pc-c3", "Pillar 3a": "pc-c4", Investments: "pc-c1", Mortgage: "pc-c5" };

registerPiece("wealth_mix", (ctx) => {
  const y = ctx.facts.yearly, classes = ctx.facts.asset_classes;
  const a = y[0], b = y[y.length - 1];
  const rows = classes.map((c) => ({ c, now: b[c] || 0, then: a[c] || 0 }));
  const lead = rows.slice().sort((x, z) => z.now - x.now)[0];
  return {
    body: h("div", { class: "pc-mix" },
      h("p", { class: "pc-lead" }, `${lead.c} is now the largest part: ${pct(lead.now / b.total)} of ${chf(b.total, { round: true })}.`),
      h("div", { class: "pc-split-bar", role: "img", "aria-label": rows.map((r) => `${r.c} ${pct(r.now / b.total)}`).join(", ") },
        rows.map((r) => h("span", { class: CLS[r.c] || "pc-c5", style: { width: `${(r.now / b.total) * 100}%` } }))),
      h("table", { class: "pc-table" },
        h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", { class: "num" }, "Share"), h("th", { class: "num" }, `Since ${a.year}`))),
        h("tbody", {}, rows.map((r) => h("tr", {},
          h("td", {}, h("i", { class: `pc-sw ${CLS[r.c] || "pc-c5"}` }), r.c),
          h("td", { class: "num" }, pct(r.now / b.total)),
          h("td", { class: "num" }, chf(r.now - r.then, { round: true, sign: true })))))),
      h("p", { class: "muted small" }, `${a.year} = year end; ${b.year}${b.ytd ? " = today" : ""}.`)),
    trace: { label: "Open accounts", path: "/accounts" },
  };
});
