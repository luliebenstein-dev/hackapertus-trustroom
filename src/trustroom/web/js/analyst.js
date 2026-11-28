// The analyst's room (detailed view): five desks, Cockpit, Cash flow, Spending, Wealth and Portfolio, with one period
// for all of them and a "compare with the previous period" switch. Every figure comes from the bank's facts
// (app/insights.py); the browser only adds up, averages and compares them over the chosen period.
//
// Layout rule: each desk opens with a row of key figures, then one wide main chart, then the detail that explains
// it (breakdowns, tables). Clicking a month or a category focuses the detail on it.

import { axis, barChart, barPath, chartBox, CLASS_COLORS, donut, hbars, IN_OUT, lineChart, niceScale, PALETTE, smooth, sparkline, xLabels } from "./charts.js";
import { animateIn } from "./motion.js";
import { chf, esc, fill, h, iconEl, month } from "./util.js";

const state = { range: 12, compare: true, month: null, cat: null, sort: {} };

export function analystSections(f) {
  return [
    { id: "overview", label: "Cockpit", icon: "gauge" },
    { id: "cashflow", label: "Cash flow", icon: "flow" },
    { id: "spending", label: "Spending", icon: "receipt" },
    { id: "wealth", label: "Wealth", icon: "trend" },
    ...(f.portfolio?.positions?.length ? [{ id: "portfolio", label: "Portfolio", icon: "pie" }] : []),
  ];
}

// --- data over the chosen period ------------------------------------------------------------------------------

export const closed = (f) => f.months.filter((m) => !m.partial);
export const sum = (a, fn = (x) => x) => a.reduce((s, x) => s + (fn(x) || 0), 0);
export const avg = (a, fn) => (a.length ? sum(a, fn) / a.length : 0);
export const rate = (ms) => sum(ms, (m) => m.net) / (sum(ms, (m) => m.income) || 1);

function periods(f) {
  const all = closed(f), n = Math.min(state.range, all.length);
  const cur = all.slice(-n);
  const prev = state.compare && all.length >= 2 * n ? all.slice(-2 * n, -n) : null;
  return { all, cur, prev, n };
}

function catTotals(ms) {
  const t = {};
  for (const m of ms) for (const [k, v] of Object.entries(m.by_cat || {})) t[k] = (t[k] || 0) + v;
  return t;
}

const EN = { Aktien: "Equities", Obligationen: "Bonds", Welt: "World", Schweiz: "Switzerland", Europa: "Europe", Schwellenländer: "Emerging markets",
  Immobilien: "Real estate", Rohstoffe: "Commodities", Geldmarkt: "Money market", Gold: "Gold", Nordamerika: "North America" };
const en = (s) => EN[s] || s;
const ACCOUNT_TYPE = { current: "Current account", savings: "Savings", pillar3a: "Pillar 3a", depot: "Securities" };
export const pctTxt = (x, d = 1) => (x === null || x === undefined ? "–" : `${(x * 100).toFixed(d)}%`);
export const monthLong = (ym) => month(ym, { long: true, year: true });

// --- small parts ------------------------------------------------------------------------------------------------

/** ▲ 4.2% (relative change) or ▲ 1.3 pp (for rates); green when the change is good for the customer. */
export function delta(cur, prev, { goodUp = true, points = false, title = "vs. the previous period" } = {}) {
  if (prev === null || prev === undefined || cur === null || cur === undefined) return null;
  const c = points ? (cur - prev) * 100 : prev ? (cur - prev) / Math.abs(prev) * 100 : null;
  if (c === null || !Number.isFinite(c)) return null;
  const dir = Math.abs(c) < 0.05 ? 0 : Math.sign(c);
  const tone = dir === 0 ? "flat" : (dir > 0) === goodUp ? "good" : "bad";
  return h("span", { class: `az-delta ${tone}`, title }, `${dir > 0 ? "▲" : dir < 0 ? "▼" : "■"} ${Math.abs(c).toFixed(1)}${points ? " pp" : "%"}`);
}

export function panel(title, body, { sub, tools, span = 12, module, foot } = {}) {
  return h("section", { class: "module az-panel", style: { gridColumn: `span ${span}` }, "data-module": module || null,
    "data-vt": `az-${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}` },
    h("div", { class: "az-head" },
      h("div", { class: "az-titles" }, h("h3", {}, title), sub ? h("p", { class: "az-sub" }, sub) : null),
      tools ? h("div", { class: "az-tools" }, tools) : null),
    h("div", { class: "az-body" }, body),
    foot ? h("div", { class: "az-foot" }, foot) : null);
}

export function stat({ label, value, sub, spark, color, change, tone, go }) {
  // a div, not a button, so the sparkline can measure its width; keyboard works through role and Enter
  return h("div", { class: `az-stat${tone ? ` tone-${tone}` : ""}${go ? " az-go" : ""}`, role: go ? "button" : null, tabindex: go ? "0" : null,
    onclick: go || null, onkeydown: go ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } } : null,
    title: go ? "Open the details" : null },
    h("div", { class: "az-stat-top" }, h("span", { class: "az-stat-label" }, label), change),
    h("div", { class: "az-stat-value" }, value),
    sub ? h("div", { class: "az-stat-sub" }, sub) : null,
    spark && spark.length > 1 ? h("div", { class: "az-spark" }, sparkline(spark, { color: color || PALETTE[0], height: 30 })) : null);
}

