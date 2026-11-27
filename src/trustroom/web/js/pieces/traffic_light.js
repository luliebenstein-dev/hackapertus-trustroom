// Traffic light (simple): the whole situation in one of three words — No worries / Look into this / Do this now.
// The level comes from facts.status, the counts from facts.alerts.
import { registerPiece } from "../puzzle.js";
import { h, icon } from "../util.js";

const LEVELS = [
  ["good", "No worries", "check", "Everything that is due is covered."],
  ["attention", "Look into this", "eye", "Nothing urgent, but something is worth a look."],
  ["urgent", "Do this now", "alert", "Something needs you soon."],
];

registerPiece("traffic_light", (ctx) => {
  const f = ctx.facts, now = f.status;
  const count = (sev) => f.alerts.filter((a) => a.severity === sev || (sev === "attention" && a.severity === "info")).length;
  const first = f.alerts.find((a) => a.severity === now) || null;
  return {
    body: h("div", { class: "pc-light" },
      h("ol", { class: "pc-light-steps" }, LEVELS.map(([sev, label, ic, text]) =>
        h("li", { class: `pc-sev-${sev} ${sev === now ? "on" : ""}`, "aria-current": sev === now ? "true" : null },
          h("span", { class: "pc-light-dot", html: icon(ic, 18) }),
          h("span", {}, h("b", {}, label), sev === now ? h("span", { class: "small" }, text) : null),
          sev !== "good" && count(sev) ? h("span", { class: "pc-light-n" }, String(count(sev))) : null))),
      first && now !== "good" ? h("p", { class: "pc-lead" }, first.title) : null,
      now !== "good" ? h("button", { class: "btn btn-primary", type: "button", "data-compose": JSON.stringify({ piece: "alert_box" }) }, now === "urgent" ? "Show me what to do" : "Show me") : null),
  };
});
