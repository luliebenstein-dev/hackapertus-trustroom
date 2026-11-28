// The homeowner's room (a customer with a mortgage): four desks, Overview, Mortgage, Family budget and Reserves, in
// the style of the analyst's desks (analyst.js). The mortgage desk is built around the decision the customer faces:
// which tranche ends, by when they want to decide, what other rates would cost, what paying some of it down would save.
//
// Amounts, rates and dates come from the bank's facts. The browser only multiplies a balance by a rate; the rates in
// "what if" are the ones the customer sets or types in from their offers. We never guess a market rate.

import { hbars, IN_OUT, lineChart, CLASS_COLORS } from "./charts.js";
import { avg, closed, delta, flowChart, heatmap, legend, meter, monthLong, panel, pctTxt, rate, sortTable, stat, stats, sum, waterfall } from "./analyst.js";
import { chf, day, daysUntil, fill, h, iconEl, month, toast } from "./util.js";

const hs = { month: null, rate: null, paydown: 0, offers: null };
const listeners = new Set();  // parts that depend on the assumed rate redraw together

export const isHomeowner = (f) => Boolean(f.loans?.tranches?.length);

export function homeSections() {
  return [
    { id: "overview", label: "Overview", icon: "home" },
    { id: "mortgage", label: "Mortgage", icon: "house" },
    { id: "budget", label: "Family budget", icon: "receipt" },
    { id: "reserves", label: "Reserves", icon: "shield" },
  ];
}

// --- facts read once -------------------------------------------------------------------------------------------

const pctRate = (r) => `${Number(r).toFixed(2)}%`;
const longDay = (iso) => day(iso, { weekday: false, year: true });
const addMonths = (ym, k) => {
  const y = Number(ym.slice(0, 4)), m0 = Number(ym.slice(5, 7)) - 1 + k;
  return `${y + Math.floor(m0 / 12)}-${String((m0 % 12) + 1).padStart(2, "0")}`;
};

/** The tranche that ends first, and the customer's own deadline for it (from their goal note, e.g. "bis 15.12.2026"). */
function decision(f) {
  const t = [...f.loans.tranches].sort((a, b) => a.months_to_maturity - b.months_to_maturity)[0];
  const m = String(f.customer.savings_goal || "").match(/(\d{1,2})\.(\d{1,2})\.(\d{4})/);
  let deadline = m ? `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}` : null;
  if (deadline && (daysUntil(deadline, f.today) < 0 || deadline > t.maturity_date)) deadline = null;
  return { t, deadline, days: daysUntil(deadline || t.maturity_date, f.today) };
}

/** A running instalment contract (leasing), read from the bank's alert and the next payment. */
function instalment(f) {
  const a = (f.alerts || []).find((x) => String(x.id).startsWith("instalment-"));
  const left = a ? Number((a.title.match(/(\d+) instalments? left/) || [])[1]) : 0;
  if (!left) return null;
  const payee = a.title.split(":")[0];
  const next = (f.upcoming_30 || []).find((u) => u.payee === payee);
  if (!next) return null;
  const last = addMonths(next.due_date.slice(0, 7), left);
  return { payee, amount: a.amount, left, last, free: addMonths(last, 1) };
}

const cushion = (f, minus = 0) => (f.fixed_monthly ? (f.kpis.liquidity - minus) / f.fixed_monthly : null);
const avgRate = (L) => (L.annual_interest / L.total) * 100;

// --- the decision -----------------------------------------------------------------------------------------------

const STEPS = ["Ask the bank for a renewal offer", "Compare fixed terms and SARON", "Decide whether to pay some of it down", "Sign before your deadline"];
const stepKey = (f) => `tr-mortgage-steps-${f.customer.id}`;
const loadSteps = (f) => { try { return JSON.parse(localStorage.getItem(stepKey(f)) || "[]"); } catch { return []; } };

function summaryText(f) {
  const L = f.loans, { t, deadline } = decision(f);
  const newYear = (t.balance - hs.paydown) * hs.rate / 100;
  const offers = (hs.offers || []).filter((o) => o.rate > 0);
  return [
    `Mortgage renewal, ${f.customer.first_name} ${f.customer.last_name}`,
    `Tranche: ${t.product}, ${chf(t.balance, { round: true })} at ${pctRate(t.rate)}, ends ${longDay(t.maturity_date)}`,
    deadline ? `I want to decide by: ${longDay(deadline)}` : null,
    `Whole mortgage: ${chf(L.total, { round: true })} in ${L.tranches.length} tranches, ${chf(L.annual_interest, { round: true })} interest a year (average ${pctRate(avgRate(L))}), loan-to-value ${L.loan_to_value_pct}%`,
    `What I looked at: ${pctRate(hs.rate)} on the renewed tranche${hs.paydown ? ` after paying down ${chf(hs.paydown, { round: true })}` : ""} = ${chf(newYear / 12)} a month (today ${chf(t.annual_interest / 12)})`,
    offers.length ? `Offers: ${offers.map((o) => `${o.name} ${pctRate(o.rate)} = ${chf((t.balance - hs.paydown) * o.rate / 100 / 12)} a month`).join("; ")}` : null,
  ].filter(Boolean).join("\n");
}