export const stats = (...items) => {
  const tiles = items.filter(Boolean);
  return h("div", { class: "az-stats", style: { gridColumn: "span 12", "--n": String(tiles.length) }, "data-module": "kpis", "data-vt": "az-stats" }, tiles);
};

function seg(options, value, onChange) {
  return h("div", { class: "seg az-seg", role: "group" }, options.map(([v, label]) =>
    h("button", { type: "button", class: v === value ? "on" : "", "aria-pressed": v === value ? "true" : "false", onclick: () => onChange(v) }, label)));
}

export function legend(items) {
  return h("div", { class: "legend-inline az-legend" }, items.map(([label, color, kind]) =>
    h("span", {}, h("i", { class: `sw${kind === "line" ? " sw-line" : kind === "dash" ? " sw-dash" : ""}`, style: { background: kind === "dash" ? "none" : color, borderColor: color } }), label)));
}

/** A table whose columns sort on click (numbers high to low first). */
export function sortTable(key, columns, rows, { height } = {}) {
  const wrap = h("div", { class: "az-table-wrap", style: height ? { maxHeight: `${height}px` } : null });
  const draw = () => {
    const st = state.sort[key];
    const sorted = st ? [...rows].sort((a, b) => {
      const va = columns[st.i].value(a), vb = columns[st.i].value(b);
      return (va > vb ? 1 : va < vb ? -1 : 0) * st.dir;
    }) : rows;
    fill(wrap, h("table", { class: "az-table" },
      h("thead", {}, h("tr", {}, columns.map((c, i) => h("th", {
        class: `${c.num ? "num" : ""}${st?.i === i ? " sorted" : ""}`, title: "Sort by this column", "aria-sort": st?.i === i ? (st.dir > 0 ? "ascending" : "descending") : null,
        onclick: () => { const cur = state.sort[key]; state.sort[key] = { i, dir: cur?.i === i ? -cur.dir : c.num ? -1 : 1 }; draw(); },
      }, c.label, h("span", { class: "az-sort", "aria-hidden": "true" }, st?.i === i ? (st.dir > 0 ? "↑" : "↓") : "↕"))))),
      h("tbody", {}, sorted.map((r) => h("tr", {}, columns.map((c) => h("td", { class: c.num ? "num" : "" }, c.render ? c.render(r) : c.value(r))))))));
  };
  draw();
  return wrap;
}

export const meter = (share, color = "var(--primary)") => h("span", { class: "az-meter" }, h("span", { style: { width: `${Math.max(Math.min(share, 1), 0) * 100}%`, background: color } }));

// --- charts made for the desks ------------------------------------------------------------------------------------

/** Money in and out as paired bars, what was kept as a line; a click picks the month. */
export function flowChart({ ms, selected, onPick, height = 250 }) {
  const labels = ms.map((m) => month(m.month, { year: ms.length > 12 || m.month.endsWith("-01") }));
  return chartBox((W, H) => {
    const left = 50, right = W - 10, top = 12, bottom = H - 26;
    const { lo, hi, step } = niceScale(Math.min(0, ...ms.map((m) => m.net)), Math.max(...ms.flatMap((m) => [m.income, m.spending]), 1));
    const y = (v) => bottom - ((v - lo) / (hi - lo)) * (bottom - top);
    const band = (right - left) / ms.length, gw = Math.min(band * 0.66, 34), bw = (gw - 2) / 2, r = Math.min(3, bw / 2);
    let bars = "", cols = "";
    ms.forEach((m, i) => {
      const x0 = left + band * i + (band - gw) / 2;
      const dim = selected !== null && selected !== i ? ' opacity="0.32"' : "";
      bars += `<path d="${barPath(x0, y(m.income), bw, y(0) - y(m.income), r)}" fill="${IN_OUT.in}"${dim} class="bar" style="--d:${i * 22}ms"/>`;
      bars += `<path d="${barPath(x0 + bw + 2, y(m.spending), bw, y(0) - y(m.spending), r)}" fill="${IN_OUT.out}"${dim} class="bar" style="--d:${i * 22 + 30}ms"/>`;
      const tip = `${monthLong(m.month)}\nIn: ${chf(m.income, { round: true })}\nOut: ${chf(m.spending, { round: true })}\nKept: ${chf(m.net, { round: true, sign: true })} (${pctTxt(m.savings_rate, 0)})`;
      cols += `<rect x="${(left + band * i).toFixed(1)}" y="${top}" width="${band.toFixed(1)}" height="${bottom - top}" fill="transparent" class="hover-col clickable" data-i="${i}" data-tip="${esc(tip)}"/>`;
    });
    const pts = ms.map((m, i) => [left + band * i + band / 2, y(m.net)]);
    const line = `<path d="${smooth(pts)}" fill="none" stroke="#17252B" stroke-width="1.6" stroke-linecap="round"/>`
      + pts.map(([x, yy], i) => `<circle cx="${x.toFixed(1)}" cy="${yy.toFixed(1)}" r="${selected === i ? 4.5 : 2.6}" fill="${ms[i].net < 0 ? "#B23A2E" : "#fff"}" stroke="#17252B" stroke-width="1.4"/>`).join("");
    const zero = `<line x1="${left}" x2="${right}" y1="${y(0).toFixed(1)}" y2="${y(0).toFixed(1)}" class="gl zero"/>`;
    const every = Math.ceil(ms.length / Math.max(Math.floor((right - left) / 46), 1));
    return `<svg width="${W}" height="${H}" class="flow">${axis(lo, hi, top, bottom, left, right, short2, step)}${zero}<g>${bars}</g><g class="reveal">${line}</g>${cols}${xLabels(labels, (i) => left + band * i + band / 2, bottom, W, every)}</svg>`;
  }, { height, onClick: (i) => onPick(i) });
}

