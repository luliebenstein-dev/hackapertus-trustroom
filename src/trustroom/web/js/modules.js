// The building blocks of every TrustRoom. Each module renders in one of three variants
// (simple / balanced / detailed) from the same facts. Numbers come only from the backend facts,
// and every module links to the bookings or page its numbers are based on.
//
// A module is (ctx) => { body, trace?, widget? }
//   ctx: { facts, mode, tone, nav(path), track(kind, extra), narrative }
//   trace: { label, path }  → "Show the bookings" link under the module
//   widget: () => widget object for POST /dashboards/{id}/widgets (see starter/docs/custom-widgets.md)

import { barChart, CLASS_COLORS, donut, hbars, lineChart, PALETTE, sparkline } from "./charts.js";
import { dream } from "./dream.js";
import { chf, day, daysUntil, h, icon, iconEl, month, pct, relDay, short } from "./util.js";

const CREATED_BY = "Adaptive TrustRoom";
const SEVERITY = {
  urgent: { label: "Do this now", icon: "alert" },
  attention: { label: "Worth a look", icon: "eye" },
  info: { label: "Good to know", icon: "info" },
  good: { label: "All good", icon: "check" },
};

const HEADLINES = {
  reassuring: { good: () => "Nothing to worry about", attention: (n) => (n > 1 ? "You're doing fine. A few things are worth a look" : "You're doing fine. One thing is worth a look"), urgent: () => "Something needs your attention" },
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

const table = (columns, rows, { footer, onRow } = {}) =>
  h("div", { class: "table-wrap" },
    h("table", {},
      h("thead", {}, h("tr", {}, columns.map((c) => h("th", { class: c.num ? "num" : "" }, c.label)))),
      h("tbody", {}, rows.map((r, i) =>
        h("tr", { class: onRow ? "clickable" : "", onclick: onRow ? () => onRow(r, i) : null },
          columns.map((c) => h("td", { class: c.num ? "num" : "" }, c.render ? c.render(r) : r[c.key]))))),
      footer ? h("tfoot", {}, h("tr", {}, columns.map((c) => h("td", { class: c.num ? "num" : "" }, footer[c.key ?? c.label] ?? "")))) : null,
    ));

const openAlerts = (f) => f.alerts.filter((a) => a.severity !== "good");
const goodAlerts = (f) => f.alerts.filter((a) => a.severity === "good");

// --- status ---------------------------------------------------------------------------------

function status(ctx) {
  const f = ctx.facts;
  const n = openAlerts(f).filter((a) => a.severity !== "info").length;
  const headline = HEADLINES[ctx.tone][f.status](n);
  const sev = SEVERITY[f.status];
  const narrative = h("p", { class: "narrative" }, ctx.narrative?.text || h("span", { class: "skeleton" }, " "));
  const source = ctx.narrative?.source === "apertus"
    ? h("div", { class: "source-note" }, iconEl("shield", 14), "Written by Apertus from your data. Numbers checked against your accounts.")
    : null;

  if (ctx.mode === "detailed") {
    return {
      body: h("div", { class: `status-strip sev-${f.status}` },
        h("span", { class: "dot" }),
        h("div", {}, h("strong", {}, headline), h("div", { class: "muted small" }, ctx.narrative?.text || "")),
        h("div", { class: "strip-kpis" },
          h("span", {}, "Liquidity ", h("b", {}, chf(f.kpis.liquidity, { round: true }))),
          h("span", {}, "Financial assets ", h("b", {}, chf(f.kpis.financial_assets, { round: true }))),
          f.kpis.savings_rate_12m !== null ? h("span", {}, "Savings rate 12m ", h("b", {}, pct(f.kpis.savings_rate_12m, 1))) : null)),
    };
  }
  const good = goodAlerts(f);
  return {
    body: h("div", { class: `hero sev-${f.status} hero-${ctx.mode}` },
      h("div", { class: "hero-icon", html: icon(sev.icon, ctx.mode === "simple" ? 34 : 26) }),
      h("div", { class: "hero-text" },
        h("div", { class: "hero-greeting" }, `Hello ${f.customer.first_name}`),
        h("h2", {}, headline), narrative, source,
        good.length ? h("ul", { class: "ticks" }, good.slice(0, 3).map((a) => h("li", {}, iconEl("check", 16), a.title))) : null)),
  };
}

// --- actions --------------------------------------------------------------------------------

function actions(ctx) {
  const f = ctx.facts;
  const items = openAlerts(f).sort((a, b) => ["urgent", "attention", "info"].indexOf(a.severity) - ["urgent", "attention", "info"].indexOf(b.severity));
  const go = (a) => { ctx.track("trace", { module: "actions" }); ctx.nav(a.action.path); };

  if (ctx.mode === "simple") {
    const card = (a) => h("div", { class: `action-card sev-${a.severity}` },
      h("div", { class: "pill" }, iconEl(SEVERITY[a.severity].icon, 14), SEVERITY[a.severity].label),
      h("h3", {}, h("button", { class: "compose-link", type: "button", "data-compose": JSON.stringify({ piece: "actions", alert: a.id }), title: "See how this fits together" }, a.title)), h("p", {}, a.simple),
      a.action ? h("button", { class: "btn btn-primary btn-big", onclick: () => go(a) }, a.action.label, iconEl("arrow", 18)) : null);
    const first = items.slice(0, 3).map(card);
    const rest = items.slice(3);
    return { body: h("div", { class: "stack" }, first, rest.length ? details(`${rest.length} more thing${rest.length > 1 ? "s" : ""}`, h("div", { class: "stack" }, rest.map(card)), ctx, "actions") : null) };
  }
  return {
    body: h("ul", { class: "alert-list" }, items.map((a) =>
      h("li", { class: `sev-${a.severity}` },
        h("span", { class: "sev-icon", html: icon(SEVERITY[a.severity].icon, 16) }),
        h("div", { class: "alert-main" },
          h("div", { class: "alert-title" }, h("button", { class: "compose-link", type: "button", "data-compose": JSON.stringify({ piece: "actions", alert: a.id }), title: "See how this fits together" }, a.title)),
          h("div", { class: "muted small" }, ctx.mode === "detailed" ? `${a.simple} ${a.detail && a.detail !== a.title ? "· " + a.detail : ""}` : a.simple)),
        a.action ? h("button", { class: "btn btn-ghost btn-small", onclick: () => go(a) }, a.action.label) : null))),
  };
}

// --- money left until payday ----------------------------------------------------------------

function moneyLeft(ctx) {
  const f = ctx.facts, ml = f.money_left;
  const left = ml.after_bills;
  const tight = ml.projected_buffer < 0;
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
    h("p", { class: "muted small" }, `You usually spend about ${chf(ml.typical_everyday_per_day)} a day on everyday things (last 90 days), around ${chf(ml.expected_everyday, { round: true })} until payday.`));
  const trace = { label: "Show scheduled payments", path: "/payments?tab=pending" };
  const widget = () => ({
    title: `Left until payday (${day(ml.until, { weekday: false })})`,
    custom: { format: "declarative", spec: { type: "kpi", value: left, currency: "CHF", subtitle: `${ml.account_name} after scheduled bills`, footnote: `As of ${day(f.today, { weekday: false })}: balance ${chf(ml.balance)} − bills ${chf(ml.bills_total)}` }, prompt: "How much is left until payday?", created_by: CREATED_BY },
  });

  if (ctx.mode === "simple") {
    return {
      body: h("div", { class: "money-left simple" },
        h("div", { class: "muted" }, `Until payday · ${day(ml.until)} (${ml.days} days)`),
        h("div", { class: `big-number ${left < 0 ? "neg" : ""}` }, chf(left, { round: true })),
        h("div", { class: "lead" }, left >= 0 ? `left after your bills. That's about ${chf(ml.per_day, { round: ml.per_day >= 20 })} a day.` : "more in bills than on your account."),
        bar,
        tight && left >= 0 ? h("p", { class: "gentle" }, iconEl("heart", 16), ` You usually spend about ${chf(ml.typical_everyday_per_day, { round: true })} a day, so this month will be tight. That's okay; see the free help below.`) : null,
        details("How is this calculated?", breakdown, ctx, "money_left")),
      trace, widget,
    };
  }
  if (ctx.mode === "balanced") {
    return {
      body: h("div", { class: "money-left" },
        h("div", { class: "kpi-row" }, kpi("Left after bills", chf(left, { round: true }), `until ${day(ml.until)} · ${ml.days} days`), kpi("Per day", chf(ml.per_day, { round: true }), `usually ${chf(ml.typical_everyday_per_day, { round: true })}/day`)),
        bar, legend, details("Show the calculation", breakdown, ctx, "money_left")),
      trace, widget,
    };
  }
  return {
    body: h("div", { class: "money-left" },
      h("div", { class: "kpi-row" },
        kpi("Balance", chf(ml.balance, { round: true }), ml.account_name),
        kpi("Bills to payday", chf(ml.bills_total, { round: true }), `${ml.bills.length} items, ${chf(ml.to_own_accounts, { round: true })} to own accounts`),
        kpi("Free", chf(left, { round: true }), `${chf(ml.per_day, { round: true })}/day · ${ml.days}d`),
        kpi("Projected buffer", chf(ml.projected_buffer, { round: true }), `after ~${chf(ml.typical_everyday_per_day, { round: true })}/day everyday spend`)),
      bar, legend, breakdown),
    trace, widget,
  };
}

