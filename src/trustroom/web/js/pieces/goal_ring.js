// Goal ring (simple): the customer's goal as one ring and one sentence: how far, and whether it's on time.
import { registerPiece } from "../puzzle.js";
import { chf, h, month } from "../util.js";

registerPiece("goal_ring", (ctx) => {
  const d = ctx.facts.dream, p = Math.min(d.progress, 1);
  const r = 44, c = 2 * Math.PI * r;
  const late = d.target_date && d.eta_current && d.eta_current > d.target_date;
  const svg = `<svg viewBox="0 0 110 110" width="110" height="110" role="img" aria-label="${Math.round(p * 100)}% saved"><circle cx="55" cy="55" r="${r}" fill="none" stroke="#e6e8e8" stroke-width="12"/><circle cx="55" cy="55" r="${r}" fill="none" stroke="#c98a1b" stroke-width="12" stroke-linecap="round" stroke-dasharray="${(c * p).toFixed(1)} ${c.toFixed(1)}" transform="rotate(-90 55 55)"/><text x="55" y="61" text-anchor="middle" font-size="22" font-weight="800" fill="#12202a">${Math.round(p * 100)}%</text></svg>`;
  return {
    body: h("div", { class: "pc-ring" },
      h("div", { html: svg }),
      h("div", {},
        h("b", { class: "pc-answer-word" }, d.name),
        h("p", {}, `${chf(d.saved, { round: true })} of ${chf(d.target, { round: true })} saved.`),
        h("p", {}, d.remaining <= 0 ? "You've reached it." : late
          ? `At today's pace it's later than you wanted (${month(d.eta_current, { year: true, long: true })}). A plan gets you there in ${month(d.eta_plan, { year: true, long: true })}.`
          : `On track${d.eta_current ? ` for ${month(d.eta_current, { year: true, long: true })}` : ""}.`),
        h("button", { class: "btn btn-ghost", type: "button", "data-compose": JSON.stringify({ piece: "dream" }) }, "See the plan"))),
    trace: d.account_path ? { label: `Open ${d.account_name}`, path: d.account_path } : null,
  };
});
