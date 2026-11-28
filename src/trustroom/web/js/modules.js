// The building blocks of every TrustRoom. Each module renders in a variant for its view
// (simple / balanced / detailed) from the same facts. Numbers come only from the backend facts,
// and every module links to the bookings or page its numbers are based on.
// Cards are kept compact: tables sit behind a "Chart | Table" switch, long lists show the first items.
//
// A module is (ctx) => { body, trace?, widget? }
//   ctx: { facts, mode, tone, nav(path), track(kind, extra), narrative }
//   trace: { label, path }  → "Show the bookings" link under the module
//   widget: () => widget object for POST /dashboards/{id}/widgets (see starter/docs/custom-widgets.md)

import { barChart, CLASS_COLORS, donut, hbars, IN_OUT, lineChart, PALETTE, sparkline } from "./charts.js";
import { dream } from "./dream.js";
import { chf, day, daysUntil, h, icon, iconEl, month, pct, relDay } from "./util.js";

const CREATED_BY = "Adaptive TrustRoom";
const SEVERITY = {
  urgent: { label: "Do this now", icon: "alert" },
  attention: { label: "Worth a look", icon: "eye" },
  info: { label: "Good to know", icon: "info" },
  good: { label: "All good", icon: "check" },
};

const HEADLINES = {
  reassuring: { good: () => "You're doing fine", attention: (n) => (n > 1 ? "A few things worth noting" : "One thing worth noting"), urgent: () => "This needs your attention now" },
  factual: { good: () => "All good", attention: (n) => `${n} thing${n > 1 ? "s" : ""} to check`, urgent: () => "Action needed" },
  expert: { good: () => "No open issues", attention: (n) => `${n} open point${n > 1 ? "s" : ""}`, urgent: () => "Action required" },
};

const kpi = (label, value, sub, onClick) =>
  h(onClick ? "button" : "div", { class: `kpi${onClick ? " clickable" : ""}`, onclick: onClick || null, type: onClick ? "button" : null },
    h("div", { class: "kpi-label" }, label), h("div", { class: "kpi-value" }, value), sub ? h("div", { class: "kpi-sub" }, sub) : null);

const details = (summary, content, ctx, module) => {
  const el = h("details", { class: "more-details" }, h("summary", {}, summary), content);
  el.addEventListener("toggle", () => el.open && ctx.track("expand", { module, detail: ctx.mode === "simple" }));
  return el;
};

/** A small "Chart | Table" style switch; only the chosen view is rendered. */
function views(ctx, module, list) {
  const body = h("div", { class: "views-body" }, list[0].render());
  const seg = h("div", { class: "seg small-seg views-seg" }, list.map((v, i) =>
    h("button", { class: i === 0 ? "on" : "", type: "button", onclick: (e) => {
      seg.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.currentTarget));
      body.replaceChildren(v.render());
      ctx.track("toggle", { module });
    } }, v.label)));
  return h("div", { class: "views" }, seg, body);
}

const table = (columns, rows, { footer, onRow } = {}) =>
  h("div", { class: "table-wrap" },
    h("table", {},
      h("thead", {}, h("tr", {}, columns.map((c) => h("th", { class: c.num ? "num" : "" }, c.label)))),
      h("tbody", {}, rows.map((r, i) =>
        h("tr", { class: onRow ? "clickable" : "", onclick: onRow ? () => onRow(r, i) : null },
          columns.map((c) => h("td", { class: c.num ? "num" : "" }, c.render ? c.render(r) : r[c.key]))))),
      footer ? h("tfoot", {}, h("tr", {}, columns.map((c) => h("td", { class: c.num ? "num" : "" }, footer[c.key ?? c.label] ?? "")))) : null,
    ));

/** First `n` rows, the rest behind "Show all". */
function limitedTable(columns, rows, n, ctx, module, opts = {}) {
  if (rows.length <= n) return table(columns, rows, opts);
  return h("div", {}, table(columns, rows.slice(0, n), opts),
    details(`Show all ${rows.length}`, table(columns, rows.slice(n)), ctx, module));
}

const openAlerts = (f) => f.alerts.filter((a) => a.severity !== "good")
  .sort((a, b) => ["urgent", "attention", "info"].indexOf(a.severity) - ["urgent", "attention", "info"].indexOf(b.severity));
const goodAlerts = (f) => f.alerts.filter((a) => a.severity === "good");

// --- status: a slim bar above the sections ---------------------------------------------------------