// --- upcoming payments ------------------------------------------------------------------------

function upcoming(ctx) {
  const f = ctx.facts;
  const items = f.upcoming_30;
  const total = items.reduce((s, u) => s + u.amount, 0);
  const trace = { label: "Open payments", path: "/payments?tab=pending" };
  const widget = () => ({
    title: "Payments in the next 30 days",
    custom: { format: "declarative", spec: { type: "table", currency: "CHF",
      columns: [{ key: "due_date", label: "Due", format: "date" }, { key: "payee", label: "Payee" }, { key: "amount", label: "Amount", format: "currency" }],
      rows: items.map((u) => ({ due_date: u.due_date, payee: u.payee, amount: u.amount })), footer: { payee: "Total", amount: Math.round(total * 100) / 100 } },
    prompt: "Which payments are due in the next 30 days?", created_by: CREATED_BY },
  });
  if (ctx.mode === "simple") {
    const next = items.slice(0, 4);
    return {
      body: h("div", {},
        h("ul", { class: "bill-list" }, next.map((u) =>
          h("li", {},
            h("div", { class: "date-chip" }, h("b", {}, day(u.due_date, { weekday: false }).split(" ")[0]), h("span", {}, day(u.due_date, { weekday: false }).split(" ")[1])),
            h("div", { class: "bill-main" }, h("div", {}, u.payee), h("div", { class: "muted small" }, `${relDay(u.due_date, f.today)}${u.to_own_account ? " · to your savings" : ""}`)),
            h("div", { class: "bill-amount" }, chf(u.amount, { round: u.amount >= 100 }))))),
        items.length > 4 ? details(`${items.length - 4} more in the next 30 days`, h("ul", { class: "bill-list compact" }, items.slice(4).map((u) => h("li", {}, h("div", { class: "bill-main" }, `${day(u.due_date, { weekday: false })} · ${u.payee}`), h("div", { class: "bill-amount" }, chf(u.amount))))), ctx, "upcoming") : null,
        h("p", { class: "muted small" }, `Total next 30 days: ${chf(total, { round: true })}`)),
      trace, widget,
    };
  }
  const cols = [
    { label: "Due", render: (u) => day(u.due_date) },
    { label: "Payee", render: (u) => h("div", {}, u.payee, ctx.mode === "detailed" ? h("div", { class: "muted small" }, u.description || "") : null) },
    ctx.mode === "detailed" ? { label: "Account", render: (u) => u.account_id } : null,
    { label: "Amount", num: true, render: (u) => chf(u.amount) },
  ].filter(Boolean);
  return { body: table(cols, items, { footer: { Payee: "Total next 30 days", Amount: chf(total) } }), trace, widget };
}