const short2 = (v) => { const a = Math.abs(v); const s = a >= 1000 ? `${(a / 1000).toFixed(a >= 10000 || a % 1000 === 0 ? 0 : 1)}k` : `${Math.round(a)}`; return (v < 0 ? "−" : "") + s; };

/** Grouped bars that may go below zero (returns). */
export function signedBars({ labels, series, height = 220, fmt, tipFmt }) {
  return chartBox((W, H) => {
    const left = 48, right = W - 8, top = 12, bottom = H - 26;
    const vals = series.flatMap((s) => s.values.filter((v) => v !== null && v !== undefined));
    const { lo, hi, step } = niceScale(Math.min(...vals, 0), Math.max(...vals, 0.0001));
    const y = (v) => bottom - ((v - lo) / (hi - lo)) * (bottom - top);
    const band = (right - left) / labels.length, gw = Math.min(band * 0.62, series.length * 28), bw = (gw - 3 * (series.length - 1)) / series.length;
    let bars = "";
    labels.forEach((l, i) => series.forEach((s, si) => {
      const v = s.values[i], x = left + band * i + (band - gw) / 2 + si * (bw + 3);
      if (v === null || v === undefined) {
        bars += `<text x="${(x + bw / 2).toFixed(1)}" y="${(y(0) - 5).toFixed(1)}" class="tick" text-anchor="middle" data-tip="${esc(`${l} · ${s.name}: not booked yet`)}">·</text>`;
        return;
      }
      const top0 = Math.min(y(v), y(0)), hh = Math.max(Math.abs(y(v) - y(0)), 1);
      const d = v >= 0 ? barPath(x, top0, bw, hh, Math.min(3, bw / 2)) : `M${x.toFixed(1)},${top0.toFixed(1)}h${bw.toFixed(1)}v${hh.toFixed(1)}h${(-bw).toFixed(1)}Z`;
      bars += `<path d="${d}" fill="${s.color}" class="bar${v < 0 ? " neg" : ""}" style="--d:${i * 70 + si * 35}ms" data-tip="${esc(`${l} · ${s.name}: ${(tipFmt || fmt)(v)}`)}"/>`;
    }));
    const zero = `<line x1="${left}" x2="${right}" y1="${y(0).toFixed(1)}" y2="${y(0).toFixed(1)}" class="gl zero"/>`;
    return `<svg width="${W}" height="${H}" class="bars">${axis(lo, hi, top, bottom, left, right, fmt, step)}${zero}<g>${bars}</g>${xLabels(labels, (i) => left + band * i + band / 2, bottom, W, 1)}</svg>`;
  }, { height });
}

/** One month as a waterfall: income, each category taking its share, what was kept. Adds up to the franc. */
export function waterfall(m) {
  const cats = Object.entries(m.by_cat || {}).sort((a, b) => b[1] - a[1]);
  const shown = cats.slice(0, 8), rest = sum(cats.slice(8), (c) => c[1]);
  if (rest > 0) shown.push([`${cats.length - 8} more categories`, rest]);
  const rows = [{ label: "Income", from: 0, to: m.income, kind: "in", v: m.income }];
  let run = m.income;
  for (const [c, v] of shown) { rows.push({ label: c, from: run - v, to: run, kind: "out", v: -v }); run -= v; }
  rows.push({ label: m.net >= 0 ? "Kept" : "Overspent", from: Math.min(0, m.net), to: Math.max(0, m.net), kind: m.net >= 0 ? "kept" : "neg", v: m.net });
  const lo = Math.min(0, ...rows.map((r) => r.from)), hi = Math.max(...rows.map((r) => r.to), 1);
  const x = (v) => ((v - lo) / (hi - lo)) * 100;
  return h("div", { class: "az-wf" }, rows.map((r, i) =>
    h("div", { class: `az-wf-row ${r.kind}`, "data-tip": `${r.label}: ${chf(r.v, { round: true, sign: r.kind !== "in" })}` },
      h("span", { class: "az-wf-label", title: r.label }, r.label),
      h("span", { class: "az-wf-track" },
        lo < 0 ? h("i", { class: "az-wf-zero", style: { left: `${x(0)}%` } }) : null,
        h("span", { class: "az-wf-bar", style: { left: `${x(r.from)}%`, width: `${Math.max(x(r.to) - x(r.from), 0.4)}%`, "--d": `${i * 55}ms` } })),
      h("span", { class: "az-wf-value num" }, chf(r.v, { round: true, sign: r.kind === "out" || r.kind === "neg" })))));
}

/** Categories × months: how dark a cell is shows the month against that category's own highest month. */
export function heatmap(ms, cats, onPick) {
  const grid = h("div", { class: "az-heat", style: { gridTemplateColumns: `minmax(130px, 200px) repeat(${ms.length}, minmax(0, 1fr)) 92px` } });
  grid.append(h("div", { class: "az-heat-corner" }, "per month"),
    ...ms.map((m, i) => h("div", { class: "az-heat-m" }, ms.length <= 12 || i % 3 === 0 ? month(m.month, { year: m.month.endsWith("-01") || i === 0 }) : "")),
    h("div", { class: "az-heat-m num" }, "Ø"));
  for (const c of cats) {
    const vals = ms.map((m) => m.by_cat?.[c] || 0), max = Math.max(...vals, 1);
    grid.append(
      h("button", { class: `az-heat-label${state.cat === c ? " on" : ""}`, type: "button", title: c, onclick: () => onPick(c) }, c),
      ...vals.map((v, i) => h("div", { class: "az-heat-cell", style: { background: v ? `color-mix(in srgb, #1F5C55 ${Math.round(8 + (v / max) * 84)}%, #F3F0EA)` : "#F6F4EF", "--d": `${i * 12}ms` },
        "data-tip": `${c} · ${monthLong(ms[i].month)}: ${chf(v, { round: true })}` })),
      h("div", { class: "az-heat-avg num" }, chf(avg(vals), { round: true })));
  }
  return grid;
}

