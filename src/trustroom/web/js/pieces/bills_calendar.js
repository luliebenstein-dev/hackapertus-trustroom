// Bills calendar (detailed): the next 30 days as a calendar, scheduled payments on their days and payday marked
// (facts.upcoming_30, facts.payday).
import { registerPiece } from "../puzzle.js";
import { chf, h, short } from "../util.js";

registerPiece("bills_calendar", (ctx) => {
  const f = ctx.facts, start = new Date(`${f.today}T12:00:00`);
  const monday = new Date(start.getTime() - ((start.getDay() + 6) % 7) * 864e5);
  const byDay = {};
  f.upcoming_30.forEach((u) => { (byDay[u.due_date] ??= []).push(u); });
  const cells = [];
  for (let i = 0; i < 35; i++) {
    const d = new Date(monday.getTime() + i * 864e5), iso = d.toISOString().slice(0, 10);
    const list = byDay[iso] || [], sum = list.reduce((s, u) => s + u.amount, 0);
    const past = iso < f.today, pay = f.payday && iso === f.payday.next_date;
    cells.push(h("div", { class: `pc-cal-day ${past ? "past" : ""} ${iso === f.today ? "today" : ""} ${pay ? "pay" : ""} ${sum ? "bill" : ""}`, title: list.map((u) => `${u.payee}: ${chf(u.amount)}`).join("\n") || null },
      h("span", { class: "pc-cal-n" }, String(d.getDate())),
      pay ? h("span", { class: "pc-cal-amt pay" }, "payday") : null,
      sum ? h("span", { class: "pc-cal-amt" }, `−${short(sum)}`) : null));
  }
  const total = f.upcoming_30.reduce((s, u) => s + u.amount, 0);
  return {
    body: h("div", {},
      h("div", { class: "pc-cal" }, ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((d) => h("b", { class: "pc-cal-head" }, d)), cells),
      h("p", { class: "muted small" }, `${f.upcoming_30.length} payments in the next 30 days, ${chf(total, { round: true })} in total. Hover a day for details.`)),
    trace: { label: "Scheduled payments", path: "/payments?tab=pending" },
  };
});
