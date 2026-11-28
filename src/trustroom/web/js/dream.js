// The customer's own goal (e.g. a sports car): progress shown in a way that fits the goal (a car on a road,
// a house that fills up from the foundation, a plane on its flight path, a ring), a savings plan built from
// their own spending (levers they tick on and off, recalculated live), a projection and milestones.
// All amounts come from the backend (insights.plan_goal); the browser only adds up the chosen levers.

import { chartBox, lineChart } from "./charts.js";
import { goalLook } from "./goalart.js";
import { chf, fill, h, iconEl, month } from "./util.js";

const CAR = '<svg viewBox="0 0 160 60" width="96" height="36" aria-hidden="true"><ellipse cx="80" cy="55" rx="70" ry="3" fill="currentColor" opacity=".12"/><path d="M10 44L12 36Q14 31 22 29.5L44 25.5Q60 13.5 82 12.5L96 13Q108 14.5 120 24L140 28Q150 30.5 151 38L151 43.5Q151 46 148.5 46L131 46A13 13 0 0 0 105 46L55 46A13 13 0 0 0 29 46L12.5 46Q10 46 10 44Z" fill="currentColor"/><path d="M50 26.5Q63 16.5 82 15.8L95 16.3Q104 17.3 113.5 25.5Z" fill="#fff" opacity=".55"/><path d="M85 16L87 25.8" stroke="currentColor" stroke-width="2.4"/><path d="M140 31.5L148 33.5" stroke="#fff" stroke-width="2" stroke-linecap="round" opacity=".8"/><path d="M14 34.5L19 33.6" stroke="#fff" stroke-width="2" stroke-linecap="round" opacity=".45"/><circle cx="42" cy="46" r="9.5" fill="#1b2328"/><circle cx="42" cy="46" r="4.2" fill="none" stroke="#d7dadc" stroke-width="2"/><circle cx="118" cy="46" r="9.5" fill="#1b2328"/><circle cx="118" cy="46" r="4.2" fill="none" stroke="#d7dadc" stroke-width="2"/></svg>';
const PLANE = '<svg viewBox="0 0 24 24" width="38" height="38" fill="currentColor" aria-hidden="true"><path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 00-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z"/></svg>';
const HOUSE = '<svg viewBox="0 0 24 24" width="38" height="38" fill="currentColor" aria-hidden="true"><path d="M12 3l9 8h-3v9h-5v-6h-2v6H6v-9H3z"/></svg>';
const STAR = '<svg viewBox="0 0 24 24" width="38" height="38" fill="currentColor" aria-hidden="true"><path d="M12 2l3 7 7 .6-5.3 4.6 1.6 7L12 17.5 5.7 21.2l1.6-7L2 9.6 9 9z"/></svg>';

// Accents tuned to the bank's palette (teal, steel blue, sand), so a goal never clashes with the rest of the page.
export const THEMES = {
  car: { accent: "#3E5A72", label: "Your car", art: CAR },
  trip: { accent: "#4B7590", label: "Your trip", art: PLANE },
  home: { accent: "#1F5C55", label: "Your home", art: HOUSE },
  other: { accent: "#A86F24", label: "Your goal", art: STAR },
};

const addMonths = (ym, n) => {
  const y = Number(ym.slice(0, 4)), m = Number(ym.slice(5, 7)) - 1 + n;
  return `${y + Math.floor(m / 12)}-${String((m % 12) + 1).padStart(2, "0")}`;
};
const monthsBetween = (a, b) => (Number(b.slice(0, 4)) - Number(a.slice(0, 4))) * 12 + Number(b.slice(5, 7)) - Number(a.slice(5, 7));
const clamp01 = (x) => Math.min(Math.max(x, 0), 1);

// --- Progress visuals, one per kind of goal ------------------------------------------------------

function roadVisual(d, theme) {
  return h("div", { class: "road" },
    h("div", { class: "road-track" }, h("div", { class: "road-done", style: { width: `${Math.max(d.progress * 100, 2)}%` } })),
    [25, 50, 75].map((p) => h("span", { class: "road-tick", style: { left: `${p}%` } }, `${p}%`)),
    h("div", { class: `road-art k-${theme.key || "car"}`, style: { left: `${Math.min(Math.max(d.progress * 100, 7), 90)}%` }, html: theme.art }),
    h("div", { class: "road-flag", title: "Goal", html: '<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" aria-hidden="true"><path d="M5 21V4h1v1h12l-2 4 2 4H6v8z"/></svg>' }));
}