function decisionHero(f, ctx, { compact = false } = {}) {
  const { t, deadline, days } = decision(f);
  const adv = f.customer.advisor;
  const done = new Set(loadSteps(f));
  const steps = h("ol", { class: "mh-steps" }, STEPS.map((s, i) =>
    h("li", { class: done.has(i) ? "done" : "" },
      h("label", {}, h("input", { type: "checkbox", checked: done.has(i) ? true : null, onchange: (e) => {
        const cur = new Set(loadSteps(f));
        if (e.target.checked) cur.add(i); else cur.delete(i);
        localStorage.setItem(stepKey(f), JSON.stringify([...cur]));
        e.target.closest("li").classList.toggle("done", e.target.checked);
      } }), h("span", { class: "mh-check", "aria-hidden": "true", html: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.2 4.2L19 7.2"/></svg>' }), s))));
  const urgent = days <= 21;
  return h("section", { class: `module mh-hero${compact ? " compact" : ""}`, style: { gridColumn: `span ${compact ? 8 : 12}` }, "data-module": "mortgage", "data-vt": "mh-hero" },
    h("div", { class: "mh-main" },
      h("div", { class: "mh-kicker" }, iconEl("house", 14), "Your decision", t.property ? h("span", { class: "mh-prop" }, ` · ${t.property}`) : null),
      h("h2", { class: "mh-title" }, `Renew ${chf(t.balance, { round: true })}`, h("span", {}, deadline ? ` by ${day(deadline, { weekday: false })}` : ` before ${longDay(t.maturity_date)}`)),
      h("p", { class: "mh-text" }, `Your ${t.product} at ${pctRate(t.rate)} ends on ${longDay(t.maturity_date)}.`,
        deadline ? ` You set yourself ${longDay(deadline)} to decide.` : " Renewal offers usually come 3–6 months before."),
      compact
        ? h("div", { class: "mh-actions" }, h("button", { class: "btn btn-primary btn-small", type: "button", onclick: () => ctx.go("mortgage") }, "Work it out", iconEl("arrow", 14)),
          h("span", { class: "muted small" }, `${done.size} of ${STEPS.length} steps done`))
        : steps),
    h("div", { class: `mh-count${urgent ? " soon" : ""}` },
      h("div", { class: "mh-ring", style: { "--p": String(Math.max(0, Math.min(100, 100 - (days / 120) * 100))) } }, h("b", {}, String(days))),
      h("div", { class: "mh-days-label" }, days === 1 ? "day left" : "days left"),
      h("div", { class: "mh-days-sub" }, deadline ? `until ${day(deadline, { weekday: false })}` : "until the tranche ends")),
    compact ? null : h("div", { class: "mh-adv" },
      h("div", { class: "mh-adv-who" }, h("span", { class: "mh-avatar" }, (adv?.name || "A").split(" ").map((p) => p[0]).slice(0, 2).join("")),
        h("div", {}, h("span", { class: "muted small" }, "Your advisor"), h("b", {}, adv?.name || "Your bank"))),
      adv?.phone ? h("a", { class: "btn btn-ghost btn-small", href: `tel:${adv.phone.replace(/\s+/g, "")}` }, iconEl("phone", 14), adv.phone) : null,
      h("button", { class: "btn btn-primary btn-small", type: "button", onclick: () => {
        navigator.clipboard?.writeText(summaryText(f)).then(() => toast("Summary copied: paste it into a mail or keep it for the call"), () => toast("Copying is not allowed here"));
      } }, iconEl("doc", 14), "Copy a summary for the call"),
      h("p", { class: "muted small" }, "With your figures and what you tried below. Nothing is sent.")));
}

// --- what if ----------------------------------------------------------------------------------------------------

const resultRow = (label, value, sub, tone) => h("div", { class: `mh-res${tone ? ` ${tone}` : ""}` },
  h("span", { class: "mh-res-label" }, label), h("b", { class: "num" }, value), sub ? h("span", { class: "mh-res-sub" }, sub) : null);

function calculator(f) {
  const L = f.loans, { t } = decision(f);
  if (hs.rate === null) hs.rate = t.rate;
  const out = h("div", { class: "mh-results three" });
  const shown = h("output", { class: "mh-rate" }, pctRate(hs.rate));
  const slider = h("input", { type: "range", min: "0.5", max: "3", step: "0.05", value: String(hs.rate), class: "mh-slider", "aria-label": "Rate for the renewed tranche" });
  const paint = () => slider.style.setProperty("--p", `${((hs.rate - 0.5) / 2.5) * 100}%`);
  slider.addEventListener("input", () => { hs.rate = Number(slider.value); shown.textContent = pctRate(hs.rate); paint(); listeners.forEach((fn) => fn()); });
  const draw = () => {
    const bal = t.balance - hs.paydown;
    const newYear = bal * hs.rate / 100, diff = (newYear - t.annual_interest) / 12;
    const total = L.annual_interest - t.annual_interest + newYear;
    fill(out,
      resultRow("This tranche, a month", chf(newYear / 12), hs.paydown ? `on ${chf(bal, { round: true })} after paying down · today ${chf(t.annual_interest / 12)}` : `today ${chf(t.annual_interest / 12)}`),
      resultRow("Difference a month", chf(diff, { sign: true }), Math.abs(diff) < 0.005 ? "the same as today" : diff > 0 ? "more than today" : "less than today", diff > 0.005 ? "up" : diff < -0.005 ? "down" : ""),
      resultRow("Whole mortgage, a year", chf(total, { round: true }), `${pctTxt(total / f.kpis.income_12m, 1)} of your net income`));
  };
  listeners.add(draw);
  paint(); draw();
  return h("div", { class: "mh-calc" },
    h("div", { class: "mh-slider-row" }, h("span", { class: "muted small" }, "If the renewed tranche costs"), shown),
    slider,
    h("div", { class: "mh-scale muted" }, h("span", {}, "0.50%"), h("span", {}, `today ${pctRate(t.rate)}`), h("span", {}, "3.00%")),
    out);
}

function offers(f, docs = []) {
  const { t } = decision(f);
  // A renewal offer uploaded in the chat fills the comparison with the bank's own rates (read from the document).
  const fromDoc = [...docs].reverse().find((d) => d.kind === "mortgage_offer" && d.offers?.length);
  if (!hs.offers && fromDoc) hs.offers = fromDoc.offers.map((o) => ({ name: o.name, rate: o.rate, fromDoc: true }));
  hs.offers ||= [{ name: "Fixed, 5 years", rate: null }, { name: "Fixed, 10 years", rate: null }, { name: "SARON", rate: null }];
  const body = h("tbody");
  const draw = () => {
    const bal = t.balance - hs.paydown;
    const valid = hs.offers.map((o) => (o.rate > 0 && o.rate < 10 ? o.rate : null));
    const best = Math.min(...valid.filter((v) => v !== null));
    fill(body, hs.offers.map((o, i) => {
      const r = valid[i], month = r === null ? null : (bal * r) / 100 / 12, diff = month === null ? null : month - t.annual_interest / 12;
      return h("tr", { class: r !== null && r === best && valid.filter((v) => v !== null).length > 1 ? "best" : "" },
        h("td", {}, h("input", { class: "mh-in name", value: o.name, "aria-label": "Offer name", oninput: (e) => { o.name = e.target.value; } })),
        h("td", { class: "num" }, h("span", { class: "mh-in-wrap" }, h("input", { class: "mh-in rate", type: "text", inputmode: "decimal", autocomplete: "off", placeholder: "e.g. 1.20", value: o.rate ?? "",
          "aria-label": `Rate for ${o.name}, in percent`, onchange: (e) => {
            const raw = String(e.target.value).trim().replace(",", ".").replace("%", "");  // "1,7", "1.70" and "1.7%" all work
            const v = Number(raw);
            o.rate = raw === "" || !Number.isFinite(v) || v <= 0 || v >= 10 ? null : v;
            e.target.classList.toggle("invalid", raw !== "" && o.rate === null);
            draw();
          } }), "%")),
        h("td", { class: "num" }, month === null ? h("span", { class: "muted" }, "–") : chf(month)),
        h("td", { class: "num" }, diff === null ? h("span", { class: "muted" }, "–") : h("span", { class: diff > 0.005 ? "neg" : diff < -0.005 ? "pos" : "" }, chf(diff, { sign: true }))));
    }));
  };
  listeners.add(draw);
  draw();
  return h("div", {},
    h("table", { class: "az-table mh-offers" },
      h("thead", {}, h("tr", {}, h("th", {}, "Offer"), h("th", { class: "num" }, "Rate"), h("th", { class: "num" }, "A month"), h("th", { class: "num" }, "vs. today"))), body),
    h("p", { class: "muted small mh-note" }, fromDoc
      ? `Rates from your bank's renewal offer (${fromDoc.name}); you can change them. The cheapest is marked. A SARON rate moves with the market (here: today's SARON plus the margin), so compare it with care.`
      : "Type in the rates from your offers, or upload the bank's renewal offer in the chat. The cheapest is marked. A SARON rate moves with the market, so compare it with care."));
}

function paydown(f) {
  const L = f.loans, { t } = decision(f);
  const savings = f.accounts.filter((a) => a.type === "savings");
  const savTotal = sum(savings, (a) => a.balance);
  const reserve = (f.goals || [])[0];
  const max = Math.floor(Math.min(t.balance, savTotal) / 5000) * 5000;
  const out = h("div", { class: "mh-results" });
  const shown = h("output", { class: "mh-rate" }, chf(hs.paydown, { round: true }));
  const slider = h("input", { type: "range", min: "0", max: String(max), step: "5000", value: String(hs.paydown), class: "mh-slider", "aria-label": "Amount to pay down" });
  const paint = () => slider.style.setProperty("--p", `${max ? (hs.paydown / max) * 100 : 0}%`);
  slider.addEventListener("input", () => { hs.paydown = Number(slider.value); shown.textContent = chf(hs.paydown, { round: true }); paint(); listeners.forEach((fn) => fn()); });
  const value = L.total / (L.loan_to_value_pct / 100);  // the house's value, as the bank's loan-to-value implies it
  const draw = () => {
    const x = hs.paydown, left = savTotal - x, months = cushion(f, x);
    const low = reserve && left < reserve.target;
    fill(out,
      resultRow("Interest saved a year", chf((x * hs.rate) / 100, { round: true }), `at ${pctRate(hs.rate)}, the rate set on the left`, x ? "down" : ""),
      resultRow("Left on your savings accounts", chf(left, { round: true }), low ? `below your reserve goal of ${chf(reserve.target, { round: true })}` : `${savings.length} accounts, today ${chf(savTotal, { round: true })}`, low ? "up" : ""),
      resultRow("Loan-to-value", `≈ ${(((L.total - x) / value) * 100).toFixed(1)}%`, `today ${L.loan_to_value_pct}%`),
      months === null ? null : resultRow("Fixed costs covered", `${months.toFixed(1)} months`, "by everything you could withdraw", months < 6 ? "up" : ""));
  };
  listeners.add(draw);
  paint(); draw();
  return h("div", { class: "mh-calc" },
    h("div", { class: "mh-slider-row" }, h("span", { class: "muted small" }, "Pay down from savings"), shown),
    slider,
    h("div", { class: "mh-scale muted" }, h("span", {}, "nothing"), h("span", {}, chf(max, { round: true }))),
    out);
}

// --- the mortgage over time ----------------------------------------------------------------------------------------

function timeline(f, ctx) {
  const L = f.loans, { deadline } = decision(f);
  const rows = [...L.tranches].sort((a, b) => a.maturity_date.localeCompare(b.maturity_date));
  const lastIso = rows.at(-1).maturity_date;
  const t0 = Date.parse(`${f.today}T12:00:00`), t1 = Date.parse(`${addMonths(lastIso.slice(0, 7), 7)}-01T12:00:00`);
  const x = (iso) => Math.max(0, Math.min(100, ((Date.parse(`${iso}T12:00:00`) - t0) / (t1 - t0)) * 100));
  const years = [];
  for (let y = Number(f.today.slice(0, 4)) + 1; `${y}-01-01` < `${addMonths(lastIso.slice(0, 7), 7)}-01`; y++) if (x(`${y}-01-01`) > 7) years.push(y);
  const marks = h("div", { class: "mh-tl-marks" },
    years.map((y) => h("i", { class: "mh-mark year", style: { left: `${x(`${y}-01-01`)}%` } })),
    h("i", { class: "mh-mark today", style: { left: "0%" } }, h("span", {}, "Today")),
    deadline ? h("i", { class: "mh-mark deadline", style: { left: `${x(deadline)}%` } }, h("span", {}, `Decide by ${day(deadline, { weekday: false })}`)) : null);
  return h("div", { class: "mh-tl" },
    h("div", { class: "mh-tl-head" }, h("span"), h("div", { class: "mh-tl-years" }, years.map((y) => h("span", { style: { left: `${x(`${y}-01-01`)}%` } }, String(y))))),
    h("div", { class: "mh-tl-body" },
      rows.map((t, i) => h("button", { class: "mh-tl-row", type: "button", onclick: () => ctx.nav(t.path), title: `Open ${t.product}` },
        h("span", { class: "mh-tl-label" }, h("b", {}, t.product), h("span", {}, `${chf(t.balance, { round: true })} · ${pctRate(t.rate)}`)),
        h("span", { class: "mh-tl-track" },
          h("span", { class: `mh-tl-bar ${t.rate_type === "saron" ? "saron" : "fixed"}${t.months_to_maturity <= 6 ? " soon" : ""}`, style: { width: `${x(t.maturity_date)}%`, "--d": `${i * 90}ms` } },
            h("span", { class: "mh-tl-end" }, day(t.maturity_date, { weekday: false, year: true })))))),
      h("div", { class: "mh-tl-overlay" }, h("span"), marks)),
    legend([["Fixed rate", "#1F5C55"], ["SARON (moves with the market)", "#4E6A85"]]));
}

function stress(f) {
  const L = f.loans, now = avgRate(L);
  const rates = [now, 1.5, 2, 3, 4, 5];
  return hbars(rates.map((r, i) => {
    const year = (L.total * r) / 100;
    return { label: i === 0 ? `Today, ${pctRate(r)} on average` : r === 5 ? "5.00%, the rate banks test affordability with" : pctRate(r),
      value: year, color: i === 0 ? "#1F5C55" : r === 5 ? "#C0704F" : "#D9A85C",
      sub: `${chf(year / 12, { round: true })} a month · ${pctTxt(year / f.kpis.income_12m, 1)} of your net income` };
  }), { fmt: (v) => `${chf(v, { round: true })} a year` });
}

// --- the desks ----------------------------------------------------------------------------------------------------

function overview(ctx) {
  const f = ctx.facts, L = f.loans, all = closed(f), cur = all.slice(-12), prev = all.length >= 24 ? all.slice(-24, -12) : null;
  const reserve = (f.goals || [])[0], months = cushion(f);
  return [
    stats(
      stat({ label: "Liquidity", value: chf(f.kpis.liquidity, { round: true }), sub: "all accounts except pillar 3a", spark: f.history.slice(-13).map((x) => x["Cash & savings"]) }),
      stat({ label: "Mortgage", value: chf(L.total, { round: true }), sub: `${L.tranches.length} tranches · loan-to-value ${L.loan_to_value_pct}%` }),
      stat({ label: "Interest a month", value: chf(L.annual_interest / 12), sub: `${chf(L.annual_interest, { round: true })} a year, ${pctRate(avgRate(L))} on average` }),
      stat({ label: "Savings rate", value: pctTxt(rate(cur)), change: prev ? delta(rate(cur), rate(prev), { points: true, title: "vs. the 12 months before" }) : null,
        sub: `${cur.filter((m) => m.net < 0).length} of the last 12 months in the minus`, spark: cur.map((m) => m.savings_rate) }),
      reserve ? stat({ label: "House reserve", value: pctTxt(Math.min(reserve.progress, 1), 0), sub: `${chf(reserve.current, { round: true })} of ${chf(reserve.target, { round: true })} on ${reserve.account_name}`, tone: reserve.progress >= 1 ? "good" : null }) : null,
      months !== null ? stat({ label: "Cushion", value: `${months.toFixed(1)} months`, sub: `of fixed costs (${chf(f.fixed_monthly, { round: true })} a month)` }) : null),
    decisionHero(f, ctx, { compact: true }),
    ctx.card("money_left", 4),
    panel("Money in and out", h("div", {},
      flowChart({ ms: cur, selected: null, onPick: (i) => { hs.month = cur[i].month; ctx.go("budget"); }, height: 220 }),
      legend([["In", IN_OUT.in], ["Out", IN_OUT.out], ["Kept", "#17252B", "line"]])),
    { module: "cashflow", sub: "The last 12 months. Click a month to take it apart." }),
    ctx.card("upcoming", 8),
    ctx.card("actions", 4),
  ];
}

function mortgageDesk(ctx) {
  const f = ctx.facts, L = f.loans, { t } = decision(f);
  const lastYear = Number(f.today.slice(0, 4)) - 1;
  listeners.clear();
  return [
    decisionHero(f, ctx),
    stats(
      stat({ label: "Mortgage", value: chf(L.total, { round: true }), sub: `${L.tranches.length} tranches` }),
      stat({ label: "Interest a year", value: chf(L.annual_interest, { round: true }), sub: `${lastYear}: ${chf(L.interest_last_year, { round: true })} paid` }),
      stat({ label: "Average rate", value: pctRate(avgRate(L)), sub: "weighted by balance" }),
      stat({ label: "Loan-to-value", value: `${L.loan_to_value_pct}%`, sub: `${(100 - L.loan_to_value_pct).toFixed(0)}% of the house is paid for` })),
    panel("What if the rate changes", calculator(f), { span: 7, module: "mortgage", sub: `${t.product}, ${chf(t.balance, { round: true })}: move the rate and see the cost` }),
    panel("Pay some of it down", paydown(f), { span: 5, module: "mortgage", sub: `From your savings into the ${t.product}` }),
    panel("Compare your offers", offers(f, ctx.documents), { span: 7, module: "mortgage", sub: "Your offers side by side, for the same amount" }),
    panel("Stress test", stress(f), { span: 5, module: "mortgage", sub: `The whole ${chf(L.total, { round: true })} at other rates` }),
    panel("Your tranches over time", h("div", {}, timeline(f, ctx), tranchesTable(f, ctx)), { module: "mortgage", sub: "Click a tranche to open it in the e-banking",
      foot: L.interest_last_year_ids?.length ? h("button", { class: "trace", type: "button", onclick: () => ctx.nav(`/movements?ids=${L.interest_last_year_ids.join(",")}`) }, iconEl("list", 14), `${lastYear} interest payments`) : null }),
  ];
}

/** The same tranches as a sortable table, folded away under the timeline (one picture first, the detail on request). */
function tranchesTable(f, ctx) {
  const L = f.loans;
  const el = h("details", { class: "more-details mh-table" }, h("summary", {}, "Show as a table"),
    sortTable("tranches", [
      { label: "Tranche", value: (x) => x.product, render: (x) => h("button", { class: "az-link", type: "button", onclick: () => ctx.nav(x.path) }, x.product) },
      { label: "Type", value: (x) => x.rate_type, render: (x) => h("span", { class: `mh-type ${x.rate_type}` }, x.rate_type === "saron" ? "SARON" : "Fixed") },
      { label: "Balance", num: true, value: (x) => x.balance, render: (x) => chf(x.balance, { round: true }) },
      { label: "Rate", num: true, value: (x) => x.rate, render: (x) => pctRate(x.rate) },
      { label: "Interest a year", num: true, value: (x) => x.annual_interest, render: (x) => chf(x.annual_interest, { round: true }) },
      { label: "Share", num: true, value: (x) => x.balance / L.total, render: (x) => h("span", { class: "az-rate" }, meter(x.balance / L.total, x.rate_type === "saron" ? "#4E6A85" : "#1F5C55"), pctTxt(x.balance / L.total, 0)) },
      { label: "Ends", num: true, value: (x) => x.maturity_date, render: (x) => h("span", { class: x.months_to_maturity <= 6 ? "mh-soon" : "" }, `${longDay(x.maturity_date)} · ${x.months_to_maturity} mo.`) },
    ], L.tranches));
  el.addEventListener("toggle", () => el.open && ctx.track?.("expand", { module: "mortgage" }));
  return el;
}

function budgetDesk(ctx) {
  const f = ctx.facts, all = closed(f), cur = all.slice(-12), prev = all.length >= 24 ? all.slice(-24, -12) : null;
  const pick = cur.findIndex((m) => m.month === hs.month), sel = pick >= 0 ? pick : cur.length - 1, m = cur[sel];
  const tot = {}, ptot = {};
  for (const x of cur) for (const [k, v] of Object.entries(x.by_cat || {})) tot[k] = (tot[k] || 0) + v;
  for (const x of prev || []) for (const [k, v] of Object.entries(x.by_cat || {})) ptot[k] = (ptot[k] || 0) + v;
  const cats = Object.entries(tot).sort((a, b) => b[1] - a[1]);
  const lease = instalment(f);
  const kids = tot["Kids & family"];
  const rows12 = f.categories?.last_12_months?.rows || [];
  const openCat = (c) => { const r = rows12.find((x) => x.category === c); if (r) ctx.nav(r.path); };
  return [
    stats(
      stat({ label: "In a month", value: chf(avg(cur, (x) => x.income), { round: true }), change: prev ? delta(avg(cur, (x) => x.income), avg(prev, (x) => x.income), { title: "vs. the 12 months before" }) : null, spark: cur.map((x) => x.income) }),
      stat({ label: "Out a month", value: chf(avg(cur, (x) => x.spending), { round: true }), change: prev ? delta(avg(cur, (x) => x.spending), avg(prev, (x) => x.spending), { goodUp: false, title: "vs. the 12 months before" }) : null, spark: cur.map((x) => x.spending), color: IN_OUT.out }),
      stat({ label: "Kept in 12 months", value: chf(sum(cur, (x) => x.net), { round: true, sign: true }), sub: `${pctTxt(rate(cur))} of what came in` }),
      stat({ label: "Fixed costs", value: chf(f.fixed_monthly, { round: true }), sub: "a month, average of the last 3 months" }),
      lease ? stat({ label: "Leasing ends", value: monthLong(lease.last), sub: `${lease.payee}: ${lease.left} instalments after the next, then ${chf(lease.amount, { round: true })} a month more`, tone: "good" }) : null,
      kids ? stat({ label: "Kids & family", value: chf(kids / cur.length, { round: true }), sub: "a month, last 12 months" }) : null),
    panel("Money in and out", h("div", {},
      flowChart({ ms: cur, selected: sel, onPick: (i) => { hs.month = cur[i].month; ctx.rerender(); }, height: 250 }),
      legend([["In", IN_OUT.in], ["Out (without transfers to your own accounts)", IN_OUT.out], ["Kept", "#17252B", "line"]])),
    { module: "cashflow", sub: "Click a month to see where its money went" }),
    panel(`${monthLong(m.month)}, taken apart`, waterfall(m), { span: 7, module: "cashflow",
      sub: `${chf(m.income, { round: true })} in, ${chf(m.spending, { round: true })} out: ${pctTxt(m.savings_rate, 0)} kept`,
      foot: h("button", { class: "trace", type: "button", onclick: () => ctx.nav(m.movements_path) }, iconEl("list", 14), `Payments in ${monthLong(m.month)}`) }),
    panel("Where it goes", hbars(cats.slice(0, 8).map(([k, v]) => {
      const p = prev && ptot[k] ? ptot[k] / prev.length : null;
      return { label: k, value: v / cur.length, color: "#A9C6BB", marker: p, markerLabel: "the 12 months before", onClick: () => openCat(k),
        sub: p ? `${v / cur.length > p ? "▲" : "▼"} ${Math.abs(((v / cur.length - p) / p) * 100).toFixed(0)}% vs. the 12 months before` : null };
    }), { fmt: (v) => chf(v, { round: true }) }), { span: 5, module: "spending", sub: "A month · line = the 12 months before · click for the payments" }),
    panel("The year at a glance", heatmap(cur, cats.slice(0, 10).map(([k]) => k), openCat), { module: "spending", sub: "Each row against its own highest month. Click a name to see its payments." }),
  ];
}

function reservesDesk(ctx) {
  const f = ctx.facts, hist = f.history.slice(-25), first = hist[0], last = hist.at(-1);
  const classes = (f.asset_classes || ["Cash & savings", "Pillar 3a"]).filter((c) => c !== "Investments" || last[c]);
  const accounts = f.accounts;
  const total = sum(accounts, (a) => a.balance);
  const months = cushion(f);
  return [
    stats(
      stat({ label: "Liquidity", value: chf(f.kpis.liquidity, { round: true }), change: delta(last["Cash & savings"], first["Cash & savings"], { title: "in 24 months" }), spark: hist.map((x) => x["Cash & savings"]) }),
      ...accounts.filter((a) => a.type === "savings").map((a) => stat({ label: a.name, value: chf(a.balance, { round: true }), sub: a.savings_goal || "savings account" })),
      stat({ label: "Pillar 3a", value: chf(f.kpis.pillar3a, { round: true }), change: delta(last["Pillar 3a"], first["Pillar 3a"], { title: "in 24 months" }), sub: `${chf(f.kpis.pillar3a_in_12m, { round: true })} paid in over 12 months`, spark: hist.map((x) => x["Pillar 3a"]), color: "#5E9483" }),
      months !== null ? stat({ label: "Cushion", value: `${months.toFixed(1)} months`, sub: "of fixed costs, from everything you could withdraw", tone: months >= 6 ? "good" : null }) : null),
    panel("Savings over two years", h("div", {},
      lineChart({ labels: hist.map((x) => month(x.month, { year: true })), stacked: true, height: 260, tipFmt: (v) => chf(v, { round: true }),
        series: classes.map((c) => ({ name: c, color: c === "Pillar 3a" ? "#8DB4A5" : CLASS_COLORS[c], values: hist.map((x) => x[c]) })) }),
      legend(classes.map((c) => [c, c === "Pillar 3a" ? "#8DB4A5" : CLASS_COLORS[c]]))),
    { span: 8, module: "networth", sub: "Month end; the last point is today. The house and the mortgage are not included." }),
    ctx.card("goals", 4),
    panel("Accounts", sortTable("accounts-home", [
      { label: "Account", value: (a) => a.name, render: (a) => h("button", { class: "az-link", type: "button", onclick: () => ctx.nav(a.path) }, a.name) },
      { label: "Purpose", value: (a) => a.savings_goal || "", render: (a) => h("span", { class: "muted" }, a.savings_goal || { current: "Everyday", savings: "Savings", pillar3a: "Pension (pillar 3a)" }[a.type] || "") },
      { label: "Balance", num: true, value: (a) => a.balance, render: (a) => chf(a.balance, { round: true }) },
      { label: "Share", num: true, value: (a) => a.balance / total, render: (a) => h("span", { class: "az-rate" }, meter(a.balance / total), pctTxt(a.balance / total, 0)) },
    ], accounts), { module: "allocation", sub: `${accounts.length} accounts, ${chf(total, { round: true })} in all` }),
  ];
}

const DESKS = { overview, mortgage: mortgageDesk, budget: budgetDesk, reserves: reservesDesk };

/** ctx: { facts, nav, card(id, span), go(section), rerender() } → the desk's grid. */
export function renderHome(section, ctx) {
  let parts;
  try {
    parts = (DESKS[section] || overview)(ctx);
  } catch (error) {
    console.error("homeowner", section, error);
    parts = [panel("This desk", h("p", { class: "muted" }, "This part could not be shown."))];
  }
  return [h("main", { class: "grid12 az-grid mh-grid" }, parts.filter(Boolean))];
}

// --- building blocks: the room Apertus builds from the survey (app/builder.py) ---------------------------------------
// Each block renders from the bank's facts at the width Apertus chose; Apertus decides what is shown, never a number.
// ctx.goBlock(id) opens the tab that holds a block (false if the room has none).

const goTo = (ctx, ids, fallback) => () => { if (!ids.some((id) => ctx.goBlock?.(id))) fallback?.(); };

export const BLOCKS = {
  key_figures: (ctx) => overview(ctx)[0],
  actions: (ctx, span) => ctx.card("actions", span),
  decision: (ctx, span) => {
    // compact only if its "Work it out" leads somewhere (a tab with the rate tools); otherwise the full decision, steps included
    const tools = ["rate_calculator", "offers", "paydown"].some((id) => ctx.hasBlock?.(id));
    const compact = span < 12 && tools;
    const el = decisionHero(ctx.facts, { ...ctx, go: () => goTo(ctx, ["rate_calculator", "offers", "paydown"])() }, { compact });
    el.style.gridColumn = `span ${compact ? span : 12}`;
    return el;
  },
  money_left: (ctx, span) => ctx.card("money_left", span),
  upcoming: (ctx, span) => ctx.card("upcoming", span),
  cashflow: (ctx, span) => {
    const cur = closed(ctx.facts).slice(-12);
    const pick = cur.findIndex((m) => m.month === hs.month);
    return panel("Money in and out", h("div", {},
      flowChart({ ms: cur, selected: pick >= 0 ? pick : null, onPick: (i) => { hs.month = cur[i].month; if (!ctx.goBlock?.("month_apart")) ctx.rerender(); }, height: span >= 12 ? 250 : 220 }),
      legend([["In", IN_OUT.in], ["Out (without transfers to your own accounts)", IN_OUT.out], ["Kept", "#17252B", "line"]])),
    { span, module: "cashflow", sub: "The last 12 months. Click a month to take it apart." });
  },
  month_apart: (ctx, span) => { const p = budgetDesk(ctx)[2]; p.style.gridColumn = `span ${span}`; return p; },
  where_it_goes: (ctx, span) => { const p = budgetDesk(ctx)[3]; p.style.gridColumn = `span ${span}`; return p; },
  heatmap: (ctx) => budgetDesk(ctx)[4],
  budget_figures: (ctx) => budgetDesk(ctx)[0],
  mortgage_figures: (ctx) => {  // not via mortgageDesk(): that one resets the sliders' listeners
    const L = ctx.facts.loans, lastYear = Number(ctx.facts.today.slice(0, 4)) - 1;
    return stats(
      stat({ label: "Mortgage", value: chf(L.total, { round: true }), sub: `${L.tranches.length} tranches` }),
      stat({ label: "Interest a year", value: chf(L.annual_interest, { round: true }), sub: `${lastYear}: ${chf(L.interest_last_year, { round: true })} paid` }),
      stat({ label: "Average rate", value: pctRate(avgRate(L)), sub: "weighted by balance" }),
      stat({ label: "Loan-to-value", value: `${L.loan_to_value_pct}%`, sub: `${(100 - L.loan_to_value_pct).toFixed(0)}% of the house is paid for` }));
  },
  rate_calculator: (ctx, span) => { const t = decision(ctx.facts).t; return panel("What if the rate changes", calculator(ctx.facts), { span, module: "mortgage", sub: `${t.product}, ${chf(t.balance, { round: true })}: move the rate and see the cost` }); },
  paydown: (ctx, span) => panel("Pay some of it down", paydown(ctx.facts), { span, module: "mortgage", sub: `From your savings into the ${decision(ctx.facts).t.product}` }),
  offers: (ctx, span) => panel("Compare your offers", offers(ctx.facts, ctx.documents), { span, module: "mortgage", sub: "Your offers side by side, for the same amount" }),
  stress_test: (ctx, span) => panel("Stress test", stress(ctx.facts), { span, module: "mortgage", sub: `The whole ${chf(ctx.facts.loans.total, { round: true })} at other rates` }),
  tranches: (ctx, span) => {
    const L = ctx.facts.loans, lastYear = Number(ctx.facts.today.slice(0, 4)) - 1;
    return panel("Your tranches over time", h("div", {}, timeline(ctx.facts, ctx), tranchesTable(ctx.facts, ctx)), { span, module: "mortgage", sub: "Click a tranche to open it in the e-banking",
      foot: L.interest_last_year_ids?.length ? h("button", { class: "trace", type: "button", onclick: () => ctx.nav(`/movements?ids=${L.interest_last_year_ids.join(",")}`) }, iconEl("list", 14), `${lastYear} interest payments`) : null });
  },
  reserve_figures: (ctx) => reservesDesk(ctx)[0],
  savings_chart: (ctx, span) => { const p = reservesDesk(ctx)[1]; p.style.gridColumn = `span ${span}`; return p; },
  goals: (ctx, span) => ctx.card("goals", span),
  accounts: (ctx, span) => { const p = reservesDesk(ctx)[3]; p.style.gridColumn = `span ${span}`; return p; },
};

/** Rows of 12 without holes, in Apertus' order as far as possible: a later block that fits the gap moves up; if none
 *  does, the last block of the row gets the rest of the width. Key-figure rows are always full width. */
function fillRows(blocks) {
  const rest = blocks.map((b) => ({ ...b, size: ["key_figures", "budget_figures", "mortgage_figures", "reserve_figures"].includes(b.id) ? 12 : b.size }));
  const out = [];
  while (rest.length) {
    const row = [rest.shift()];
    let used = row[0].size;
    for (let i = 0; i < rest.length && used < 12;) {
      if (used + rest[i].size <= 12) { used += rest[i].size; row.push(rest.splice(i, 1)[0]); } else i++;
    }
    if (used < 12) row[row.length - 1] = { ...row[row.length - 1], size: row[row.length - 1].size + 12 - used };
    out.push(...row);
  }
  return out;
}

/** One tab of the built room: its blocks in Apertus' order and sizes, each with Apertus' reason on hover. */
export function renderBuiltTab(tab, ctx) {
  listeners.clear();
  const tools = ["rate_calculator", "offers", "paydown"].some((id) => ctx.hasBlock?.(id));
  const sized = tab.blocks.map((b) => (b.id === "decision" && !tools ? { ...b, size: 12 } : b));  // see BLOCKS.decision
  const parts = fillRows(sized).map((b) => {
    let el = null;
    try {
      el = BLOCKS[b.id]?.(ctx, b.size) || null;
    } catch (error) {
      console.error("block", b.id, error);
      el = panel("This part", h("p", { class: "muted" }, "This part could not be shown."), { span: b.size });
    }
    if (el && b.why) {
      el.classList.add("built-block");
      el.appendChild(h("span", { class: "built-why", title: "Why Apertus put this here" }, iconEl("sparkle", 11), b.why));
    }
    return el;
  }).filter(Boolean);
  return [h("main", { class: "grid12 az-grid mh-grid built-grid" }, parts)];
}
