// Pay: transfers inside the TrustRoom. The same card is used in the Pay tab and in the chat
// ("Überweise 50 an Max Muster, CH93 …").
//
//   edit ──► review (the bank's safety check) ──► [risky: "Do you know this person?"] ──► confirm ──► done (undo while pending)
//
// Nothing is ever sent without the customer's click on the confirm button; a risky transfer can't be confirmed
// before the customer answered the question, and the server checks that too (app/transfers.py).

import { api } from "./api.js";
import { chf, day, fill, h, icon, iconEl, toast } from "./util.js";

const svg = (inner, size = 18) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;
const SEND = svg('<path d="M21 3L10 14"/><path d="M21 3l-7 18-4-7-7-4 18-7z"/>');
const SWAP = svg('<path d="M7 4L3 8l4 4"/><path d="M3 8h14"/><path d="M17 20l4-4-4-4"/><path d="M21 16H7"/>');
const SIGNAL = { ok: "check", info: "info", warn: "alert", high: "alert", block: "close" };

let optionsCache = null;
async function options() {
  optionsCache ||= api.transfers.options().catch((error) => { optionsCache = null; throw error; });
  return optionsCache;
}
export function resetPay() { optionsCache = null; }

const initials = (name) => (name || "?").replace(/\(.*?\)|[^\p{L}\s]/gu, " ").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");

/**
 * The transfer card. state: { stage: "edit"|"review"|"ask"|"done"|"cancelled", fields, errors, ...prepared }
 * opts: { nav(path), onChange(state) (to keep it in the chat history), compact }
 */