function status(ctx) {
  const f = ctx.facts;
  const n = openAlerts(f).filter((a) => a.severity !== "info").length;
  const headline = HEADLINES[ctx.tone]?.[f.status]?.(n) ?? HEADLINES.factual[f.status](n);
  const sev = SEVERITY[f.status];
  const chips = ctx.desks ? []  // the cockpit tiles show these
    : ctx.mode === "detailed"
    ? [["Liquidity", chf(f.kpis.liquidity, { round: true })], ["Financial assets", chf(f.kpis.financial_assets, { round: true })],
       ...(f.kpis.savings_rate_12m !== null ? [["Savings rate 12m", pct(f.kpis.savings_rate_12m, 1)]] : [])]
      .map(([l, v]) => h("span", { class: "sb-chip" }, h("span", { class: "muted" }, l), h("b", {}, v)))
    : goodAlerts(f).slice(0, 2).map((a) => h("span", { class: "sb-chip good" }, iconEl("check", 14), a.title));
  return {
    body: h("div", { class: `status-bar sev-${f.status}` },
      h("span", { class: "sb-icon", html: icon(sev.icon, 20) }),
      h("div", { class: "sb-text" },
        h("b", {}, headline),
        h("span", { class: "sb-narrative" }, ctx.narrative?.text || ""),
        ctx.narrative?.source === "apertus" ? h("span", { class: "sb-source" }, iconEl("shield", 12), " Apertus, figures checked") : null),
      h("div", { class: "sb-chips" }, chips)),
  };
}

// --- actions ----------------------------------------------------------------------------------------

/** Run an alert's action: an e-banking deep link, or (for free counselling) an external page. */
export function runAction(ctx, action, module) {
  if (!action) return;
  ctx.track("trace", { module });
  if (action.url) window.open(action.url, "_blank", "noopener");
  else ctx.nav(action.path);
}

export const effortChip = (a) => (a.effort ? h("span", { class: "effort", title: "Estimated effort" }, iconEl("clock", 12), a.effort) : null);

function actions(ctx) {
  const items = openAlerts(ctx.facts);
  const row = (a) => h("li", { class: `sev-${a.severity}` },
    h("span", { class: "sev-icon", html: icon(SEVERITY[a.severity].icon, 15) }),
    h("div", { class: "alert-main" },
      h("div", { class: "alert-title" }, h("button", { class: "compose-link", type: "button", "data-compose": JSON.stringify({ piece: "actions", alert: a.id }), title: "See how this fits together" }, a.title)),
      h("div", { class: "muted small" }, a.why || a.simple),
      a.step ? h("div", { class: "alert-step" }, h("b", {}, "Next step: "), a.step, " ", effortChip(a)) : null),
    a.action ? h("button", { class: "btn btn-ghost btn-small", onclick: () => runAction(ctx, a.action, "actions") }, a.action.label) : null);
  const first = items.slice(0, 3), rest = items.slice(3);
  return {
    body: h("div", {},
      h("ul", { class: "alert-list" }, first.map(row)),
      rest.length ? details(`${rest.length} more`, h("ul", { class: "alert-list" }, rest.map(row)), ctx, "actions") : null),
  };
}

// --- money left until payday ----------------------------------------------------------------------

function moneyLeft(ctx) {
  const f = ctx.facts, ml = f.money_left;
  const left = ml.after_bills;
  const share = ml.balance > 0 ? Math.min(Math.max(ml.bills_total / ml.balance, 0), 1) : 1;
  const bar = h("div", { class: "split-bar" },
    h("div", { class: "split-bills", style: { width: `${share * 100}%` }, "data-tip": `Bills until payday: ${chf(ml.bills_total)}` }),
    h("div", { class: `split-free ${left < 0 ? "neg" : ""}`, style: { width: `${(1 - share) * 100}%` }, "data-tip": `Left: ${chf(left)}` }));
  const legend = h("div", { class: "split-legend small" },
    h("span", {}, h("i", { class: "sw sw-bills" }), `Bills ${chf(ml.bills_total, { round: true })}`),
    h("span", {}, h("i", { class: "sw sw-free" }), `Left ${chf(left, { round: true })}`));
  const breakdown = h("div", { class: "breakdown" },
    h("div", { class: "row" }, h("span", {}, `Balance ${ml.account_name}`), h("span", { class: "num" }, chf(ml.balance))),
    ml.bills.map((b) => h("div", { class: "row sub" }, h("span", {}, `− ${day(b.due_date, { weekday: false })} · ${b.payee}${b.to_own_account ? " (your savings)" : ""}`), h("span", { class: "num" }, chf(-b.amount)))),
    h("div", { class: "row total" }, h("span", {}, "Left after bills"), h("span", { class: "num" }, chf(left))),
    h("p", { class: "muted small" }, `You usually spend about ${chf(ml.typical_everyday_per_day)} a day on everyday things (last 90 days).`));
  const tiles = ctx.mode === "detailed"
    ? [kpi("Left after bills", chf(left, { round: true }), `until ${day(ml.until)}`), kpi("Per day", chf(ml.per_day, { round: true }), `${ml.days} days`),
       kpi("Projected buffer", chf(ml.projected_buffer, { round: true }), `after ~${chf(ml.typical_everyday_per_day, { round: true })}/day`)]
    : [kpi("Left after bills", chf(left, { round: true }), `until ${day(ml.until)} · ${ml.days} days`), kpi("Per day", chf(ml.per_day, { round: true }), `usually ${chf(ml.typical_everyday_per_day, { round: true })}`)];
  return {
    body: h("div", { class: "money-left" }, h("div", { class: "kpi-row" }, tiles), bar, legend,
      details(`How is this calculated? (${ml.bills.length} bills)`, breakdown, ctx, "money_left")),
    trace: { label: "Scheduled payments", path: "/payments?tab=pending" },
    widget: () => ({
      title: `Left until payday (${day(ml.until, { weekday: false })})`,
      custom: { format: "declarative", spec: { type: "kpi", value: left, currency: "CHF", subtitle: `${ml.account_name} after scheduled bills`, footnote: `As of ${day(f.today, { weekday: false })}: balance ${chf(ml.balance)} − bills ${chf(ml.bills_total)}` }, prompt: "How much is left until payday?", created_by: CREATED_BY },
    }),
  };
}

