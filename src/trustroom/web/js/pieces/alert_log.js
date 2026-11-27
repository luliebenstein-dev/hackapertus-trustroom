// Alert log (detailed): every open point and good news as one table — level, topic, amount, due date.
import { registerPiece } from "../puzzle.js";
import { chf, day, h } from "../util.js";

const ORDER = { urgent: 0, attention: 1, info: 2, good: 3 };
const WORD = { urgent: "Do this now", attention: "Look into this", info: "Good to know", good: "All good" };

registerPiece("alert_log", (ctx) => {
  const rows = [...ctx.facts.alerts].sort((a, b) => ORDER[a.severity] - ORDER[b.severity]);
  return {
    body: h("div", { class: "pc-scroll" }, h("table", { class: "pc-table" },
      h("thead", {}, h("tr", {}, ["Level", "What", "Amount", "Due"].map((t, i) => h("th", { class: i > 1 ? "num" : "" }, t)))),
      h("tbody", {}, rows.map((a) => h("tr", {},
        h("td", {}, h("span", { class: `pc-tag pc-tag-${a.severity}` }, WORD[a.severity])),
        h("td", {}, a.title, h("div", { class: "muted small" }, a.topic)),
        h("td", { class: "num" }, a.amount ? chf(a.amount) : "–"),
        h("td", { class: "num" }, a.due_date ? day(a.due_date, { weekday: false }) : "–")))))),
  };
});