/** A house that fills up from the foundation to the roof; stages are named next to it. */
function houseVisual(d) {
  const p = clamp01(d.progress);
  const top = 10, bottom = 130, fillY = bottom - p * (bottom - top);
  const outline = "M80 10 L150 62 L136 62 L136 130 L24 130 L24 62 L10 62 Z";
  const stages = [["Foundation", 0.25], ["Walls", 0.5], ["Roof", 0.75], ["Keys", 1]];
  const svg = `<svg viewBox="0 0 160 140" width="150" height="132" aria-hidden="true">
    <defs><clipPath id="house-clip"><path d="${outline}"/></clipPath></defs>
    <path d="${outline}" fill="var(--accent-soft)"/>
    <rect x="0" y="${fillY.toFixed(1)}" width="160" height="${(bottom - fillY).toFixed(1)}" fill="var(--accent)" clip-path="url(#house-clip)" opacity="0.85"/>
    <path d="${outline}" fill="none" stroke="var(--accent)" stroke-width="3" stroke-linejoin="round"/>
    <rect x="36" y="76" width="22" height="18" rx="2" fill="#fff" opacity="0.9" stroke="var(--accent)" stroke-width="2"/>
    <rect x="102" y="76" width="22" height="18" rx="2" fill="#fff" opacity="0.9" stroke="var(--accent)" stroke-width="2"/>
    <rect x="70" y="98" width="20" height="32" rx="2" fill="#fff" opacity="0.9" stroke="var(--accent)" stroke-width="2"/>
    <line x1="0" y1="130.5" x2="160" y2="130.5" stroke="#D8D2C7" stroke-width="2"/></svg>`;
  return h("div", { class: "house" },
    h("div", { class: "house-art", html: svg }),
    h("ol", { class: "house-stages" }, stages.map(([label, at]) =>
      h("li", { class: p >= at ? "done" : p >= at - 0.25 ? "now" : "" }, h("b", {}, label), h("span", { class: "muted small" }, `${at * 100}%`)))));
}

