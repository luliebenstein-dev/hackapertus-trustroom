// Shared pot: the goal is saved on an account that already has another job (e.g. the emergency fund).
// Shown only when facts.dream.shared_with is set; no numbers beyond the account balance.
import { registerPiece } from "../puzzle.js";
import { chf, h } from "../util.js";

registerPiece("shared_pot", (ctx) => {
  const d = ctx.facts.dream;
  return {
    body: h("div", { class: "pc-shared" },
      h("p", {}, `Your ${d.account_name} is also set aside for “${d.shared_with}”. If “${d.name}” takes it all, that cushion is gone.`),
      h("div", { class: "pc-shared-bar", role: "img", "aria-label": `${d.account_name} ${chf(d.saved)}, shared by two goals` },
        h("span", { style: { width: `${Math.min(d.progress, 1) * 100}%` } })),
      h("p", { class: "muted small" }, `${d.account_name}: ${chf(d.saved)} · counted for both goals`),
      h("div", { class: "pc-actions" },
        h("button", { class: "btn btn-ghost btn-small", type: "button", "data-compose": JSON.stringify({ piece: "goals" }) }, "Compare both goals"))),
    trace: d.account_path ? { label: `Open ${d.account_name}`, path: d.account_path } : null,
  };
});