// --- goals ------------------------------------------------------------------------------------

function goals(ctx) {
  const f = ctx.facts;
  return {
    body: h("div", { class: "stack" }, f.goals.map((g) =>
      h("button", { class: "goal clickable", type: "button", onclick: () => { ctx.track("trace", { module: "goals" }); ctx.nav(g.path); } },
        h("div", { class: "goal-head" }, h("span", {}, g.account_name), h("span", { class: "muted" }, `${chf(g.current, { round: true })} of ${chf(g.target, { round: true })}`)),
        h("div", { class: "progress" }, h("div", { style: { width: `${g.progress * 100}%` } })),
        h("div", { class: "muted small" },
          g.progress >= 1 ? "Goal reached." :
          g.eta_month ? `${Math.round(g.progress * 100)}% · at the current pace around ${month(g.eta_month, { long: true, year: true })}` :
          g.monthly_change_6m < 0 ? `${Math.round(g.progress * 100)}% · recently down about ${chf(-g.monthly_change_6m, { round: true })} a month${g.progress < 0.5 ? ". Small steps help it grow again." : ""}` :
          `${Math.round(g.progress * 100)}%`),
        ctx.mode !== "simple" ? h("div", { class: "muted small" }, g.label) : null))),
    widget: () => ({ title: "Savings goals", custom: { format: "declarative", spec: { type: "table", currency: "CHF",
      columns: [{ key: "goal", label: "Goal" }, { key: "current", label: "Saved", format: "currency" }, { key: "target", label: "Target", format: "currency" }, { key: "progress", label: "Progress", format: "percent" }],
      rows: f.goals.map((g) => ({ goal: g.label, current: g.current, target: g.target, progress: Math.round(g.progress * 1000) / 10 })) }, prompt: "How far am I with my savings goals?", created_by: CREATED_BY } }),
  };
}