// --- upcoming payments ------------------------------------------------------------------------------

function upcoming(ctx) {
  const f = ctx.facts;
  const n = ctx.days && ctx.days < 30 ? ctx.days : 30;  // a widget from the chat may ask for fewer days ("nur 14 Tage")
  const items = n < 30 ? f.upcoming_30.filter((u) => daysUntil(u.due_date, f.today) <= n) : f.upcoming_30;
  const total = items.reduce((s, u) => s + u.amount, 0);
  const cols = [
    { label: "Due", render: (u) => h("span", { title: relDay(u.due_date, f.today) }, day(u.due_date)) },
    { label: "Payee", render: (u) => h("span", { class: u.to_own_account ? "muted" : "" }, u.payee, u.to_own_account ? " (savings)" : "") },
    { label: "Amount", num: true, render: (u) => chf(u.amount) },
  ];
  return {
    body: h("div", {},
      limitedTable(cols, items, 5, ctx, "upcoming"),
      h("div", { class: "card-total" }, h("span", { class: "muted" }, `Next ${n} days`), h("b", {}, chf(total)))),
    trace: { label: "Open payments", path: "/payments?tab=pending" },
    widget: () => ({
      title: `Payments in the next ${n} days`,
      custom: { format: "declarative", spec: { type: "table", currency: "CHF",
        columns: [{ key: "due_date", label: "Due", format: "date" }, { key: "payee", label: "Payee" }, { key: "amount", label: "Amount", format: "currency" }],
        rows: items.map((u) => ({ due_date: u.due_date, payee: u.payee, amount: u.amount })), footer: { payee: "Total", amount: Math.round(total * 100) / 100 } },
      prompt: `Which payments are due in the next ${n} days?`, created_by: CREATED_BY },
    }),
  };
}

// --- goals (savings goals stored on accounts) -------------------------------------------------------

function goals(ctx) {
  const f = ctx.facts;
  return {
    body: h("div", { class: "stack" }, f.goals.map((g) =>
      h("button", { class: "goal clickable", type: "button", onclick: () => { ctx.track("trace", { module: "goals" }); ctx.nav(g.path); } },
        h("div", { class: "goal-head" }, h("span", {}, g.label), h("span", { class: "muted" }, `${Math.round(g.progress * 100)}%`)),
        h("div", { class: "progress" }, h("div", { style: { width: `${g.progress * 100}%` } })),
        h("div", { class: "muted small" }, `${chf(g.current, { round: true })} of ${chf(g.target, { round: true })} on ${g.account_name}`,
          g.progress >= 1 ? " · reached" : g.eta_month ? ` · around ${month(g.eta_month, { long: true, year: true })}` :
          g.monthly_change_6m < 0 ? ` · recently down ${chf(-g.monthly_change_6m, { round: true })} a month` : "")))),
    widget: () => ({ title: "Savings goals", custom: { format: "declarative", spec: { type: "table", currency: "CHF",
      columns: [{ key: "goal", label: "Goal" }, { key: "current", label: "Saved", format: "currency" }, { key: "target", label: "Target", format: "currency" }, { key: "progress", label: "Progress", format: "percent" }],
      rows: f.goals.map((g) => ({ goal: g.label, current: g.current, target: g.target, progress: Math.round(g.progress * 1000) / 10 })) }, prompt: "How far am I with my savings goals?", created_by: CREATED_BY } }),
  };
}

// --- free help ----------------------------------------------------------------------------------------