export function transferCard(state, opts = {}) {
  const el = h("div", { class: `tx ${opts.compact ? "tx-compact" : ""}` });
  let busy = false;
  const set = (patch) => { Object.assign(state, patch); opts.onChange?.(state); paint(); };

  async function check(fields) {
    busy = true; paint();
    try {
      const prepared = await api.transfers.prepare(fields);
      set({ stage: "review", errors: {}, knows: false, ...prepared, fields: prepared.fields });
    } catch (error) {
      set({ stage: "edit", fields, errors: error.errors || { _: error.message } });
    } finally { busy = false; paint(); }
  }

  async function confirm() {
    busy = true; paint();
    try {
      const done = await api.transfers.confirm(state.draft_id, Boolean(state.knows));
      set({ stage: "done", payment: done });
      opts.onSent?.(done);
    } catch (error) {
      toast(error.message);
      if (/expired/i.test(error.message)) set({ stage: "edit" });
    } finally { busy = false; paint(); }
  }

  async function undo() {
    busy = true; paint();
    try {
      await api.transfers.undo(state.payment.payment_id);
      set({ stage: "cancelled", undone: true });
      opts.onSent?.(null);
    } catch (error) { toast(error.message); } finally { busy = false; paint(); }
  }

  const paint = () => fill(el, ({ edit: editView, review: reviewView, done: doneView, cancelled: cancelledView })[state.stage]?.() || editView());

  // --- edit ------------------------------------------------------------------------------------------
  function editView() {
    const f = { execution_date: null, ...(state.fields || {}) };
    const errors = state.errors || {};
    const box = h("div", { class: "tx-form" }, h("div", { class: "loading small" }, h("span", { class: "spinner" }), "Loading your accounts…"));
    options().then((o) => {
      const own = Boolean(f.credit_account_id);
      const field = (key, label, input, hint) => h("label", { class: `tx-field ${errors[key] ? "has-error" : ""}` },
        h("span", { class: "tx-label" }, label), input, errors[key] ? h("span", { class: "tx-error" }, errors[key]) : hint ? h("span", { class: "tx-hint" }, hint) : null);
      const input = (key, attrs) => h("input", { value: f[key] ?? "", oninput: (e) => { f[key] = e.target.value; }, ...attrs });
      const accounts = o.accounts;
      const debit = h("select", { onchange: (e) => { f.debit_account_id = e.target.value; } },
        accounts.map((a) => h("option", { value: a.account_id, selected: (f.debit_account_id || accounts.find((x) => x.type === "current")?.account_id) === a.account_id ? true : null },
          `${a.name} · ${chf(a.balance)}`)));
      f.debit_account_id ||= accounts.find((x) => x.type === "current")?.account_id;
      const amount = h("div", { class: "tx-amount-input" }, h("span", {}, "CHF"),
        input("amount", { type: "number", min: "0.01", step: "0.05", inputmode: "decimal", placeholder: "0.00", "aria-label": "Amount in CHF" }));
      const mode = h("div", { class: "seg tx-mode" },
        h("button", { type: "button", class: own ? "" : "on", onclick: () => { f.credit_account_id = null; state.fields = f; paint(); } }, iconEl("arrow", 13), " To someone"),
        h("button", { type: "button", class: own ? "on" : "", onclick: () => { f.credit_account_id = accounts.find((a) => a.account_id !== f.debit_account_id)?.account_id; state.fields = f; paint(); } }, h("span", { class: "ic", html: SWAP.replace(/18/g, "13") }), " Between my accounts"));
      const recipient = own
        ? field("credit_account_id", "To my account", h("select", { onchange: (e) => { f.credit_account_id = e.target.value; } },
            accounts.filter((a) => a.account_id !== f.debit_account_id).map((a) => h("option", { value: a.account_id, selected: a.account_id === f.credit_account_id ? true : null }, `${a.name} · ${chf(a.balance)}`))))
        : [
            field("payee_name", "Recipient", input("payee_name", { type: "text", placeholder: "Name or company", autocomplete: "off", maxlength: 70 })),
            field("payee_iban", "IBAN", input("payee_iban", { type: "text", placeholder: "CH00 0000 0000 0000 0000 0", autocomplete: "off", spellcheck: "false", class: "mono" }),
              "From the invoice or from the person directly"),
          ];
      const known = !own && o.payees.length ? h("div", { class: "tx-known" },
        h("span", { class: "tx-label" }, "People and companies you've paid"),
        h("div", { class: "tx-known-list" }, o.payees.slice(0, opts.compact ? 6 : 10).map((p) =>
          h("button", { type: "button", class: `tx-payee ${f.payee_name === p.name ? "on" : ""}`, title: `${p.iban} · ${p.count} payments`,
            onclick: () => { f.payee_name = p.name; f.payee_iban = p.iban; state.fields = f; state.errors = {}; paint(); } },
            h("span", { class: `tx-avatar ${p.company ? "co" : ""}` }, initials(p.name)), h("span", { class: "tx-payee-name" }, p.name))))) : null;
      fill(box,
        mode,
        known,
        h("div", { class: "tx-grid" },
          recipient,
          field("amount", "Amount", amount),
          field("debit_account_id", "From", debit),
          field("execution_date", "When", input("execution_date", { type: "date", min: o.today, value: f.execution_date || o.today })),
          own ? null : field("message", "Message to the recipient (optional)", input("message", { type: "text", maxlength: 140, placeholder: "e.g. Concert tickets" }))),
        errors._ ? h("p", { class: "tx-error" }, errors._) : null,
        h("div", { class: "tx-actions" },
          opts.onCancel || state.fromChat ? h("button", { class: "btn btn-ghost", type: "button", onclick: () => (opts.onCancel ? opts.onCancel() : set({ stage: "cancelled" })) }, "Cancel") : null,
          h("button", { class: "btn btn-primary", type: "button", disabled: busy ? true : null,
            onclick: () => check({ ...f, amount: f.amount === "" || f.amount === undefined ? null : Number(f.amount), execution_date: f.execution_date || o.today }) },
            busy ? h("span", { class: "spinner light" }) : iconEl("shield", 15), busy ? "Checking…" : "Check transfer")));
    }).catch((error) => fill(box, h("p", { class: "tx-error" }, `Could not load your accounts: ${error.message}`)));
    return h("div", { class: "tx-edit" }, box);
  }

  // --- review: the summary and the bank's safety check -----------------------------------------------
  function reviewView() {
    const s = state.summary, verdict = state.verdict;
    const needsAnswer = verdict === "ask" && !state.knows;
    const after = s.from_balance - s.amount;
    const head = h("div", { class: "tx-hero" },
      h("div", { class: "tx-hero-amount num" }, s.amount_text),
      h("div", { class: "tx-route" },
        h("div", { class: "tx-party" }, h("span", { class: "tx-avatar mine" }, initials(s.from)),
          h("div", {}, h("b", {}, s.from), h("span", { class: "muted" }, s.from_iban || ""))),
        h("span", { class: "tx-route-line", html: icon("arrow", 16) }),
        h("div", { class: "tx-party" }, h("span", { class: `tx-avatar ${s.own ? "mine" : ""}` }, initials(s.to)),
          h("div", {}, h("b", {}, s.to), h("span", { class: "muted mono" }, s.to_iban || "")))),
      h("dl", { class: "tx-facts" },
        h("div", {}, h("dt", {}, "When"), h("dd", {}, s.date_text === "today" ? "Today" : s.date_text)),
        h("div", {}, h("dt", {}, `${s.from} afterwards`), h("dd", { class: "num" }, chf(after))),
        s.message ? h("div", {}, h("dt", {}, "Message"), h("dd", {}, `“${s.message}”`)) : null));

    const signals = state.signals || [];
    const bad = signals.filter((x) => x.level !== "ok");
    const good = signals.filter((x) => x.level === "ok");
    const row = (x) => h("li", { class: `tx-signal lv-${x.level}` },
      h("span", { class: "tx-signal-ic", html: icon(SIGNAL[x.level] || "info", 13) }),
      h("div", {}, h("b", {}, x.title), x.text ? h("span", {}, x.text) : null));
    const checkBox = h("div", { class: `tx-check v-${verdict}` },
      h("div", { class: "tx-check-head" }, iconEl("shield", 15),
        h("b", {}, { ok: "Safety check passed", careful: "Safety check: worth a look", ask: "Safety check: please stop for a second", blocked: "Can't be sent like this" }[verdict]),
        h("span", { class: "muted" }, `${good.length} of ${signals.length} fine`)),
      h("ul", { class: "tx-signals" }, bad.map(row), good.length ? h("li", { class: "tx-signals-good" }, h("details", {},
        h("summary", {}, `${good.length} check${good.length === 1 ? "" : "s"} passed`), h("ul", {}, good.map(row)))) : null));

    // "Do you know this person?" — the extra question before a risky transfer.
    const ask = verdict === "ask" ? h("div", { class: `tx-ask ${state.knows ? "answered" : ""}` },
      state.knows
        ? [iconEl("check", 15), h("span", {}, `You said you know ${s.to} and got the IBAN from them directly.`)]
        : [
            h("div", { class: "tx-ask-q" }, h("span", { class: "tx-ask-ic", html: icon("heart", 18) }),
              h("div", {}, h("b", {}, `Do you know ${s.to} personally?`),
                h("p", {}, "And did you get this IBAN from them directly, not in a message, an e-mail or a call from someone you don't know? "
                  + "Money sent to a scammer is almost never returned. It's okay to stop here and ask someone you trust."))),
            h("div", { class: "tx-ask-actions" },
              h("button", { class: "btn btn-ghost", type: "button", onclick: () => set({ stage: "cancelled", reason: "unknown" }) }, "No, or I'm not sure"),
              h("button", { class: "btn btn-outline", type: "button", onclick: () => set({ knows: true }) }, "Yes, I know them")),
          ]) : null;

    return h("div", { class: "tx-review" }, head, checkBox, ask,
      h("div", { class: "tx-actions" },
        h("button", { class: "btn btn-ghost", type: "button", onclick: () => set({ stage: "edit" }) }, iconEl("edit", 14), "Change"),
        h("button", { class: "btn btn-ghost", type: "button", onclick: () => set({ stage: "cancelled" }) }, "Cancel"),
        verdict !== "blocked" ? h("button", { class: "btn btn-primary tx-send", type: "button", disabled: busy || needsAnswer ? true : null, title: needsAnswer ? "Please answer the question above first" : null, onclick: confirm },
          busy ? h("span", { class: "spinner light" }) : h("span", { class: "ic", html: SEND.replace(/18/g, "15") }), `Yes, transfer ${s.amount_text}`) : null),
      h("p", { class: "tx-fine muted" }, iconEl("lock", 12), " Nothing is sent before you confirm. Checked by the bank's rules, not by the AI."));
  }

  function doneView() {
    const s = state.summary, p = state.payment;
    return h("div", { class: "tx-done" },
      h("div", { class: "tx-done-mark", html: icon("check", 26) }),
      h("div", { class: "tx-done-text" },
        h("b", {}, `${s.amount_text} to ${s.to}`),
        h("span", { class: "muted" }, `Order placed · executes ${p.execution_date === state.fields?.execution_date && s.date_text === "today" ? "today" : day(p.execution_date)} · ${p.payment_id}`)),
      h("div", { class: "tx-actions" },
        h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: () => opts.nav?.(p.path) }, iconEl("list", 14), "Show in payments"),
        h("button", { class: "btn btn-ghost btn-small", type: "button", disabled: busy ? true : null, onclick: undo }, "Undo")));
  }

  function cancelledView() {
    if (state.reason === "unknown") {
      return h("div", { class: "tx-cancelled safe" },
        h("div", { class: "tx-done-mark calm", html: icon("shield", 22) }),
        h("div", {}, h("b", {}, "Good call. Nothing was sent."),
          h("p", {}, "If someone is pressuring you to pay quickly, that alone is a warning sign. Talk to someone you trust, or call the bank: "
            + "we'll never ask you to move money to a “safe account”."),
          h("div", { class: "tx-actions left" },
            h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: () => set({ stage: "review", knows: false, reason: null }) }, "Back"))));
    }
    return h("div", { class: "tx-cancelled" }, iconEl("close", 14),
      h("span", {}, state.undone ? "Taken back. The order was deleted and nothing will be sent." : "Cancelled. Nothing was sent."),
      !state.undone ? h("button", { class: "link", type: "button", onclick: () => set({ stage: state.summary ? "review" : "edit" }) }, "Undo") : null);
  }

  paint();
  return el;
}

