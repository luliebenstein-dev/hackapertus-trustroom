// The customer's own goal (e.g. a sports car): progress on a road, a savings plan built from their own
// spending (levers they can tick on and off, recalculated live), a projection and milestones.
// All amounts come from the backend (insights.plan_goal); the browser only adds up the chosen levers.

import { lineChart } from "./charts.js";
import { chf, h, icon, iconEl, month } from "./util.js";

const CAR = '<svg viewBox="0 0 120 44" width="96" height="36" aria-hidden="true"><path d="M6 33 L10 25 Q14 21 24 20 L42 19 Q53 10 67 9.5 L84 10.5 Q96 12.5 104 20 L112 22.5 Q116 24.5 116 30 L116 33 Q116 35.5 113 35.5 L7 35.5 Q4 35.5 6 33Z" fill="currentColor"/><path d="M49 19 Q57 12.5 67 12 L80 12.5 Q88 13.5 94 19Z" fill="rgba(255,255,255,.6)"/><circle cx="28" cy="35" r="7.5" fill="#15181c"/><circle cx="28" cy="35" r="3" fill="#c9cdd2"/><circle cx="94" cy="35" r="7.5" fill="#15181c"/><circle cx="94" cy="35" r="3" fill="#c9cdd2"/></svg>';
const PLANE = '<svg viewBox="0 0 24 24" width="38" height="38" fill="currentColor" aria-hidden="true"><path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 00-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z"/></svg>';
const HOUSE = '<svg viewBox="0 0 24 24" width="38" height="38" fill="currentColor" aria-hidden="true"><path d="M12 3l9 8h-3v9h-5v-6h-2v6H6v-9H3z"/></svg>';
const STAR = '<svg viewBox="0 0 24 24" width="38" height="38" fill="currentColor" aria-hidden="true"><path d="M12 2l3 7 7 .6-5.3 4.6 1.6 7L12 17.5 5.7 21.2l1.6-7L2 9.6 9 9z"/></svg>';

export const THEMES = {
  car: { accent: "#D7263D", label: "Your car", art: CAR },
  trip: { accent: "#2E86DE", label: "Your trip", art: PLANE },
  home: { accent: "#2E6B66", label: "Your home", art: HOUSE },
  other: { accent: "#C98A1B", label: "Your goal", art: STAR },
};

const addMonths = (ym, n) => {
  const y = Number(ym.slice(0, 4)), m = Number(ym.slice(5, 7)) - 1 + n;
  return `${y + Math.floor(m / 12)}-${String((m % 12) + 1).padStart(2, "0")}`;
};
const monthsBetween = (a, b) => (Number(b.slice(0, 4)) - Number(a.slice(0, 4))) * 12 + Number(b.slice(5, 7)) - Number(a.slice(5, 7));

function details(summary, content, ctx) {
  const el = h("details", { class: "more-details" }, h("summary", {}, summary), content);
  el.addEventListener("toggle", () => el.open && ctx.track("expand", { module: "dream", detail: ctx.mode === "simple" }));
  return el;
}