function support() {
  const link = (name, url, text) => h("li", {}, h("a", { href: url, target: "_blank", rel: "noopener" }, name), h("span", { class: "muted small" }, ` · ${text}`));
  return {
    body: h("div", { class: "support" },
      h("p", {}, iconEl("heart", 16), " You don't have to sort things out alone. Free and confidential in Switzerland:"),
      h("ul", { class: "help-links" },
        link("Budgetberatung Schweiz", "https://www.budgetberatung.ch", "household budget"),
        link("Schuldenberatung Schweiz", "https://www.schulden.ch", "when bills pile up")),
      h("p", { class: "muted small" }, "Your TrustRoom never offers you new loans or credit.")),
  };
}

// --- spending by category -----------------------------------------------------------------------------

function spending(ctx) {
  const f = ctx.facts;
  const last = f.categories.last_month, avg3 = f.categories.last_3_months;
  const go = (row) => { ctx.track("trace", { module: "spending" }); ctx.nav(row.path); };
  const color = (i) => PALETTE[i % PALETTE.length];
  const avgOf = (cat) => avg3.rows.find((r) => r.category === cat)?.monthly_avg || 0;
  const monthRow = f.months.find((m) => m.month === last.label);
  const trace = monthRow ? { label: `${month(last.label, { long: true })} payments`, path: monthRow.movements_path } : null;
  const widget = () => {
    const top = last.rows.slice(0, 6), rest = last.rows.slice(6).reduce((s, r) => s + r.total, 0);
    return { title: `Spending by category, ${month(last.label, { long: true, year: true })}`, custom: { format: "declarative", spec: { type: "donut", currency: "CHF",
      data: [...top.map((r) => ({ label: r.category, value: r.total, booking_ids: r.booking_ids.slice(0, 150) })), ...(rest ? [{ label: "Everything else", value: Math.round(rest * 100) / 100 }] : [])],
      footnote: "Categorised by the TrustRoom from booking text and counterparty" }, prompt: "Where did my money go last month?", created_by: CREATED_BY } };
  };
  if (!last.rows.length) return { body: h("p", { class: "muted" }, "No spending last month.") };

  if (ctx.mode !== "detailed") {
    const top = last.rows.slice(0, 5);
    return {
      body: h("div", {},
        h("p", { class: "muted small card-sub" }, `${month(last.label, { long: true, year: true })} · line = your 3-month average`),
        hbars(top.map((r, i) => {
          const avg = avgOf(r.category);
          return { label: r.category, value: r.total, marker: avg, markerLabel: "3-month average", color: color(i), onClick: () => go(r),
            sub: avg ? `${r.total > avg ? "▲" : "▼"} ${chf(Math.abs(r.total - avg), { round: true })} vs. average` : null };
        }), { fmt: (v) => chf(v, { round: true }) })),
      trace, widget,
    };
  }
  const months12 = f.months.filter((m) => !m.partial).slice(-12);
  const topCats = f.categories.last_12_months.rows.slice(0, 7).map((r) => r.category);
  const REST = "Everything else";
  const series = [...topCats, REST].map((cat, i) => ({
    name: cat, color: i < topCats.length ? color(i) : "#CFC8BC",
    values: months12.map((m) => (cat === REST ? Object.entries(m.by_cat).filter(([k]) => !topCats.includes(k)).reduce((s, [, v]) => s + v, 0) : m.by_cat[cat] || 0)),
  }));
  const y12 = Object.fromEntries(f.categories.last_12_months.rows.map((r) => [r.category, r.monthly_avg]));
  return {
    body: views(ctx, "spending", [
      { label: "Chart", render: () => h("div", {},
        barChart({ labels: months12.map((m) => month(m.month, { year: true })), series, stacked: true, height: 210, tipFmt: (v) => chf(v, { round: true }),
          onClick: (i) => { ctx.track("trace", { module: "spending" }); ctx.nav(months12[i].movements_path); } }),
        h("div", { class: "legend-inline" }, series.map((s) => h("span", {}, h("i", { class: "sw", style: { background: s.color } }), s.name)))) },
      { label: "Table", render: () => table([
        { label: "Category", render: (r) => r.category },
        { label: month(last.label, { year: true }), num: true, render: (r) => chf(r.total, { round: true }) },
        { label: "Ø 3m", num: true, render: (r) => chf(avgOf(r.category), { round: true }) },
        { label: "Ø 12m", num: true, render: (r) => chf(y12[r.category] || 0, { round: true }) },
        { label: "Δ vs 12m", num: true, render: (r) => (y12[r.category] ? pct(r.total / y12[r.category] - 1) : "new") },
        { label: "Bookings", num: true, render: (r) => r.count },
      ], last.rows, { onRow: go }) },
    ]),
    trace, widget,
  };
}

// --- cash flow ------------------------------------------------------------------------------------------

