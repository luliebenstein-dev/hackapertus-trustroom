// Month end (simple): "Will my money last until payday?" answered yes / tight, from facts.money_left
// (balance − scheduled bills − usual everyday spending per day × days left).
import { registerPiece } from "../puzzle.js";
import { chf, day, h, icon } from "../util.js";

registerPiece("month_end", (ctx) => {
  const ml = ctx.facts.money_left, ok = ml.projected_buffer >= 0;
  return {
    body: h("div", { class: `pc-answer ${ok ? "yes" : "tight"}` },
      h("span", { class: "pc-answer-icon", html: icon(ok ? "check" : "alert", 26) }),
      h("div", {},
        h("b", { class: "pc-answer-word" }, ok ? "Yes, it should last" : "It will be tight"),
        h("p", {}, ok
          ? `Until payday on ${day(ml.until)} you'll likely have about ${chf(ml.projected_buffer, { round: true })} left.`
          : `At your usual spending you'd be about ${chf(-ml.projected_buffer, { round: true })} short before ${day(ml.until)}.`),
        h("p", { class: "muted small" }, `Based on your bills and about ${chf(ml.typical_everyday_per_day, { round: true })} a day for everyday things.`))),
    trace: { label: "Scheduled payments", path: "/payments?tab=pending" },
  };
});