// --- free help ----------------------------------------------------------------------------------

function support() {
  const link = (name, url, text) => h("li", {}, h("a", { href: url, target: "_blank", rel: "noopener" }, name), h("div", { class: "muted small" }, text));
  return {
    body: h("div", { class: "support" },
      h("p", {}, iconEl("heart", 16), " Money is tight for many families at times. You don't have to sort it out alone. Advice in Switzerland is free and confidential:"),
      h("ul", { class: "help-links" },
        link("Budgetberatung Schweiz", "https://www.budgetberatung.ch", "Help with planning your household budget"),
        link("Schuldenberatung Schweiz", "https://www.schulden.ch", "Free debt counselling, also when bills pile up")),
      h("p", { class: "muted small" }, "Your TrustRoom never offers you new loans or credit.")),
  };
}

// --- spending by category -----------------------------------------------------------------------

function spending(ctx) {
  const f = ctx.facts;
  const last = f.categories.last_month, avg3 = f.categories.last_3_months;
  const go = (row) => { ctx.track("trace", { module: "spending" }); ctx.nav(row.path); };
  const color = (i) => PALETTE[i % PALETTE.length];
  const avgOf = (cat) => avg3.rows.find((r) => r.category === cat)?.monthly_avg || 0;
  const widget = () => {
    const top = last.rows.slice(0, 6), rest = last.rows.slice(6).reduce((s, r) => s + r.total, 0);
    return { title: `Spending by category, ${month(last.label, { long: true, year: true })}`, custom: { format: "declarative", spec: { type: "donut", currency: "CHF",
      data: [...top.map((r) => ({ label: r.category, value: r.total, booking_ids: r.booking_ids.slice(0, 150) })), ...(rest ? [{ label: "Everything else", value: Math.round(rest * 100) / 100 }] : [])],
      footnote: "Categorised by the TrustRoom from booking text and counterparty" }, prompt: "Where did my money go last month?", created_by: CREATED_BY } };
  };
  const trace = { label: `Show ${month(last.label, { long: true })} payments`, path: f.months.find((m) => m.month === last.label)?.movements_path };

  if (ctx.mode === "simple") {
    const top = last.rows.slice(0, 4), rest = last.rows.slice(4).reduce((s, r) => s + r.total, 0);
    return {
      body: h("div", {}, h("p", { class: "muted" }, `In ${month(last.label, { long: true })} your money went to:`),
        hbars([...top.map((r, i) => ({ label: r.category, value: r.total, color: color(i), onClick: () => go(r) })), ...(rest ? [{ label: "Everything else", value: rest, color: "#C2C8C8" }] : [])], { fmt: (v) => chf(v, { round: true }) })),
      trace, widget,
    };
  }
  if (ctx.mode === "balanced") {
    return {
      body: h("div", {}, h("p", { class: "muted small" }, `${month(last.label, { long: true, year: true })} · the line marks your 3-month average`),
        hbars(last.rows.slice(0, 7).map((r, i) => ({ label: r.category, value: r.total, marker: avgOf(r.category), markerLabel: "3-month average", color: color(i), onClick: () => go(r),
          sub: avgOf(r.category) ? `${r.total > avgOf(r.category) ? "▲" : "▼"} ${chf(Math.abs(r.total - avgOf(r.category)), { round: true })} vs. average` : null })), { fmt: (v) => chf(v, { round: true }) })),
      trace, widget,
    };
  }
  // detailed: 12 months stacked by top categories + table
  const months12 = f.months.filter((m) => !m.partial).slice(-12);
  const topCats = f.categories.last_12_months.rows.slice(0, 7).map((r) => r.category);
  const REST = "Everything else";
  const series = [...topCats, REST].map((cat, i) => ({
    name: cat, color: i < topCats.length ? color(i) : "#C2C8C8",
    values: months12.map((m) => (cat === REST ? Object.entries(m.by_cat).filter(([k]) => !topCats.includes(k)).reduce((s, [, v]) => s + v, 0) : m.by_cat[cat] || 0)),
  }));
  const y12 = Object.fromEntries(f.categories.last_12_months.rows.map((r) => [r.category, r.monthly_avg]));
  return {
    body: h("div", {},
      barChart({ labels: months12.map((m) => month(m.month, { year: true })), series, stacked: true, height: 240, tipFmt: (v) => chf(v, { round: true }),
        onClick: (i) => { ctx.track("trace", { module: "spending" }); ctx.nav(months12[i].movements_path); } }),
      h("div", { class: "legend-inline" }, series.map((s) => h("span", {}, h("i", { class: "sw", style: { background: s.color } }), s.name))),
      table([
        { label: "Category", render: (r) => r.category },
        { label: month(last.label, { year: true }), num: true, render: (r) => chf(r.total, { round: true }) },
        { label: "Ø 3m", num: true, render: (r) => chf(avgOf(r.category), { round: true }) },
        { label: "Ø 12m", num: true, render: (r) => chf(y12[r.category] || 0, { round: true }) },
        { label: "Δ vs 12m", num: true, render: (r) => (y12[r.category] ? pct(r.total / y12[r.category] - 1) : "new") },
        { label: "Bookings", num: true, render: (r) => r.count },
      ], last.rows, { onRow: go })),
    trace, widget,
  };
}