/** The Pay tab: the card on the left, the people you pay and how it's kept safe on the right. */
export function renderPay(opts) {
  let state = { stage: "edit", fields: {} };
  const cardBox = h("div", { class: "pay-card-box" });
  const side = h("aside", { class: "pay-side" });
  const start = (fields = {}) => {
    state = { stage: "edit", fields };
    fill(cardBox, transferCard(state, { nav: opts.nav, onSent: () => { opts.onSent?.(); loadSide(); } }));
  };
  const loadSide = () => {
    resetPay();
    options().then((o) => fill(side,
      h("section", { class: "pay-panel" },
        h("h4", {}, "Your accounts"),
        h("ul", { class: "pay-accounts" }, o.accounts.map((a) => h("li", {},
          h("span", { class: "tx-avatar mine" }, initials(a.name)),
          h("div", {}, h("b", {}, a.name), h("span", { class: "muted mono" }, a.iban || "")),
          h("span", { class: "num" }, chf(a.balance)))))),
      h("section", { class: "pay-panel pay-safe" },
        h("h4", {}, iconEl("shield", 14), " Every transfer is checked"),
        h("ul", {},
          h("li", {}, "IBAN valid, and does it belong to that name in your history?"),
          h("li", {}, "First payment to someone, or new bank details for someone you know"),
          h("li", {}, "Accounts abroad, unusual amounts, words scammers use"),
          h("li", {}, "Enough left for your bills until payday")),
        h("p", { class: "muted small" }, "Something looks off? You'll be asked if you really know the person before anything can be sent.")))).catch(() => fill(side));
  };
  start();
  loadSide();
  return h("div", { class: "pay" },
    h("div", { class: "pay-main" },
      h("div", { class: "pay-head" },
        h("h2", {}, "Send money"),
        h("p", { class: "muted" }, "Or just write it in the chat: ", h("i", {}, "“Send CHF 50 to Max Muster, CH93 0076 2011 6238 5295 7”"))),
      cardBox),
    side);
}
