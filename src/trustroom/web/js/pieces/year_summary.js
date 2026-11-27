// Year summary (simple): the last 12 months in one sentence — what came in, what went out, what was kept.
import { registerPiece } from "../puzzle.js";
import { chf, h } from "../util.js";

registerPiece("year_summary", (ctx) => {
  const k = ctx.facts.kpis, kept = k.income_12m - k.spending_12m, max = Math.max(k.income_12m, k.spending_12m, 1);
  const bar = (label, v, cls) => h("li", {}, h("span", {}, label), h("span", { class: "num" }, chf(v, { round: true })),
    h("span", { class: "pc-hbar" }, h("span", { class: cls, style: { width: `${(v / max) * 100}%` } })));
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, kept >= 0
        ? `In the last 12 months you kept ${chf(kept, { round: true })} of what came in.`
        : `In the last 12 months you spent ${chf(-kept, { round: true })} more than came in.`),
      h("ul", { class: "pc-hbars" }, bar("Came in", k.income_12m, "pc-c1"), bar("Went out", k.spending_12m, "pc-c2"))),
    trace: { label: "Money in and out", path: "/movements" },
  };
});