// --- cash flow ----------------------------------------------------------------------------------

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
        kpi("In", chf(inc, { round: true }), `${range} months`), kpi("Out", chf(out, { round: true }), `Ø ${chf(out / range, { round: true })}/month`),
        kpi("Saved", chf(inc - out, { round: true }), inc > 0 ? `${pct((inc - out) / inc, 1)} of income` : "")),
      barChart({ labels: ms.map((m) => month(m.month, { year: range > 12 })), series: [{ name: "In", color: "#2E6B66", values: ms.map((m) => m.income) }, { name: "Out", color: "#E0A458", values: ms.map((m) => m.spending) }],
        height: 210, tipFmt: (v) => chf(v, { round: true }), onClick: (i) => { ctx.track("trace", { module: "cashflow" }); ctx.nav(ms[i].movements_path); } }),
      h("div", { class: "legend-inline" }, h("span", {}, h("i", { class: "sw", style: { background: "#2E6B66" } }), "Money in"), h("span", {}, h("i", { class: "sw", style: { background: "#E0A458" } }), "Money out (without transfers to your own accounts)")));
  };
  draw();
  const toggle = ctx.mode === "detailed" ? h("div", { class: "seg small-seg" }, [6, 12, 36].map((n) =>
    h("button", { class: n === range ? "on" : "", onclick: (e) => { range = n; e.target.parentNode.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.target)); ctx.track("toggle", { module: "cashflow" }); draw(); } }, `${n}m`))) : null;
  return {
    body: h("div", {}, toggle, holder),
    trace: { label: "Show last month's payments", path: full.at(-1)?.movements_path },
    widget: () => { const ms = full.slice(-6); return { title: "Money in and out (6 months)", custom: { format: "declarative", spec: { type: "bar", currency: "CHF", x_label: "Month",
      data: ms.flatMap((m) => [{ label: month(m.month, { year: true }), series: "In", value: m.income }, { label: month(m.month, { year: true }), series: "Out", value: m.spending }]) }, source: { movements_query: full.at(-1)?.movements_path.split("?")[1] }, prompt: "Show my income and spending of the last 6 months", created_by: CREATED_BY } }; },
  };
}