function cashflow(ctx) {
  const f = ctx.facts;
  const full = f.months.filter((m) => !m.partial);
  let range = ctx.mode === "detailed" ? 12 : 6;
  const holder = h("div", {});
  const draw = () => {
    const ms = full.slice(-range);
    const inc = ms.reduce((s, m) => s + m.income, 0), out = ms.reduce((s, m) => s + m.spending, 0);
    holder.replaceChildren(
      h("div", { class: "kpi-row" },
        kpi("In", chf(inc, { round: true }), `${range} months`), kpi("Out", chf(out, { round: true }), `Ø ${chf(out / range, { round: true })} a month`),
        kpi("Kept", chf(inc - out, { round: true }), inc > 0 ? `${pct((inc - out) / inc, 1)} of income` : "")),
      barChart({ labels: ms.map((m) => month(m.month, { year: range > 12 })), series: [{ name: "In", color: IN_OUT.in, values: ms.map((m) => m.income) }, { name: "Out", color: IN_OUT.out, values: ms.map((m) => m.spending) }],
        height: 170, tipFmt: (v) => chf(v, { round: true }), onClick: (i) => { ctx.track("trace", { module: "cashflow" }); ctx.nav(ms[i].movements_path); } }));
  };
  draw();
  const toggle = ctx.mode === "detailed" ? h("div", { class: "seg small-seg" }, [6, 12, 36].map((n) =>
    h("button", { class: n === range ? "on" : "", type: "button", onclick: (e) => { range = n; e.currentTarget.parentNode.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.currentTarget)); ctx.track("toggle", { module: "cashflow" }); draw(); } }, `${n}m`))) : null;
  return {
    body: h("div", {}, toggle, holder,
      h("div", { class: "legend-inline" }, h("span", {}, h("i", { class: "sw", style: { background: IN_OUT.in } }), "In"), h("span", {}, h("i", { class: "sw", style: { background: IN_OUT.out } }), "Out (without transfers to your own accounts)"))),
    trace: { label: "Last month's payments", path: full.at(-1)?.movements_path },
    widget: () => { const ms = full.slice(-6); return { title: "Money in and out (6 months)", custom: { format: "declarative", spec: { type: "bar", currency: "CHF", x_label: "Month",
      data: ms.flatMap((m) => [{ label: month(m.month, { year: true }), series: "In", value: m.income }, { label: month(m.month, { year: true }), series: "Out", value: m.spending }]) }, source: { movements_query: full.at(-1)?.movements_path.split("?")[1] }, prompt: "Show my income and spending of the last 6 months", created_by: CREATED_BY } }; },
  };
}

// --- assets over time -------------------------------------------------------------------------------------

function networth(ctx) {
  const f = ctx.facts;
  const hist = f.history, classes = f.asset_classes;
  const k = f.kpis;
  const widget = () => ({ title: "Financial assets over time", custom: { format: "declarative", spec: { type: "line", currency: "CHF",
    data: hist.filter((_, i) => i % 3 === 0 || i === hist.length - 1).flatMap((r) => classes.map((c) => ({ label: month(r.month, { year: true }), series: c, value: r[c] }))) }, prompt: "How did my assets develop?", created_by: CREATED_BY } });
  if (ctx.mode !== "detailed") {
    return {
      body: h("div", {},
        h("div", { class: "kpi-row" }, kpi("Financial assets", chf(k.financial_assets, { round: true }), `${chf(k.financial_assets_change_12m, { round: true, sign: true })} in 12 months`)),
        sparkline(hist.map((r) => r.total), { height: 70 }),
        h("div", { class: "muted small" }, `${month(hist[0].month, { year: true, long: true })} – today`)),
      widget,
    };
  }
  const yearAgo = hist[Math.max(hist.length - 13, 0)], now = hist.at(-1);
  return {
    body: views(ctx, "networth", [
      { label: "Chart", render: () => h("div", {},
        lineChart({ labels: hist.map((r) => month(r.month, { year: true })), stacked: true, height: 220, tipFmt: (v) => chf(v, { round: true }),
          series: classes.map((c) => ({ name: c, color: CLASS_COLORS[c], values: hist.map((r) => r[c]) })) }),
        h("div", { class: "legend-inline" }, classes.map((c) => h("span", {}, h("i", { class: "sw", style: { background: CLASS_COLORS[c] } }), `${c} ${chf(now[c], { round: true })}`)))) },
      { label: "Table", render: () => table([
        { label: "Asset class", render: (c) => h("span", {}, h("i", { class: "sw", style: { background: CLASS_COLORS[c] } }), c) },
        { label: "Today", num: true, render: (c) => chf(now[c], { round: true }) },
        { label: "12m change", num: true, render: (c) => chf(now[c] - yearAgo[c], { round: true, sign: true }) },
        { label: "Share", num: true, render: (c) => pct(now[c] / now.total, 1) },
      ], classes, { footer: { "Asset class": "Total", Today: chf(now.total, { round: true }) } }) },
    ]),
    widget,
  };
}

