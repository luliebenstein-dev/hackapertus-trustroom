// Income check (simple): did the regular money come in? Salary received, and regular payers that are missing this
// month (facts.payday, facts.missing_income).
import { registerPiece } from "../puzzle.js";
import { chf, day, h, icon } from "../util.js";

registerPiece("income_check", (ctx) => {
  const p = ctx.facts.payday, missing = ctx.facts.missing_income || [];
  const row = (ok, title, sub) => h("li", { class: ok ? "ok" : "miss" }, h("span", { class: "pc-check", html: icon(ok ? "check" : "alert", 16) }), h("div", {}, h("b", {}, title), h("div", { class: "muted small" }, sub)));
  return {
    body: h("ul", { class: "pc-checklist" },
      row(true, `Salary received: ${chf(p.last_amount)}`, `${day(p.last_date, { weekday: false })}${p.employer ? ` · ${p.employer}` : ""}`),
      missing.map((m) => row(false, `Not yet this month: ${chf(m.usual_amount)} from ${m.payer}`, `Usually comes every month · last on ${day(m.last_date, { weekday: false })}`))),
    trace: p.last_booking_id ? { label: "Show the salary booking", path: `/movements?ids=${p.last_booking_id}` } : null,
  };
});