// --- assets over time ---------------------------------------------------------------------------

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
        sparkline(hist.map((r) => r.total), { height: 60 }),
        h("div", { class: "muted small" }, `${month(hist[0].month, { year: true, long: true })} – today. Accounts${classes.includes("Pillar 3a") ? ", pillar 3a" : ""}${classes.includes("Investments") ? " and investments" : ""}.`)),
      widget,
    };
  }
  const yearAgo = hist[Math.max(hist.length - 13, 0)], now = hist.at(-1);
  return {
    body: h("div", {},
      lineChart({ labels: hist.map((r) => month(r.month, { year: true })), stacked: true, height: 250, tipFmt: (v) => chf(v, { round: true }),
        series: classes.map((c) => ({ name: c, color: CLASS_COLORS[c], values: hist.map((r) => r[c]) })) }),
      table([
        { label: "Asset class", render: (c) => h("span", {}, h("i", { class: "sw", style: { background: CLASS_COLORS[c] } }), c) },
        { label: "Today", num: true, render: (c) => chf(now[c], { round: true }) },
        { label: "12m change", num: true, render: (c) => chf(now[c] - yearAgo[c], { round: true, sign: true }) },
        { label: "Share", num: true, render: (c) => pct(now[c] / now.total, 1) },
      ], classes, { footer: { "Asset class": "Total", Today: chf(now.total, { round: true }) } }),
      f.loans ? h("p", { class: "muted small" }, `Not included: mortgage of ${chf(f.loans.total, { round: true })} (see Mortgage) and the property value.`) : null),
    widget,
  };
}

function yearly(ctx) {
  const f = ctx.facts, classes = f.asset_classes, years = f.yearly;
  const labels = years.map((y) => (y.ytd ? `${y.year} (today)` : `End ${y.year}`));
  return {
    body: h("div", {},
      barChart({ labels, series: classes.map((c) => ({ name: c, color: CLASS_COLORS[c], values: years.map((y) => y[c]) })), height: 230, tipFmt: (v) => chf(v, { round: true }) }),
      table([
        { label: "Year", render: (y) => (y.ytd ? `${y.year} YTD` : y.year) },
        ...classes.map((c) => ({ label: c, num: true, render: (y) => chf(y[c], { round: true }) })),
        { label: "Total", num: true, render: (y) => h("b", {}, chf(y.total, { round: true })) },
        { label: "Δ year", num: true, render: (y) => { const i = years.indexOf(y); return i ? pct(y.total / years[i - 1].total - 1, 1) : "–"; } },
      ], years)),
    widget: () => ({ title: "Assets year by year", custom: { format: "declarative", spec: { type: "bar", currency: "CHF", stacked: true,
      data: years.flatMap((y, i) => classes.map((c) => ({ label: labels[i], series: c, value: y[c] }))) }, prompt: "Show the yearly progression of my asset classes", created_by: CREATED_BY } }),
  };
}