function yearly(ctx) {
  const f = ctx.facts, classes = f.asset_classes, years = f.yearly;
  const labels = years.map((y) => (y.ytd ? `${y.year} today` : `End ${y.year}`));
  return {
    body: views(ctx, "yearly", [
      { label: "Chart", render: () => barChart({ labels, series: classes.map((c) => ({ name: c, color: CLASS_COLORS[c], values: years.map((y) => y[c]) })), height: 190, tipFmt: (v) => chf(v, { round: true }) }) },
      { label: "Returns", render: () => h("div", {},
        table([
          { label: "Year", render: (r) => (r.ytd ? `${r.year} YTD` : r.year) },
          ...classes.map((c) => ({ label: c, num: true, render: (r) => {
            const x = r.classes[c];
            return x ? h("span", { title: `${x.method}; gain ${chf(x.gain, { round: true, sign: true })}` }, x.return === null || x.return === undefined ? "–" : pct(x.return, 1)) : "–";
          } })),
        ], f.returns || []),
        h("p", { class: "muted small" }, "Investments and pillar 3a: money-weighted (Modified Dietz), so your deposits don't count as performance. Cash: interest ÷ average balance; interest is booked at year end.")) },
      { label: "Table", render: () => table([
        { label: "Year", render: (y) => (y.ytd ? `${y.year} YTD` : y.year) },
        ...classes.map((c) => ({ label: c, num: true, render: (y) => chf(y[c], { round: true }) })),
        { label: "Total", num: true, render: (y) => h("b", {}, chf(y.total, { round: true })) },
        { label: "Δ", num: true, render: (y) => { const i = years.indexOf(y); return i ? pct(y.total / years[i - 1].total - 1, 1) : "–"; } },
      ], years) },
    ]),
    widget: () => ({ title: "Assets year by year", custom: { format: "declarative", spec: { type: "bar", currency: "CHF", stacked: true,
      data: years.flatMap((y, i) => classes.map((c) => ({ label: labels[i], series: c, value: y[c] }))) }, prompt: "Show the yearly progression of my asset classes", created_by: CREATED_BY } }),
  };
}

// --- portfolio ----------------------------------------------------------------------------------------------

function performance(ctx) {
  const p = ctx.facts.portfolio;
  const s = p.series;
  return {
    body: h("div", {},
      h("div", { class: "kpi-row" },
        kpi("Value", chf(p.value, { round: true })), kpi("Paid in", chf(p.invested, { round: true })),
        kpi("Gain", chf(p.gain, { round: true, sign: true }), p.invested ? pct(p.gain / p.invested, 1) : null)),
      lineChart({ labels: s.map((x) => month(x.date.slice(0, 7), { year: true })), height: 170, minZero: false, tipFmt: (v) => chf(v, { round: true }),
        series: [{ name: "Value", color: PALETTE[1], values: s.map((x) => x.value), area: true }, { name: "Paid in", color: PALETTE[2], dashed: true, values: s.map((x) => x.invested) }] }),
      ctx.facts.drawdown ? h("div", { class: "kpi-row" },
        kpi("Max drawdown", pct(ctx.facts.drawdown.max_pct, 1), ctx.facts.drawdown.peak_month ? `${month(ctx.facts.drawdown.peak_month, { year: true })} → ${month(ctx.facts.drawdown.trough_month, { year: true })}` : "since start"),
        kpi("From the peak now", pct(ctx.facts.drawdown.current_pct, 1), "adjusted for your deposits")) : null,
      h("p", { class: "muted small" }, `12 months: ${chf(p.value_change_1y, { round: true, sign: true })}, incl. ${chf(p.net_contributions_1y, { round: true })} paid in. Past performance is no guide to the future; not investment advice.`)),
    trace: { label: "Open portfolio", path: p.path },
    widget: () => ({ title: "Portfolio value vs. paid in", custom: { format: "declarative", spec: { type: "line", currency: "CHF",
      data: s.flatMap((x) => [{ label: month(x.date.slice(0, 7), { year: true }), series: "Value", value: x.value }, { label: month(x.date.slice(0, 7), { year: true }), series: "Paid in", value: x.invested }]) }, prompt: "How did my portfolio perform compared with what I paid in?", created_by: CREATED_BY } }),
  };
}

// The bank's data is in German; show the usual English terms.
const LABEL_EN = { Aktien: "Equities", Obligationen: "Bonds", Immobilien: "Real estate", Rohstoffe: "Commodities", Liquidität: "Cash",
  Welt: "World", Schweiz: "Switzerland", Schwellenländer: "Emerging markets", Europa: "Europe", Nordamerika: "North America" };