/** A plane on its flight path from today to the goal. Drawn at the real width of the box. */
function flightVisual(d, theme) {
  const p = clamp01(d.progress);
  return chartBox((W, H) => {
    const x0 = 22, x2 = W - 22, y0 = H - 18, cx = W / 2, cy = 4;
    const at = (t) => [(1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x2, (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y0];
    const done = Array.from({ length: 41 }, (_, i) => at((p * i) / 40)).map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join("");
    const [px, py] = at(p);
    const [qx, qy] = at(Math.min(p + 0.01, 1));
    const angle = (Math.atan2(qy - py, qx - px) * 180) / Math.PI + 90;
    return `<svg width="${W}" height="${H}">
      <path d="M${x0},${y0} Q${cx},${cy} ${x2},${y0}" fill="none" stroke="#D8D2C7" stroke-width="2" stroke-dasharray="4 6"/>
      <path d="${done}" fill="none" stroke="${theme.accent}" stroke-width="3" stroke-linecap="round"/>
      <circle cx="${x0}" cy="${y0}" r="6" fill="${theme.accent}"/><text x="${x0}" y="${H - 2}" class="tick" text-anchor="start">Today</text>
      <circle cx="${x2}" cy="${y0}" r="7" fill="#fff" stroke="${theme.accent}" stroke-width="3"/><text x="${x2}" y="${H - 2}" class="tick" text-anchor="end">${d.name.replace(/[<>&"]/g, "")}</text>
      <g transform="translate(${px.toFixed(1)},${py.toFixed(1)}) rotate(${angle.toFixed(1)}) translate(-14,-14)" fill="${theme.accent}"><path transform="scale(1.17)" d="M21 16v-2l-8-5V3.5a1.5 1.5 0 00-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z"/></g>
    </svg>`;
  }, { height: 96 });
}

function ringVisual(d, theme) {
  const p = clamp01(d.progress), r = 46, c = 2 * Math.PI * r;
  return h("div", { class: "ring", html: `<svg viewBox="0 0 120 120" width="120" height="120" aria-hidden="true">
    <circle cx="60" cy="60" r="${r}" fill="none" stroke="var(--accent-soft)" stroke-width="12"/>
    <circle cx="60" cy="60" r="${r}" fill="none" stroke="${theme.accent}" stroke-width="12" stroke-linecap="round"
      stroke-dasharray="${(c * p).toFixed(1)} ${c.toFixed(1)}" transform="rotate(-90 60 60)"/>
    <g transform="translate(41,41)" fill="${theme.accent}"><path transform="scale(1.6)" d="M12 2l3 7 7 .6-5.3 4.6 1.6 7L12 17.5 5.7 21.2l1.6-7L2 9.6 9 9z"/></g></svg>` });
}

export function goalVisual(d) {
  const theme = goalLook(d);  // the picture follows the goal: a ship for a cruise, a balloon for a balloon ride
  if (theme.visual === "house") return houseVisual(d);
  if (theme.visual === "flight") return flightVisual(d, theme);
  if (theme.visual === "ring") return ringVisual(d, theme);
  return roadVisual(d, theme);  // the goal's own picture travelling along the road to the flag
}

// --- The full goal module (its own section) -------------------------------------------------------

export function dream(ctx) {
  const d = ctx.facts.dream;
  const theme = goalLook(d);  // the picture follows the goal: a ship for a cruise, a balloon for a balloon ride
  const start = ctx.facts.today.slice(0, 7);
  const on = new Set(d.levers.map((l) => l.category));
  const pctDone = Math.round(d.progress * 100);
  const compact = ctx.mode === "simple";

  let topUp = 0;  // "what if I put aside a little more": only in the browser, never saved
  const outcome = h("div", { class: "dream-outcome" });
  const chartHolder = h("div", { class: "dream-chart" });
  const milestoneList = h("ul", { class: "milestones" });

  const paint = () => {
    const extra = d.levers.filter((l) => on.has(l.category)).reduce((s, l) => s + l.saving, 0);
    const planned = Math.max(d.capacity, 0) + extra;
    const perMonth = planned + topUp;
    const months = d.remaining <= 0 ? 0 : perMonth > 0 ? Math.ceil(d.remaining / perMonth) : null;
    const without = d.remaining <= 0 || planned <= 0 ? null : Math.ceil(d.remaining / planned);
    const sooner = topUp && months !== null && without !== null ? without - months : 0;
    const eta = months === null ? null : addMonths(start, months);
    const vsDate = d.target_date && eta
      ? (eta <= d.target_date ? "in time for your date" : `${monthsBetween(d.target_date, eta)} months after your date`)
      : null;
    fill(outcome,
      h("div", { class: "dream-eta main" },
        h("div", { class: "eta-label" }, "With your plan"),
        h("div", { class: "dream-eta-value" }, d.remaining <= 0 ? "Reached" : eta ? month(eta, { long: true, year: true }) : "–"),
        h("div", { class: "small" }, `${chf(perMonth, { round: true })} a month${vsDate ? " · " + vsDate : ""}`),
        sooner > 0 ? h("div", { class: "dream-sooner" }, `${sooner} month${sooner > 1 ? "s" : ""} sooner with your extra ${chf(topUp, { round: true })}`) : null),
      h("div", { class: "dream-eta" },
        h("div", { class: "eta-label" }, "At your current pace"),
        h("div", { class: "dream-eta-value dim" }, d.remaining <= 0 ? "Reached" : d.eta_current ? month(d.eta_current, { long: true, year: true }) : "not yet"),
        h("div", { class: "small muted" }, `${chf(Math.max(d.capacity, 0), { round: true })} a month left over`)),
      d.required_per_month && !compact ? h("div", { class: "dream-eta" },
        h("div", { class: "eta-label" }, `By ${month(d.target_date, { year: true })}`),
        h("div", { class: "dream-eta-value dim" }, chf(d.required_per_month, { round: true })),
        h("div", { class: "small muted" }, "needed a month")) : null);
    milestoneList.replaceChildren(...d.milestones.map((m) => {
      const need = m.amount - d.saved;
      const at = m.reached ? null : perMonth > 0 ? addMonths(start, Math.ceil(need / perMonth)) : null;
      return h("li", { class: m.reached ? "done" : "" }, h("b", {}, `${m.share * 100}%`), h("span", {}, chf(m.amount, { round: true })),
        h("span", { class: "muted small" }, m.reached ? "reached" : at ? month(at, { year: true }) : "–"));
    }));
    if (!compact) {
      const labels = d.projection.map((p) => month(p.month, { year: true }));
      chartHolder.replaceChildren(lineChart({
        labels, height: 170, tipFmt: (v) => chf(v, { round: true }),
        series: [
          { name: "With your plan", color: theme.accent, values: d.projection.map((_, i) => Math.min(d.saved + perMonth * i, Math.max(d.target, d.saved))), area: true },
          { name: "At current pace", color: "#A6ABAE", dashed: true, values: d.projection.map((p) => p.current) },
          { name: "Goal", color: "#17252B", dashed: true, values: d.projection.map(() => d.target) },
        ],
      }));
    }
  };
  paint();

  const levers = d.levers.length
    ? h("div", { class: "levers" },
        h("div", { class: "levers-head" }, h("b", {}, "Your plan "), h("span", { class: "muted small" }, "From your last 3 months. Tick what feels doable.")),
        d.levers.map((l) => {
          const box = h("input", { type: "checkbox", checked: true });
          box.addEventListener("change", () => {
            if (box.checked) on.add(l.category); else on.delete(l.category);
            ctx.track("toggle", { module: "dream" });
            paint();
          });
          return h("label", { class: "lever" }, box,
            h("span", { class: "lever-text" }, `${Math.round(l.share * 100)}% less on ${l.category.toLowerCase()}`,
              h("span", { class: "muted small" }, ` · now ${chf(l.monthly_avg, { round: true })}`)),
            h("b", { class: "lever-amount" }, `+${chf(l.saving, { round: true })}`),
            h("button", { class: "link small", type: "button", title: "Show these bookings", onclick: (e) => { e.preventDefault(); ctx.track("trace", { module: "dream" }); ctx.nav(l.path); } }, "bookings"));
        }))
    : null;

  // A slider on top of the levers: a little more each month, and the date moves while you drag.
  const topUpOut = h("output", { class: "dream-topup-value" }, "+CHF 0");
  const topUpSlider = h("input", { type: "range", min: "0", max: "500", step: "25", value: "0", class: "mh-slider", "aria-label": "Extra a month on top of your plan" });
  topUpSlider.addEventListener("input", () => {
    topUp = Number(topUpSlider.value);
    topUpOut.textContent = `+${chf(topUp, { round: true })}`;
    topUpSlider.style.setProperty("--p", `${(topUp / 500) * 100}%`);
    paint();
  });
  topUpSlider.addEventListener("change", () => ctx.track("toggle", { module: "dream" }));
  const topUpBox = d.remaining > 0 ? h("div", { class: "dream-topup" },
    h("div", { class: "dream-topup-head" }, h("span", {}, h("b", {}, "And on top "), h("span", { class: "muted small" }, "What if you put aside a little more?")), topUpOut),
    topUpSlider,
    h("div", { class: "mh-scale muted" }, h("span", {}, "CHF 0"), h("span", {}, "CHF 500 a month"))) : null;

  const calc = h("div", { class: "breakdown" },
    h("div", { class: "row" }, h("span", {}, "Average left over per month (last 12 months)"), h("span", { class: "num" }, chf(d.avg_net_12m))),
    h("div", { class: "row sub" }, h("span", {}, "− paid into pillar 3a (locked until retirement)"), h("span", { class: "num" }, chf(-d.pillar3a_per_month))),
    h("div", { class: "row total" }, h("span", {}, "Free for your goal"), h("span", { class: "num" }, chf(d.capacity))));
  const moreInfo = h("details", { class: "more-details" }, h("summary", {}, "How is this calculated?"), calc,
    d.shared_with ? h("p", { class: "muted small" }, `${d.account_name} also holds your “${d.shared_with}”. Keep that cushion in mind.`) : null,
    h("p", { class: "muted small" }, "Remember the running costs too (insurance, tax, service). A plan from your own numbers, not financial advice."));
  moreInfo.addEventListener("toggle", () => moreInfo.open && ctx.track("expand", { module: "dream", detail: compact }));

  const head = h("div", { class: "dream-head" },
    h("div", {},
      h("div", { class: "dream-kicker" }, theme.label),
      h("div", { class: "dream-amount" }, chf(d.saved, { round: true }), h("span", {}, ` of ${chf(d.target, { round: true })}`)),
      h("div", { class: "small dream-sub" }, d.account_name ? `Saved on ${d.account_name}` : "Starting from zero")),
    h("div", { class: "dream-pct", style: { "--p": `${Math.min(Math.max(pctDone, 0), 100)}` } }, `${pctDone}%`));  // a ring that fills

  const body = compact
    ? h("div", { class: `dream compact theme-${d.kind}`, style: { "--accent": theme.accent } }, head, goalVisual(d), outcome, moreInfo)
    : h("div", { class: `dream theme-${d.kind}`, style: { "--accent": theme.accent } },
        h("div", { class: "dream-main" }, head, goalVisual(d), outcome, milestoneList),
        h("div", { class: "dream-side" }, levers, topUpBox, chartHolder, moreInfo));

  return {
    body,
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

/** One-line summary for the Overview, opening the goal section. */
export function dreamMini(d, onOpen) {
  const theme = goalLook(d);  // the picture follows the goal: a ship for a cruise, a balloon for a balloon ride
  return h("button", { class: `dream-mini theme-${d.kind}`, style: { "--accent": theme.accent }, type: "button", onclick: onOpen },
    h("span", { class: "dream-mini-art", html: theme.art }),
    h("span", { class: "dream-mini-main" },
      h("span", { class: "dream-mini-title" }, h("b", {}, d.name), h("span", { class: "muted" }, ` · ${chf(d.saved, { round: true })} of ${chf(d.target, { round: true })}`)),
      h("span", { class: "dream-mini-bar" }, h("span", { style: { width: `${Math.max(d.progress * 100, 2)}%` } }))),
    h("span", { class: "dream-mini-eta" }, h("span", { class: "muted small" }, d.remaining <= 0 ? "Reached" : "With your plan"),
      h("b", {}, d.remaining <= 0 ? "Done" : d.eta_plan ? month(d.eta_plan, { long: true, year: true }) : "–")),
    h("span", { class: "dream-mini-go" }, "Open plan", iconEl("arrow", 16)));
}


/** The goal as the centre of the overview, for customers whose main concern it is: where they stand, when they
 *  get there (with the plan and at today's pace) and the two biggest levers. One click opens the full plan. */
export function dreamHero(d, onOpen) {
  const theme = goalLook(d);  // the picture follows the goal: a ship for a cruise, a balloon for a balloon ride
  const done = d.remaining <= 0;
  const levers = [...(d.levers || [])].sort((a, b) => b.saving - a.saving).slice(0, 2);
  const eta = (label, value, sub, quiet) => h("div", { class: `gh-eta ${quiet ? "gh-eta-quiet" : ""}` },
    h("span", { class: "gh-label" }, label), h("b", {}, value), sub ? h("span", { class: "gh-sub" }, sub) : null);
  return h("section", { class: `goal-hero theme-${d.kind}`, style: { "--accent": theme.accent }, "data-module": "dream" },
    h("div", { class: "gh-main" },
      h("div", { class: "gh-kicker" }, theme.label),
      h("h2", { class: "gh-name" }, d.name),
      h("div", { class: "gh-amount" }, chf(d.saved, { round: true }), h("span", {}, ` of ${chf(d.target, { round: true })}`)),
      h("div", { class: "gh-bar", role: "img", "aria-label": `${Math.round(d.progress * 100)}% saved` },
        h("span", { style: { width: `${Math.min(Math.max(d.progress * 100, 1.5), 100)}%` } })),
      h("div", { class: "gh-meta" }, `${Math.round(d.progress * 100)}% saved`, d.account_name ? ` · on ${d.account_name}` : "",
        done ? "" : ` · ${chf(d.remaining, { round: true })} to go`)),
    h("div", { class: "gh-art", html: theme.art }),
    h("div", { class: "gh-side" },
      done ? eta("Status", "Reached", null, false) : eta("With your plan", d.eta_plan ? month(d.eta_plan, { long: true, year: true }) : "–",
        `${chf(d.plan_capacity, { round: true })} a month`, false),
      done ? null : eta("At today's pace", d.eta_current ? month(d.eta_current, { long: true, year: true }) : "not yet",
        `${chf(Math.max(d.capacity, 0), { round: true })} a month`, true),
      levers.length && !done ? h("div", { class: "gh-levers" },
        h("span", { class: "gh-label" }, "Biggest levers"),
        levers.map((l) => h("div", { class: "gh-lever" },
          h("span", {}, `${Math.round(l.share * 100)}% less ${l.category.toLowerCase()}`),
          h("b", {}, `+${chf(l.saving, { round: true })}`)))) : null,
      h("button", { class: "btn btn-primary btn-small gh-open", type: "button", onclick: onOpen }, "Open my plan", iconEl("arrow", 15))));
}