export function dream(ctx) {
  const d = ctx.facts.dream;
  const theme = THEMES[d.kind] || THEMES.other;
  const start = ctx.facts.today.slice(0, 7);
  const on = new Set(d.levers.map((l) => l.category));
  const pctDone = Math.round(d.progress * 100);

  const road = h("div", { class: "road" },
    h("div", { class: "road-track" }, h("div", { class: "road-done", style: { width: `${Math.max(d.progress * 100, 2)}%` } })),
    [25, 50, 75].map((p) => h("span", { class: "road-tick", style: { left: `${p}%` } }, `${p}%`)),
    h("div", { class: `road-art kind-${d.kind}`, style: { left: `${Math.min(Math.max(d.progress * 100, 7), 90)}%` }, html: theme.art }),
    h("div", { class: "road-flag", title: "Goal", html: icon("sparkle", 18) }));

  const outcome = h("div", { class: "dream-outcome" });
  const chartHolder = h("div", { class: "dream-chart" });

  const paint = () => {
    const extra = d.levers.filter((l) => on.has(l.category)).reduce((s, l) => s + l.saving, 0);
    const perMonth = Math.max(d.capacity, 0) + extra;
    const months = d.remaining <= 0 ? 0 : perMonth > 0 ? Math.ceil(d.remaining / perMonth) : null;
    const eta = months === null ? null : addMonths(start, months);
    const vsDate = d.target_date && eta
      ? (eta <= d.target_date ? "in time for your date" : `${monthsBetween(d.target_date, eta)} months after your date`)
      : null;
    outcome.replaceChildren(...[ // replaceChildren would print null as text: drop empties
      h("div", { class: "dream-eta main" },
        h("div", { class: "small eta-label" }, "With your plan"),
        h("div", { class: "dream-eta-value" }, eta ? month(eta, { long: true, year: true }) : "–"),
        h("div", { class: "small" }, `${chf(perMonth, { round: true })} a month${vsDate ? " · " + vsDate : ""}`)),
      h("div", { class: "dream-eta" },
        h("div", { class: "small eta-label" }, "At your current pace"),
        h("div", { class: "dream-eta-value dim" }, d.eta_current ? month(d.eta_current, { long: true, year: true }) : "not yet"),
        h("div", { class: "small muted" }, `${chf(Math.max(d.capacity, 0), { round: true })} a month left over`)),
      d.required_per_month ? h("div", { class: "dream-eta" },
        h("div", { class: "small eta-label" }, `To make it by ${month(d.target_date, { long: true, year: true })}`),
        h("div", { class: "dream-eta-value dim" }, chf(d.required_per_month, { round: true })),
        h("div", { class: "small muted" }, "needed a month")) : null].filter(Boolean));
    if (ctx.mode !== "simple") {
      const labels = d.projection.map((p) => month(p.month, { year: true }));
      chartHolder.replaceChildren(lineChart({
        labels, height: 210, tipFmt: (v) => chf(v, { round: true }),
        series: [
          { name: "With your plan", color: theme.accent, values: d.projection.map((_, i) => Math.min(d.saved + perMonth * i, d.target * 1.2)), area: true },
          { name: "At current pace", color: "#9aa5ab", dashed: true, values: d.projection.map((p) => p.current) },
          { name: "Goal", color: "#0b1e2a", dashed: true, values: d.projection.map(() => d.target) },
        ],
      }));
    }
  };
  paint();

  const levers = d.levers.length
    ? h("div", { class: "levers" },
        h("div", { class: "levers-head" }, h("b", {}, "Your plan"), h("span", { class: "muted small" }, " Based on your last 3 months. Tick what feels doable.")),
        d.levers.map((l) => {
          const box = h("input", { type: "checkbox", checked: true });
          box.addEventListener("change", () => {
            if (box.checked) on.add(l.category); else on.delete(l.category);
            ctx.track("toggle", { module: "dream" });
            paint();
          });
          return h("label", { class: "lever" }, box,
            h("span", { class: "lever-text" }, `${Math.round(l.share * 100)}% less on ${l.category.toLowerCase()}`,
              h("span", { class: "muted small" }, ` (now ${chf(l.monthly_avg, { round: true })} a month)`)),
            h("b", { class: "lever-amount" }, `+${chf(l.saving, { round: true })}`),
            h("button", { class: "link small", type: "button", onclick: (e) => { e.preventDefault(); ctx.track("trace", { module: "dream" }); ctx.nav(l.path); } }, "bookings"));
        }))
    : null;

  const milestones = h("ul", { class: "milestones" }, d.milestones.map((m) =>
    h("li", { class: m.reached ? "done" : "" },
      h("b", {}, `${m.share * 100}%`), h("span", {}, chf(m.amount, { round: true })),
      h("span", { class: "muted small" }, m.reached ? "reached" : m.plan_month ? month(m.plan_month, { year: true }) : "–"))));

  const calc = h("div", { class: "breakdown" },
    h("div", { class: "row" }, h("span", {}, "Average left over per month (last 12 months)"), h("span", { class: "num" }, chf(d.avg_net_12m))),
    h("div", { class: "row sub" }, h("span", {}, "− paid into pillar 3a (locked until retirement)"), h("span", { class: "num" }, chf(-d.pillar3a_per_month))),
    h("div", { class: "row total" }, h("span", {}, "Free for your goal"), h("span", { class: "num" }, chf(d.capacity))));

  return {
    body: h("div", { class: `dream theme-${d.kind}`, style: { "--accent": theme.accent } },
      h("div", { class: "dream-head" },
        h("div", {},
          h("div", { class: "dream-kicker" }, theme.label),
          h("div", { class: "dream-amount" }, chf(d.saved, { round: true }), h("span", {}, ` of ${chf(d.target, { round: true })}`)),
          h("div", { class: "small dream-sub" }, `${d.account_name ? `Saved on ${d.account_name}` : "Starting from zero"}`)),
        h("div", { class: "dream-pct" }, `${pctDone}%`)),
      road, outcome, levers, chartHolder,
      ctx.mode !== "simple" ? milestones : null,
      d.shared_with ? h("p", { class: "muted small" }, iconEl("info", 14), ` ${d.account_name} also holds your “${d.shared_with}”. Keep that cushion in mind.`) : null,
      ctx.mode === "detailed" ? calc : details("How is this calculated?", calc, ctx),
      h("p", { class: "muted small" }, "Remember the running costs too (insurance, tax, service). A plan from your own numbers, not financial advice.")),
    trace: d.account_path ? { label: `Open ${d.account_name}`, path: d.account_path } : null,
    widget: () => ({
      title: d.name,
      custom: {
        format: "declarative",
        spec: { type: "kpi", value: d.saved, currency: "CHF", subtitle: `${pctDone}% of ${chf(d.target, { round: true })}`,
          ...(d.eta_plan ? { footnote: `With the plan: ${month(d.eta_plan, { long: true, year: true })}` } : {}) },
        prompt: `Progress towards my goal: ${d.name}`, created_by: "Adaptive TrustRoom",
      },
    }),
  };
}