// --- portfolio ----------------------------------------------------------------------------------

function performance(ctx) {
  const p = ctx.facts.portfolio;
  const s = p.series;
  return {
    body: h("div", {},
      h("div", { class: "kpi-row" },
        kpi("Portfolio value", chf(p.value, { round: true })), kpi("Paid in (total)", chf(p.invested, { round: true })),
        kpi("Gain", chf(p.gain, { round: true, sign: true }), p.invested ? pct(p.gain / p.invested, 1) : null),
        kpi("12 months", chf(p.value_change_1y, { round: true, sign: true }), `incl. ${chf(p.net_contributions_1y, { round: true })} paid in`)),
      lineChart({ labels: s.map((x) => month(x.date.slice(0, 7), { year: true })), height: 230, minZero: false, tipFmt: (v) => chf(v, { round: true }),
        series: [{ name: "Value", color: "#E0A458", values: s.map((x) => x.value), area: true }, { name: "Paid in since " + month(s[0].date.slice(0, 7), { year: true }), color: "#5C7C9C", dashed: true, values: s.map((x) => x.invested) }] }),
      h("p", { class: "muted small" }, "Past performance is no guide to the future. This is an overview of your data, not investment advice.")),
    trace: { label: "Open portfolio", path: p.path },
    widget: () => ({ title: "Portfolio value vs. paid in", custom: { format: "declarative", spec: { type: "line", currency: "CHF",
      data: s.flatMap((x) => [{ label: month(x.date.slice(0, 7), { year: true }), series: "Value", value: x.value }, { label: month(x.date.slice(0, 7), { year: true }), series: "Paid in", value: x.invested }]) }, prompt: "How did my portfolio perform compared with what I paid in?", created_by: CREATED_BY } }),
  };
}

function allocation(ctx) {
  const p = ctx.facts.portfolio;
  const d = (title, rows) => h("div", { class: "alloc" }, h("div", { class: "alloc-title" }, title),
    donut({ items: rows.map((r, i) => ({ label: r.label, value: r.value_chf, color: PALETTE[i % PALETTE.length] })), size: 130, fmt: (v) => chf(v, { round: true }) }));
  return {
    body: h("div", {},
      h("div", { class: "alloc-grid" }, d("Asset class", p.allocation.asset_class), d("Currency", p.allocation.currency), d("Region", p.allocation.region)),
      table([
        { label: "Position", render: (x) => h("div", {}, x.name, h("div", { class: "muted small" }, `${x.isin} · ${x.currency}`)) },
        { label: "Class", render: (x) => x.asset_class },
        { label: "Value", num: true, render: (x) => chf(x.value, { round: true }) },
        { label: "Weight", num: true, render: (x) => `${x.weight_pct.toFixed(1)}%` },
      ], p.positions)),
    trace: { label: "Open positions", path: "/portfolio?tab=allocation" },
    widget: () => ({ title: "Portfolio by asset class", custom: { format: "declarative", spec: { type: "donut", currency: "CHF", data: p.allocation.asset_class.map((r) => ({ label: r.label, value: r.value_chf })) }, prompt: "Show my portfolio allocation", created_by: CREATED_BY } }),
  };
}

// --- mortgage -----------------------------------------------------------------------------------

