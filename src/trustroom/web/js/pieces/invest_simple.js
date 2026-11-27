// Investments at a glance (simple): depot value and how it compares with what was put in (facts.portfolio.series).
import { registerPiece } from "../puzzle.js";
import { chf, h } from "../util.js";

registerPiece("invest_simple", (ctx) => {
  const p = ctx.facts.portfolio, last = p.series[p.series.length - 1], diff = last.value - last.invested;
  return {
    body: h("div", { class: "pc-answer yes" },
      h("div", {},
        h("b", { class: "pc-answer-word" }, chf(last.value, { round: true })),
        h("p", {}, diff >= 0 ? `That's ${chf(diff, { round: true })} more than you put in.` : `That's ${chf(-diff, { round: true })} less than you put in.`),
        h("p", { class: "muted small" }, "Values go up and down. Facts, not investment advice."))),
    trace: { label: "Open portfolio", path: p.path },
  };
});