// --- the desks ------------------------------------------------------------------------------------------------

function toolbar(f, ctx) {
  const { all, cur, prev } = periods(f);
  const opts = [6, 12, 24, 36].filter((n, i, a) => n <= all.length || a[i - 1] < all.length).map((n) => [n, n >= all.length ? "All" : `${n}M`]);
  return h("div", { class: "az-toolbar", "data-vt": "az-toolbar" },
    h("div", { class: "az-tb-group" }, h("span", { class: "az-tb-label" }, "Period"),
      seg(opts, state.range, (n) => { state.range = n; state.month = null; animateIn(); ctx.rerender(); })),
    h("label", { class: "az-switch" },
      h("input", { type: "checkbox", checked: state.compare ? true : null, onchange: (e) => { state.compare = e.target.checked; ctx.rerender(); } }),
      h("span", { class: "az-switch-ui", "aria-hidden": "true" }), "Compare with the previous period"),
    h("span", { class: "az-tb-meta" }, iconEl("calendar", 14),
      `${monthLong(cur[0].month)} – ${monthLong(cur.at(-1).month)} · ${cur.length} closed months`,
      state.compare && !prev ? h("span", { class: "az-tb-note" }, " · no earlier period of the same length") : null));
}

function cockpit(ctx) {
  const f = ctx.facts, { cur, prev } = periods(f), p = f.portfolio;
  const hist = f.history.slice(-(cur.length + 1));
  const first = hist[0], last = hist.at(-1);
  const classes = f.asset_classes || Object.keys(CLASS_COLORS);
  const series = p?.series?.slice(-(cur.length + 1)) || [];
  return [
    // The cockpit: one headline per desk, each opening its desk; the charts live on the desks (each shown once).
    stats(
      stat({ label: "Net worth", value: chf(last.total, { round: true }), change: delta(last.total, first.total), go: () => ctx.go("wealth"),
        sub: `${chf(last.total - first.total, { round: true, sign: true })} since ${month(first.month, { long: true, year: true })}`, spark: hist.map((x) => x.total) }),
      stat({ label: "Cash & savings", value: chf(last["Cash & savings"], { round: true }), change: delta(last["Cash & savings"], first["Cash & savings"]), go: () => ctx.go("wealth"),
        sub: `${pctTxt(last["Cash & savings"] / last.total, 0)} of your net worth`, spark: hist.map((x) => x["Cash & savings"]), color: CLASS_COLORS["Cash & savings"] }),
      stat({ label: "Pillar 3a", value: chf(last["Pillar 3a"], { round: true }), change: delta(last["Pillar 3a"], first["Pillar 3a"]), go: () => ctx.go("wealth"),
        sub: `${chf(f.kpis.pillar3a_in_12m, { round: true })} paid in over 12 months`, spark: hist.map((x) => x["Pillar 3a"]), color: "#5E9483" }),
      p ? stat({ label: "Portfolio", value: chf(p.value, { round: true }), go: () => ctx.go("portfolio"),
        change: h("span", { class: `az-delta ${p.performance_1y_pct < 0 ? "bad" : "good"}`, title: "Performance over 12 months, without your deposits" }, `${p.performance_1y_pct < 0 ? "▼" : "▲"} ${Math.abs(p.performance_1y_pct).toFixed(1)}% 1y`),
        sub: `${chf(p.gain, { round: true, sign: true })} over the cost of all purchases`, spark: series.map((x) => x.value), color: CLASS_COLORS.Investments }) : null,
      stat({ label: "Savings rate", value: pctTxt(rate(cur)), change: prev ? delta(rate(cur), rate(prev), { points: true }) : null, go: () => ctx.go("cashflow"),
        sub: `${chf(sum(cur, (m) => m.net), { round: true, sign: true })} kept in ${cur.length} months`, spark: cur.map((m) => m.savings_rate) }),
      stat({ label: "Spending a month", value: chf(avg(cur, (m) => m.spending), { round: true }), go: () => ctx.go("spending"),
        change: prev ? delta(avg(cur, (m) => m.spending), avg(prev, (m) => m.spending), { goodUp: false }) : null,
        sub: `average over ${cur.length} months`, spark: cur.map((m) => m.spending), color: IN_OUT.out }),
    ),
    ctx.card("actions", 6),
    ctx.card("money_left", 6),
    ctx.card("upcoming", 8),
    panel("Where it sits", h("div", { class: "az-mix" },
      donut({ items: classes.map((c) => ({ label: c, value: last[c], color: CLASS_COLORS[c] })), size: 150, fmt: (v) => chf(v, { round: true }), center: short2(last.total) }),
      h("div", { class: "az-mix-rows" }, classes.map((c) => h("div", { class: "az-mix-row" },
        h("span", {}, h("i", { class: "sw", style: { background: CLASS_COLORS[c] } }), c),
        h("b", { class: "num" }, pctTxt(last[c] / last.total, 0)))))),  // the amounts are in the tiles above
    { span: 4, module: "allocation", sub: "Shares of your net worth today" }),
  ];
}