function mortgage(ctx) {
  const L = ctx.facts.loans, today = ctx.facts.today;
  const next = L.tranches[0];
  const maxMonths = Math.max(...L.tranches.map((t) => t.months_to_maturity), 12);
  const timeline = h("div", { class: "timeline" }, L.tranches.map((t) =>
    h("button", { class: "tl-row clickable", type: "button", onclick: () => { ctx.track("trace", { module: "mortgage" }); ctx.nav(t.path); } },
      h("div", { class: "tl-label" }, h("b", {}, t.product), h("span", { class: "muted small" }, `${chf(t.balance, { round: true })} · ${t.rate}%`)),
      h("div", { class: "tl-track" }, h("div", { class: `tl-bar ${t.months_to_maturity <= 6 ? "soon" : ""}`, style: { width: `${(t.months_to_maturity / maxMonths) * 100}%` } }),
        h("span", { class: "tl-end small" }, day(t.maturity_date, { weekday: false, year: true }))))));
  const body = [
    h("div", { class: "kpi-row" },
      kpi("Mortgage", chf(L.total, { round: true }), `${L.tranches.length} tranches`),
      kpi("Interest per year", chf(L.annual_interest, { round: true })),
      kpi("Next renewal", day(next.maturity_date, { weekday: false, year: true }), `${next.months_to_maturity} months · ${next.product}`)),
    timeline,
  ];
  if (ctx.mode === "detailed") {
    body.push(table([
      { label: "Tranche", render: (t) => `${t.loan_id} · ${t.product}` }, { label: "Balance", num: true, render: (t) => chf(t.balance, { round: true }) },
      { label: "Rate", num: true, render: (t) => `${t.rate}% ${t.rate_type}` }, { label: "Matures", render: (t) => day(t.maturity_date, { weekday: false, year: true }) },
      { label: "Interest/yr", num: true, render: (t) => chf(t.annual_interest, { round: true }) },
    ], L.tranches));
  }
  body.push(h("p", { class: "muted small" }, `Mortgage interest paid in ${Number(today.slice(0, 4)) - 1}: ${chf(L.interest_last_year)}. ${daysUntil(next.maturity_date, today) < 200 ? "Renewal offers usually arrive 3–6 months before maturity." : ""}`));
  return {
    body: h("div", {}, body),
    trace: { label: `Show ${Number(today.slice(0, 4)) - 1} interest bookings`, path: L.interest_last_year_ids.length ? `/movements?ids=${L.interest_last_year_ids.join(",")}` : L.path },
    widget: () => ({ title: "Mortgage tranches", custom: { format: "declarative", spec: { type: "table", currency: "CHF",
      columns: [{ key: "product", label: "Tranche" }, { key: "balance", label: "Balance", format: "currency" }, { key: "rate", label: "Rate", format: "percent" }, { key: "maturity", label: "Matures", format: "date" }],
      rows: L.tranches.map((t) => ({ product: t.product, balance: t.balance, rate: t.rate, maturity: t.maturity_date })) }, prompt: "When do my mortgage tranches mature?", created_by: CREATED_BY } }),
  };
}

// --- key figures --------------------------------------------------------------------------------

function kpis(ctx) {
  const f = ctx.facts, k = f.kpis;
  const go = (path) => () => { ctx.track("trace", { module: "kpis" }); ctx.nav(path); };
  const diff = k.spending_mtd - k.spending_mtd_baseline;
  return {
    body: h("div", { class: "kpi-grid" },
      kpi("Liquidity", chf(k.liquidity, { round: true }), "all accounts except pillar 3a", go("/accounts")),
      kpi("Spent this month", chf(k.spending_mtd, { round: true }), `${diff >= 0 ? "▲" : "▼"} ${chf(Math.abs(diff), { round: true })} vs. usual by today`, go(k.spending_mtd_path)),
      k.savings_rate_12m !== null ? kpi("Savings rate", pct(k.savings_rate_12m, 1), `last 12 months · ${chf(k.income_12m - k.spending_12m, { round: true })}`) : null,
      kpi("Financial assets", chf(k.financial_assets, { round: true }), `${chf(k.financial_assets_change_12m, { round: true, sign: true })} in 12 months`, go("/accounts"))),
  };
}

export const MODULES = { status, dream, actions, money_left: moneyLeft, upcoming, goals, support, spending, cashflow, networth, yearly, performance, allocation, mortgage, kpis };
