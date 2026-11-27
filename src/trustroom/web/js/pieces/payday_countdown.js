// Payday countdown (simple): days until the next salary, when it comes and how much came last time (facts.payday).
import { registerPiece } from "../puzzle.js";
import { chf, day, h } from "../util.js";

registerPiece("payday_countdown", (ctx) => {
  const p = ctx.facts.payday;
  return {
    body: h("div", { class: "pc-count" },
      h("span", { class: "pc-count-n" }, String(p.days)), h("span", { class: "pc-count-unit" }, p.days === 1 ? "day" : "days"),
      h("div", {}, h("b", {}, `until payday on ${day(p.next_date)}`),
        h("p", { class: "muted small" }, `Last salary: ${chf(p.last_amount)} on ${day(p.last_date, { weekday: false })}${p.employer ? ` from ${p.employer}` : ""}.`))),
    trace: p.last_booking_id ? { label: "Show the last salary", path: `/movements?ids=${p.last_booking_id}` } : null,
  };
});