const en = (label) => LABEL_EN[label] || label;

function allocation(ctx) {
  const p = ctx.facts.portfolio;
  const d = (rows) => donut({ items: rows.map((r, i) => ({ label: en(r.label), value: r.value_chf, color: PALETTE[i % PALETTE.length] })), size: 120, fmt: (v) => chf(v, { round: true }) });
  const target = ctx.profile?.allocation_target;
  const vsTarget = () => {
    const rows = p.allocation.asset_class;
    if (!target) return targetEditor(ctx, rows, null);
    return h("div", {},
      h("div", { class: "target-rows" }, rows.map((r) => {
        const want = (target[r.label] ?? 0) * 100, have = r.weight_pct, off = have - want;
        return h("div", { class: `target-row ${Math.abs(off) > 10 ? "off" : ""}` },
          h("div", { class: "target-head" }, h("span", {}, en(r.label)), h("span", { class: "muted small" }, `${have.toFixed(0)}% · target ${want.toFixed(0)}% · ${off >= 0 ? "+" : ""}${off.toFixed(0)}pp`)),
          h("div", { class: "target-track" }, h("div", { class: "target-fill", style: { width: `${Math.min(have, 100)}%` } }),
            h("div", { class: "target-mark", style: { left: `${Math.min(want, 100)}%` }, title: "Your target" })));
      })),
      details("Change target", targetEditor(ctx, rows, target), ctx, "allocation"));
  };
  const conc = ctx.facts.concentration;
  return {
    body: views(ctx, "allocation", [
      { label: "Vs. target", render: vsTarget },
      { label: "Class", render: () => d(p.allocation.asset_class) },
      { label: "Currency", render: () => d(p.allocation.currency) },
      { label: "Region", render: () => d(p.allocation.region) },
      { label: "Positions", render: () => h("div", {},
        conc ? h("div", { class: "kpi-row" },
          kpi("Biggest position", `${conc.top_pct.toFixed(0)}%`, conc.all_diversified ? "a diversified fund" : conc.top_name),
          kpi("Top 3", `${conc.top3_pct.toFixed(0)}%`), kpi("Foreign currency", `${conc.foreign_currency_pct.toFixed(0)}%`)) : null,
        table([
          { label: "Position", render: (x) => h("span", { title: x.isin }, x.name) },
          { label: "Value", num: true, render: (x) => chf(x.value, { round: true }) },
          { label: "%", num: true, render: (x) => x.weight_pct.toFixed(1) },
        ], p.positions)) },
    ]),
    trace: { label: "Open positions", path: "/portfolio?tab=allocation" },
    widget: () => ({ title: "Portfolio by asset class", custom: { format: "declarative", spec: { type: "donut", currency: "CHF", data: p.allocation.asset_class.map((r) => ({ label: en(r.label), value: r.value_chf })) }, prompt: "Show my portfolio allocation", created_by: CREATED_BY } }),
  };
}

/** Inputs for the customer's own allocation target (shares in %, must add up to 100). Information only. */
function targetEditor(ctx, rows, current) {
  const values = Object.fromEntries(rows.map((r) => [r.label, current ? Math.round((current[r.label] ?? 0) * 100) : Math.round(r.weight_pct)]));
  const sum = h("span", { class: "muted small" });
  const update = () => { const t = Object.values(values).reduce((a, b) => a + (Number(b) || 0), 0); sum.textContent = `Total ${t}%`; sum.classList.toggle("error", t !== 100); };
  const inputs = rows.map((r) => h("label", { class: "field" }, h("span", {}, en(r.label)),
    h("input", { type: "number", min: 0, max: 100, step: 1, value: values[r.label], oninput: (e) => { values[r.label] = Number(e.target.value); update(); } })));
  update();
  return h("div", { class: "target-editor" },
    current ? null : h("p", { class: "muted small" }, "Set your own target allocation to compare against. It's your plan; we only show the difference, never a recommendation."),
    h("div", { class: "goal-form" }, inputs), sum,
    h("div", { class: "row-buttons" },
      h("button", { class: "btn btn-primary btn-small", onclick: () => {
        const total = Object.values(values).reduce((a, b) => a + (Number(b) || 0), 0);
        if (total !== 100) { sum.classList.add("error"); return; }
        ctx.patch({ allocation_target: Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v / 100])) }, "Target saved");
      } }, current ? "Save target" : "Set target"),
      current ? h("button", { class: "btn btn-ghost btn-small", onclick: () => ctx.patch({ clear_target: true }, "Target removed") }, "Remove target") : null));
}

