// Safety cushion (simple): how many months of spending the money on accounts would cover (pillar 3a excluded).
import { registerPiece } from "../puzzle.js";
import { chf, h } from "../util.js";

registerPiece("cushion_months", (ctx) => {
  const k = ctx.facts.kpis, months = k.avg_monthly_spending_3m ? k.liquidity / k.avg_monthly_spending_3m : 0;
  const n = Math.round(months * 10) / 10, cap = 6;
  return {
    body: h("div", {},
      h("p", { class: "pc-lead" }, months >= 3 ? `Your savings would cover about ${n} months of spending. A solid cushion.` : months >= 1 ? `Your savings would cover about ${n} months of spending. Three months is a common target.` : "Your savings would cover less than one month of spending."),
      h("div", { class: "pc-months", role: "img", "aria-label": `${n} months of spending covered` },
        Array.from({ length: cap }, (_, i) => h("span", { class: months >= i + 1 ? "full" : months > i ? "part" : "", style: months > i && months < i + 1 ? { "--part": `${(months - i) * 100}%` } : null }, String(i + 1)))),
      h("p", { class: "muted small" }, `${chf(k.liquidity, { round: true })} on your accounts (without pillar 3a) ÷ about ${chf(k.avg_monthly_spending_3m, { round: true })} spending a month.`)),
    trace: { label: "Open accounts", path: "/accounts" },
  };
});
