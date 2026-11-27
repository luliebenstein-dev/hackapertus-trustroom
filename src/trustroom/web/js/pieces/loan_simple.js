// Mortgage at a glance (simple): what is owed and when the next part has to be renewed (facts.loans).
import { registerPiece } from "../puzzle.js";
import { chf, h, month } from "../util.js";

registerPiece("loan_simple", (ctx) => {
  const l = ctx.facts.loans, next = [...l.tranches].sort((a, b) => a.months_to_maturity - b.months_to_maturity)[0];
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, `You owe ${chf(l.total, { round: true })} on your home.`),
      next ? h("div", { class: `pc-alert ${next.months_to_maturity <= 6 ? "sev-attention" : "sev-info"}` },
        h("b", {}, `Next renewal: ${month(next.maturity_date.slice(0, 7), { year: true, long: true })}`),
        h("p", {}, `${chf(next.balance, { round: true })} (${next.product}) ${next.months_to_maturity <= 6 ? `in ${next.months_to_maturity} months. Time to compare offers.` : `in ${next.months_to_maturity} months.`}`)) : null),
    trace: next ? { label: "Open the mortgage", path: next.path } : { label: "Open loans", path: l.path },
  };
});