function fees(ctx) {
  const rows = (ctx.facts.fees || []).filter((x) => x.total > 0);
  const last = rows.at(-1);
  return {
    body: h("div", {},
      last ? h("div", { class: "kpi-row" }, kpi(`Fees ${last.year}${last.year === ctx.facts.today.slice(0, 4) ? " so far" : ""}`, chf(last.total, { round: last.total >= 100 }), `bank ${chf(last.bank)} · trading ${chf(last.trading)}`)) : null,
      table([
        { label: "Year", render: (r) => r.year },
        { label: "Bank", num: true, render: (r) => chf(r.bank) },
        { label: "Trading", num: true, render: (r) => chf(r.trading) },
        { label: "Total", num: true, render: (r) => h("b", {}, chf(r.total)) },
      ], rows, { onRow: (r) => { if (r.bank_ids.length) { ctx.track("trace", { module: "fees" }); ctx.nav(`/movements?ids=${r.bank_ids.join(",")}`); } } }),
      h("p", { class: "muted small" }, "Fund running costs (TER) are not in the bank data, so they're not included.")),
  };
}

// --- mortgage ---------------------------------------------------------------------------------------------

function mortgage(ctx) {
  const L = ctx.facts.loans, today = ctx.facts.today;
  const next = L.tranches[0];
  const maxMonths = Math.max(...L.tranches.map((t) => t.months_to_maturity), 12);
  const timeline = h("div", { class: "timeline" }, L.tranches.map((t) =>
    h("button", { class: "tl-row clickable", type: "button", onclick: () => { ctx.track("trace", { module: "mortgage" }); ctx.nav(t.path); } },
      h("div", { class: "tl-label" }, h("b", {}, t.product), h("span", { class: "muted small" }, `${chf(t.balance, { round: true })} · ${t.rate}%`)),
      h("div", { class: "tl-track" }, h("div", { class: `tl-bar ${t.months_to_maturity <= 6 ? "soon" : ""}`, style: { width: `${(t.months_to_maturity / maxMonths) * 100}%` } }),
        h("span", { class: "tl-end small" }, day(t.maturity_date, { weekday: false, year: true }))))));
  return {
    body: h("div", {},
      h("div", { class: "kpi-row" },
        kpi("Mortgage", chf(L.total, { round: true }), `${L.tranches.length} tranches`),
        kpi("Interest per year", chf(L.annual_interest, { round: true }), `${Number(today.slice(0, 4)) - 1}: ${chf(L.interest_last_year, { round: true })} paid`),
        kpi("Next renewal", day(next.maturity_date, { weekday: false, year: true }), `in ${next.months_to_maturity} months`)),
      timeline,
      daysUntil(next.maturity_date, today) < 200 ? h("p", { class: "muted small" }, "Renewal offers usually arrive 3–6 months before maturity.") : null),
    trace: { label: `${Number(today.slice(0, 4)) - 1} interest bookings`, path: L.interest_last_year_ids.length ? `/movements?ids=${L.interest_last_year_ids.join(",")}` : L.path },
    widget: () => ({ title: "Mortgage tranches", custom: { format: "declarative", spec: { type: "table", currency: "CHF",
      columns: [{ key: "product", label: "Tranche" }, { key: "balance", label: "Balance", format: "currency" }, { key: "rate", label: "Rate", format: "percent" }, { key: "maturity", label: "Matures", format: "date" }],
      rows: L.tranches.map((t) => ({ product: t.product, balance: t.balance, rate: t.rate, maturity: t.maturity_date })) }, prompt: "When do my mortgage tranches mature?", created_by: CREATED_BY } }),
  };
}

// --- key figures ------------------------------------------------------------------------------------------

function kpis(ctx) {
  const k = ctx.facts.kpis;
  const go = (path) => () => { ctx.track("trace", { module: "kpis" }); ctx.nav(path); };
  const diff = k.spending_mtd - k.spending_mtd_baseline;
  return {
    body: h("div", { class: "kpi-grid" },
      kpi("Liquidity", chf(k.liquidity, { round: true }), "all accounts except pillar 3a", go("/accounts")),
      kpi("Spent this month", chf(k.spending_mtd, { round: true }), `${diff >= 0 ? "▲" : "▼"} ${chf(Math.abs(diff), { round: true })} vs. usual`, go(k.spending_mtd_path)),
      k.savings_rate_12m !== null ? kpi("Savings rate", pct(k.savings_rate_12m, 1), "last 12 months") : null,
      kpi("Financial assets", chf(k.financial_assets, { round: true }), `${chf(k.financial_assets_change_12m, { round: true, sign: true })} in 12 months`, go("/accounts"))),
  };
}

export const MODULES = { status, dream, actions, money_left: moneyLeft, upcoming, goals, support, spending, cashflow, networth, yearly, performance, allocation, mortgage, kpis, fees };