function cashflowDesk(ctx) {
  const f = ctx.facts, { cur, prev } = periods(f);
  const pick = cur.findIndex((m) => m.month === state.month);
  const sel = pick >= 0 ? pick : cur.length - 1;
  const m = cur[sel];
  const best = [...cur].sort((a, b) => b.net - a.net)[0], worst = [...cur].sort((a, b) => a.net - b.net)[0];
  const all = closed(f);
  const rolling = cur.map((x) => { const i = all.indexOf(x); const w = all.slice(Math.max(0, i - 11), i + 1); return rate(w) * 100; });
  return [
    stats(
      stat({ label: "Money in", value: chf(sum(cur, (x) => x.income), { round: true }), change: prev ? delta(sum(cur, (x) => x.income), sum(prev, (x) => x.income)) : null,
        sub: `${chf(avg(cur, (x) => x.income), { round: true })} a month`, spark: cur.map((x) => x.income) }),
      stat({ label: "Money out", value: chf(sum(cur, (x) => x.spending), { round: true }), change: prev ? delta(sum(cur, (x) => x.spending), sum(prev, (x) => x.spending), { goodUp: false }) : null,
        sub: `${chf(avg(cur, (x) => x.spending), { round: true })} a month`, spark: cur.map((x) => x.spending), color: IN_OUT.out }),
      stat({ label: "Kept", value: chf(sum(cur, (x) => x.net), { round: true, sign: true }), change: prev ? delta(sum(cur, (x) => x.net), sum(prev, (x) => x.net)) : null,
        sub: `${chf(avg(cur, (x) => x.net), { round: true, sign: true })} a month`, spark: cur.map((x) => x.net) }),
      stat({ label: "Months in the plus", value: `${cur.filter((x) => x.net >= 0).length} of ${cur.length}`, sub: "more came in than went out" }),
      stat({ label: "Best month", value: chf(best.net, { round: true, sign: true }), sub: monthLong(best.month), tone: "good" }),
      stat({ label: "Weakest month", value: chf(worst.net, { round: true, sign: true }), sub: monthLong(worst.month), tone: worst.net < 0 ? "bad" : null }),
    ),
    panel("Money in and out", h("div", {},
      flowChart({ ms: cur, selected: sel, onPick: (i) => { state.month = cur[i].month; ctx.rerender(); }, height: 270 }),
      legend([["In", IN_OUT.in], ["Out (without transfers to your own accounts)", IN_OUT.out], ["Kept", "#17252B", "line"]])),
    { module: "cashflow", sub: "Click a month to see where its money went." }),
    panel(`${monthLong(m.month)}, taken apart`, waterfall(m), {
      span: 7, module: "cashflow", sub: `${chf(m.income, { round: true })} in, ${chf(m.spending, { round: true })} out: ${pctTxt(m.savings_rate, 0)} kept`,
      tools: h("div", { class: "az-step" },
        h("button", { class: "icon-btn small", type: "button", title: "Previous month", "aria-label": "Previous month", disabled: sel === 0 ? true : null, onclick: () => { state.month = cur[sel - 1].month; ctx.rerender(); }, html: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 6L9 12l5.5 6"/></svg>' }),
        h("button", { class: "icon-btn small", type: "button", title: "Next month", "aria-label": "Next month", disabled: sel === cur.length - 1 ? true : null, onclick: () => { state.month = cur[sel + 1].month; ctx.rerender(); }, html: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9.5 6L15 12l-5.5 6"/></svg>' })),
      foot: h("button", { class: "trace", type: "button", onclick: () => ctx.nav(m.movements_path) }, iconEl("list", 14), `Payments in ${monthLong(m.month)}`) }),
    panel("Savings rate", h("div", {},
      lineChart({ labels: cur.map((x) => month(x.month, { year: true })), height: 220, minZero: true, fmt: (v) => `${Math.round(v)}%`, tipFmt: (v) => `${v.toFixed(1)}%`,
        series: [{ name: "Each month", color: PALETTE[2], values: cur.map((x) => x.savings_rate * 100), area: true },
          { name: "Over the last 12 months", color: "#17252B", dashed: true, values: rolling }] }),
      legend([["Each month", PALETTE[2]], ["Over the last 12 months", "#17252B", "dash"]])),
    { span: 5, module: "cashflow", sub: "Below zero: more went out than came in that month." }),
    panel("Month by month", sortTable("months", [
      { label: "Month", value: (x) => x.month, render: (x) => monthLong(x.month) },
      { label: "In", num: true, value: (x) => x.income, render: (x) => chf(x.income, { round: true }) },
      { label: "Out", num: true, value: (x) => x.spending, render: (x) => chf(x.spending, { round: true }) },
      { label: "Kept", num: true, value: (x) => x.net, render: (x) => h("span", { class: x.net < 0 ? "neg" : "" }, chf(x.net, { round: true, sign: true })) },
      { label: "Rate", num: true, value: (x) => x.savings_rate, render: (x) => h("span", { class: "az-rate" }, meter(Math.max(x.savings_rate, 0), x.savings_rate < 0 ? "#B23A2E" : "var(--primary)"), pctTxt(x.savings_rate, 0)) },
    ], [...cur].reverse(), { height: 380 }), { module: "cashflow", sub: "Click a column to sort." }),
  ];
}

function spendingDesk(ctx) {
  const f = ctx.facts, { cur, prev } = periods(f);
  const tot = catTotals(cur), ptot = prev ? catTotals(prev) : null;
  const cats = Object.entries(tot).sort((a, b) => b[1] - a[1]);
  if (!state.cat || !tot[state.cat]) state.cat = cats[0]?.[0] || null;
  const pickCat = (c) => { state.cat = c; ctx.rerender(); };
  const half = Math.floor(cur.length / 2);
  const trend = (c) => { const a = avg(cur.slice(0, half), (m) => m.by_cat?.[c]), b = avg(cur.slice(half), (m) => m.by_cat?.[c]); return a ? (b - a) / a : null; };
  const c = state.cat, vals = cur.map((m) => m.by_cat?.[c] || 0);
  const row12 = f.categories?.last_12_months?.rows?.find((r) => r.category === c);
  const totalAll = sum(cur, (m) => m.spending);
  const mtd = f.kpis.spending_mtd, base = f.kpis.spending_mtd_baseline;
  return [
    stats(
      (() => {  // not the period's total (Cash flow shows it as "Money out") nor the cockpit's average: the most expensive month
        const top = cur.reduce((a, m) => (m.spending > a.spending ? m : a), cur[0]);
        return stat({ label: "Most expensive month", value: chf(top.spending, { round: true }), sub: monthLong(top.month), spark: cur.map((m) => m.spending), color: IN_OUT.out });
      })(),
      stat({ label: "This month so far", value: chf(mtd, { round: true }), change: delta(mtd, base, { goodUp: false, title: "vs. what you usually spend by this day" }), sub: `usually ${chf(base, { round: true })} by today` }),
      stat({ label: "Fixed costs", value: chf(f.fixed_monthly, { round: true }), sub: "a month, average of the last 3 months" }),
      stat({ label: "Biggest category", value: cats[0][0], sub: `${chf(cats[0][1] / cur.length, { round: true })} a month · ${pctTxt(cats[0][1] / totalAll, 0)} of all` }),
      stat({ label: "Categories", value: String(cats.length), sub: ptot ? `${cats.filter(([k]) => !ptot[k]).length || "none"} new vs. the previous period` : "with spending in the period" }),
    ),
    panel("Ranking", hbars(cats.slice(0, 8).map(([k, v], i) => {
      const p = ptot?.[k] !== undefined ? ptot[k] / prev.length : null;
      const ch = p ? (v / cur.length - p) / p : null;
      return { label: k, value: v / cur.length, color: k === c ? "#1F5C55" : "#A9C6BB", marker: p || null, markerLabel: "previous period",
        sub: ch === null ? (prev ? "new in this period" : `${pctTxt(v / totalAll, 0)} of all spending`) : `${ch > 0 ? "▲" : "▼"} ${Math.abs(ch * 100).toFixed(0)}% vs. previous · ${pctTxt(v / totalAll, 0)} of all`,
        onClick: () => pickCat(k) };
    }), { fmt: (v) => chf(v, { round: true }) }),
    { span: 5, module: "spending", sub: prev ? "Per month · line = the previous period" : "Per month over the period" }),
    panel("Trends", h("div", { class: "az-multiples" }, cats.slice(0, 12).map(([k, v]) => {
      const t = trend(k);
      return h("button", { class: `az-multiple${k === c ? " on" : ""}`, type: "button", onclick: () => pickCat(k) },
        h("div", { class: "az-mult-head" }, h("span", { class: "az-mult-name", title: k }, k),
          t === null ? null : h("span", { class: `az-delta ${Math.abs(t) < 0.03 ? "flat" : t > 0 ? "bad" : "good"}` }, `${t > 0 ? "▲" : "▼"} ${Math.abs(t * 100).toFixed(0)}%`)),
        h("div", { class: "az-mult-value num" }, chf(v / cur.length, { round: true }), h("span", {}, " / month")),
        sparkline(cur.map((m) => m.by_cat?.[k] || 0), { color: k === c ? "#1F5C55" : "#8A9196", height: 30 }));
    })), { span: 7, module: "spending", sub: "Second half of the period vs. the first half" }),
    panel(c, h("div", {},
      h("div", { class: "az-facts" },
        h("span", {}, "Average ", h("b", { class: "num" }, chf(avg(vals), { round: true })), " a month"),
        h("span", {}, "Highest ", h("b", { class: "num" }, chf(Math.max(...vals), { round: true })), ` in ${monthLong(cur[vals.indexOf(Math.max(...vals))].month)}`),
        h("span", {}, "Share ", h("b", { class: "num" }, pctTxt(tot[c] / totalAll, 1)), " of all spending")),
      barChart({ labels: cur.map((m) => month(m.month, { year: cur.length > 12 || m.month.endsWith("-01") })), height: 210, tipFmt: (v) => chf(v, { round: true }),
        series: [{ name: c, color: "#1F5C55", values: vals }] })),
    { module: "spending", sub: "The category you picked, month by month", foot: row12 ? h("button", { class: "trace", type: "button", onclick: () => ctx.nav(row12.path) }, iconEl("list", 14), `${c}: payments of the last 12 months`) : null }),
    panel("Heatmap", heatmap(cur, cats.slice(0, 12).map(([k]) => k), pickCat),
      { module: "spending", sub: "Each row against its own highest month: dark = a heavy month for that category. Click a name to focus it." }),
  ];
}

function wealthDesk(ctx) {
  const f = ctx.facts, { cur } = periods(f), p = f.portfolio;
  const hist = f.history.slice(-(cur.length + 1));
  const first = hist[0], last = hist.at(-1);
  const classes = f.asset_classes || Object.keys(CLASS_COLORS);
  const accounts = [...f.accounts, ...(p ? [{ account_id: "DEPOT", name: "Securities account", type: "depot", balance: p.value, path: p.path }] : [])];
  const total = sum(accounts, (a) => a.balance);
  const years = f.returns || [];
  const fees = f.fees || [];
  const RET = { "Cash & savings": CLASS_COLORS["Cash & savings"], "Pillar 3a": "#5E9483", Investments: CLASS_COLORS.Investments };
  return [
    stats(
      // Not the cockpit's balances again (and not the change table below): what only this desk knows.
      (() => {  // the last full year's money-weighted return of the investments
        const y = [...years].reverse().find((r) => !r.ytd && r.classes?.Investments?.return != null);
        return y ? stat({ label: `Return ${y.year}, investments`, value: pctTxt(y.classes.Investments.return), tone: y.classes.Investments.return < 0 ? "bad" : null,
          sub: "money-weighted (Modified Dietz)" }) : null;
      })(),
      fees.length ? stat({ label: `Costs ${fees.at(-1).year}`, value: chf(fees.at(-1).total), sub: `bank fees and trading${fees.at(-1).year == f.today.slice(0, 4) ? ", so far" : ""}` }) : null,
      f.drawdown ? stat({ label: "Largest dip", value: pctTxt(f.drawdown.max_pct), tone: "bad", sub: `${month(f.drawdown.peak_month, { year: true })} → ${month(f.drawdown.trough_month, { year: true })}, ${f.drawdown.method}` }) : null,
    ),
    panel("Asset classes over time", h("div", {},
      lineChart({ labels: hist.map((x) => month(x.month, { year: true })), stacked: true, height: 280, tipFmt: (v) => chf(v, { round: true }),
        series: classes.map((c) => ({ name: c, color: CLASS_COLORS[c], values: hist.map((x) => x[c]) })) }),
      legend(classes.map((c) => [c, CLASS_COLORS[c]]))),
    { span: 8, module: "networth", sub: "Stacked: the top edge is your net worth" }),
    panel("Change in the period", sortTable("classes", [
      { label: "Class", value: (r) => r.c, render: (r) => h("span", { class: "az-cell-sw", title: `Start: ${chf(first[r.c], { round: true })}` }, h("i", { class: "sw", style: { background: CLASS_COLORS[r.c] } }), r.c) },
      { label: "Now", num: true, value: (r) => last[r.c], render: (r) => chf(last[r.c], { round: true }) },
      { label: "Change", num: true, value: (r) => last[r.c] - first[r.c], render: (r) => h("span", { class: `az-chg ${last[r.c] < first[r.c] ? "neg" : "pos"}` },
        chf(last[r.c] - first[r.c], { round: true, sign: true }), h("small", {}, `${last[r.c] >= first[r.c] ? "+" : "−"}${Math.abs((last[r.c] - first[r.c]) / Math.abs(first[r.c] || 1) * 100).toFixed(1)}%`)) },
    ], classes.map((c) => ({ c }))), { span: 4, module: "networth", sub: `${month(first.month, { long: true, year: true })} to today` }),
    panel("Accounts", sortTable("accounts", [
      { label: "Account", value: (a) => a.name, render: (a) => h("button", { class: "az-link", type: "button", onclick: () => ctx.nav(a.path) }, a.name) },
      { label: "Type", value: (a) => ACCOUNT_TYPE[a.type] || a.type, render: (a) => h("span", { class: "muted" }, ACCOUNT_TYPE[a.type] || a.type) },
      { label: "Balance", num: true, value: (a) => a.balance, render: (a) => chf(a.balance, { round: true }) },
      { label: "Share", num: true, value: (a) => a.balance / total, render: (a) => h("span", { class: "az-rate" }, meter(a.balance / total), pctTxt(a.balance / total, 0)) },
    ], accounts), { span: 6, module: "allocation", sub: `${accounts.length} accounts, ${chf(total, { round: true })} in all` }),
    panel("Returns by year", h("div", {},
      signedBars({ labels: years.map((y) => (y.ytd ? `${y.year} YTD` : y.year)), height: 220, fmt: (v) => `${(v * 100).toFixed(Math.abs(v * 100) % 1 ? 1 : 0)}%`,
        series: Object.keys(RET).map((k) => ({ name: k, color: RET[k], values: years.map((y) => y.classes?.[k]?.return ?? null) })) }),
      legend(Object.entries(RET))),
    { span: 6, module: "yearly", sub: "Money-weighted (Modified Dietz); interest on cash is booked at year end" }),
    fees.length ? panel("Costs per year", h("div", {},
      barChart({ labels: fees.map((x) => x.year), stacked: true, height: 190, tipFmt: (v) => chf(v), fmt: (v) => `${Math.round(v)}`,
        series: [{ name: "Bank fees", color: PALETTE[2], values: fees.map((x) => x.bank) }, { name: "Trading", color: PALETTE[3], values: fees.map((x) => x.trading) }] }),
      legend([["Bank fees", PALETTE[2]], ["Trading", PALETTE[3]]])),
    { span: 6, module: "fees", sub: `${chf(sum(fees, (x) => x.total))} since ${fees[0].year}` }) : null,
    ctx.card("goals", 6),
  ];
}

function portfolioDesk(ctx) {
  const f = ctx.facts, { cur } = periods(f), p = f.portfolio, dd = f.drawdown, cc = f.concentration;
  const series = p.series.slice(-(cur.length + 1));
  const lab = series.map((x) => month(x.date.slice(0, 7), { year: true }));
  const gainPct = p.invested ? p.gain / p.invested : null;
  const start = p.series[0].date;  // the bank's series starts here: its value then, plus every purchase since
  const base = `${month(start.slice(0, 7), { year: true })} value + money paid in since`;
  const donutOf = (rows) => donut({ items: rows.map((r, i) => ({ label: en(r.label), value: r.value_chf, color: PALETTE[[0, 1, 2, 4, 3, 5, 6][i % 7]] })), size: 128, fmt: (v) => chf(v, { round: true }) });
  return [
    stats(
      stat({ label: "Value", value: chf(p.value, { round: true }), sub: `${p.positions.length} positions`, spark: series.map((x) => x.value), color: CLASS_COLORS.Investments }),
      stat({ label: "Cost of all purchases", value: chf(p.invested, { round: true }), sub: `${chf(p.net_contributions_1y, { round: true })} paid in over the last 12 months` }),
      stat({ label: "Gain since purchase", value: chf(p.gain, { round: true, sign: true }), tone: p.gain < 0 ? "bad" : "good", sub: gainPct === null ? "" : `${(gainPct * 100).toFixed(1)}% on the cost of all purchases` }),
      stat({ label: "Performance 12m", value: `${p.performance_1y_pct > 0 ? "+" : ""}${p.performance_1y_pct.toFixed(1)}%`, tone: p.performance_1y_pct < 0 ? "bad" : "good", sub: "without your deposits" }),
      dd ? stat({ label: "Below the peak now", value: pctTxt(dd.current_pct), tone: dd.current_pct < 0 ? "bad" : "good", sub: `largest dip ${pctTxt(dd.max_pct)} (${month(dd.peak_month, { year: true })} → ${month(dd.trough_month, { year: true })})` }) : null,
      cc ? stat({ label: "Foreign currency", value: `${cc.foreign_currency_pct.toFixed(0)}%`, sub: `largest position ${cc.top_pct.toFixed(0)}%, top 3 ${cc.top3_pct.toFixed(0)}%` }) : null,
    ),
    panel("Value and money paid in", h("div", {},
      lineChart({ labels: lab, height: 270, minZero: false, tipFmt: (v) => chf(v, { round: true }),
        series: [{ name: "Value", color: CLASS_COLORS.Investments, values: series.map((x) => x.value), area: true }, { name: base, color: PALETTE[2], dashed: true, values: series.map((x) => x.invested) }] }),
      legend([["Value", CLASS_COLORS.Investments], [base, PALETTE[2], "dash"]])),
    { span: 8, module: "performance", sub: "The gap between the two lines is what the markets added or took away" }),
    panel("Market gain", h("div", {},
      lineChart({ labels: lab, height: 270, minZero: false, tipFmt: (v) => chf(v, { round: true, sign: true }),
        series: [{ name: "Gain", color: p.gain < 0 ? "#B23A2E" : "#2C7A4F", values: series.map((x) => x.value - x.invested), area: true }] })),
    { span: 4, module: "performance", sub: `Value minus (${month(start.slice(0, 7), { long: true, year: true })} value + money paid in since)` }),
    panel("Allocation", h("div", { class: "az-donuts" },
      [["Asset class", p.allocation.asset_class], ["Currency", p.allocation.currency], ["Region", p.allocation.region]].map(([t, rows]) =>
        h("div", { class: "az-donut" }, h("h4", {}, t), donutOf(rows || [])))),
    { module: "allocation", sub: cc?.all_diversified ? "Every position is a broadly diversified fund" : "By value today" }),
    panel("Positions", sortTable("positions", [
      { label: "Position", value: (x) => x.name, render: (x) => h("div", { class: "az-pos" }, h("b", {}, x.name), h("span", { class: "mono muted" }, x.isin)) },
      { label: "Class", value: (x) => en(x.asset_class), render: (x) => en(x.asset_class) },
      { label: "Region", value: (x) => en(x.region), render: (x) => en(x.region) },
      { label: "Currency", value: (x) => x.currency, render: (x) => h("span", { class: "az-ccy" }, x.currency) },
      { label: "Value", num: true, value: (x) => x.value, render: (x) => chf(x.value, { round: true }) },
      { label: "Weight", num: true, value: (x) => x.weight_pct, render: (x) => h("span", { class: "az-rate" }, meter(x.weight_pct / 100, CLASS_COLORS.Investments), `${x.weight_pct.toFixed(1)}%`) },
    ], p.positions), { module: "performance", sub: "Click a column to sort",
      foot: p.path ? h("button", { class: "trace", type: "button", onclick: () => ctx.nav(p.path) }, iconEl("list", 14), "Open the securities account") : null }),
  ];
}

const DESKS = { overview: cockpit, cashflow: cashflowDesk, spending: spendingDesk, wealth: wealthDesk, portfolio: portfolioDesk };

/** ctx: { facts, nav, card(id, span), go(section), rerender() } → the toolbar and the desk's grid. */
export function renderAnalyst(section, ctx) {
  const desk = DESKS[section] || cockpit;
  let parts;
  try {
    parts = desk(ctx);
  } catch (error) {
    console.error("analyst", section, error);
    parts = [panel("This desk", h("p", { class: "muted" }, "This part could not be shown."))];
  }
  return [toolbar(ctx.facts, ctx), h("main", { class: "grid12 az-grid" }, parts.filter(Boolean))];
}
