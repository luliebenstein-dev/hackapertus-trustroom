// The chat tab: a light way to ask about one's own money. Answers come from the backend (/api/chat),
// grounded in the customer's data, with links to the bookings behind them.
//
// Every answer has the same shape: the key in bold first, then a short explanation (justified), one next step.
// Figures are highlighted and say on hover what they are; memories the answer used are shown, and new things the
// customer mentioned can be saved as a memory with one click.

import { api } from "./api.js";
import { transferCard } from "./pay.js";
import { purchaseCard } from "./purchase.js";
import { signedBars } from "./analyst.js";
import { barChart, PALETTE } from "./charts.js";
import { chf, fill, h, icon, iconEl, toast } from "./util.js";

const history = []; // [{role, content, key?, text?, step?, links?, source?, figures?, memories_used?, remember?, ...}]
const attached = []; // documents uploaded in this conversation: {id, name, kind, kind_label}
let busy = false;
let uploading = null; // the name of the file being read right now

/** Forget the conversation (e.g. when another customer logs in). */
export function resetChat() {
  if (storeKey) sessionStorage.removeItem(storeKey);  // another customer: nothing of this conversation stays
  storeKey = null;
  history.length = 0;
  attached.length = 0;
  busy = false;
  uploading = null;
}

let openPath = null; // set by renderChat: opens the bookings behind a figure

/** Text with its figures highlighted: each known figure tells its meaning on hover; one with bookings behind it opens
 *  them on a click (or Enter), in the e-banking. */
function withFigures(text, figures) {
  if (!text) return [];
  const known = (figures || []).filter((f) => f.value && text.includes(f.value)).sort((a, b) => b.value.length - a.value.length);
  if (!known.length) return [text];
  const pattern = new RegExp(`(${known.map((f) => f.value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g");
  return text.split(pattern).filter((part) => part !== "").map((part) => {
    const fig = known.find((f) => f.value === part);
    if (!fig) return part;
    if (!fig.path || !openPath) return h("mark", { class: "fig", title: fig.means, "data-tip": fig.means, tabindex: "0" }, part);
    const tip = `${fig.means} · click to see the bookings`;
    const go = () => openPath(fig.path);
    return h("mark", { class: "fig linked", role: "link", title: tip, "data-tip": tip, tabindex: "0", onclick: go,
      onkeydown: (e) => { if (e.key === "Enter") go(); } }, part);
  });
}

/** opts: { firstName, suggestions, llm, nav(path), track(kind, extra), calm(): boolean, openMemory(),
 *          widgetPreview(spec) -> {title, body}, pinWidget(spec) -> Promise } */
// The conversation survives a reload and a page change in the e-banking (which reloads the TrustRoom): kept in this
// browser tab's sessionStorage, per customer. It stays on the device and is gone when the tab is closed.
let storeKey = null;
function restore(key) {
  if (storeKey === key) return;
  storeKey = key;
  history.length = 0;
  attached.length = 0;
  try {
    const saved = key && JSON.parse(sessionStorage.getItem(key) || "null");
    if (saved?.history) history.push(...saved.history);
    if (saved?.attached) attached.push(...saved.attached);
  } catch { /* nothing saved, or not readable: start empty */ }
}
function save() {
  if (!storeKey) return;
  try {
    const keep = history.slice(-40).map((m) => (m.widgetState === "pinning" ? { ...m, widgetState: null } : m));
    sessionStorage.setItem(storeKey, JSON.stringify({ history: keep, attached }));
  } catch { /* storage full or blocked: the chat still works, it just won't survive a reload */ }
}

export function renderChat(opts) {
  restore(opts.storeKey || null);
  openPath = (path) => { opts.track?.("trace", { module: "chat" }); opts.nav(path); };
  const list = h("div", { class: "chat-list", "aria-live": "polite" });
  const input = h("textarea", { rows: 1, placeholder: "Ask about your money…", "aria-label": "Your question" });
  const send = h("button", { class: "btn btn-primary chat-send", "aria-label": "Send", html: icon("arrow", 18) });
  const fileInput = h("input", { type: "file", accept: ".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff", hidden: true, "aria-hidden": "true" });
  const clip = h("button", { class: "chat-clip", type: "button", title: "Upload a document (payslip, offer, contract …). It stays inside the bank.",
    "aria-label": "Upload a document", html: icon("clip", 19) });
  const attachRow = h("div", { class: "chat-attached" });
  clip.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => { if (fileInput.files?.[0]) upload(fileInput.files[0]); fileInput.value = ""; });

  const paintAttached = () => (save(), fill(attachRow,
    attached.map((d) => h("span", { class: "doc-chip", title: `${d.kind_label}: ${d.name}` }, iconEl("doc", 13), h("span", { class: "doc-chip-name" }, d.name),
      h("button", { class: "doc-chip-x", type: "button", title: "Stop using this document in the chat", "aria-label": `Detach ${d.name}`,
        onclick: () => { attached.splice(attached.indexOf(d), 1); paintAttached(); } }, "×"))),
    uploading ? h("span", { class: "doc-chip reading" }, h("span", { class: "spinner small" }), ` Reading ${uploading} inside the bank…`) : null));

  async function upload(file) {
    if (busy || uploading) return;
    if (file.size > 10 * 1024 * 1024) { toast("The file is larger than 10 MB."); return; }
    uploading = file.name;
    history.push({ role: "user", content: `Uploaded a document: ${file.name}`, upload: file.name });
    busy = true;
    paintAttached(); paint();
    try {
      const r = await api.documents.upload(file);
      attached.push(r.document);
      history.push({ ...r.intro, role: "assistant" });
      opts.onDocument?.(r.document);
      opts.track?.("expand", { module: "chat", detail: true });
    } catch (error) {
      history.push({ role: "assistant", key: "I couldn't read that document.", text: error.message, source: "error" });
    }
    uploading = null;
    busy = false;
    paintAttached(); paint();
    input.focus();
  }

  const paint = () => {
    const calm = opts.calm?.();
    input.placeholder = calm ? "Tell me what's on your mind…" : "Ask about your money…";
    fill(list,
      history.length ? null : h("div", { class: "chat-hello" },
        h("div", { class: `chat-avatar big ${calm ? "calm" : ""}`, html: icon(calm ? "heart" : "shield", 26) }),
        h("h3", {}, calm ? `I'm here, ${opts.firstName}. One thing at a time.` : `Hi ${opts.firstName}, what would you like to know?`),
        h("p", { class: "muted" }, opts.llm
          ? "I answer from your own accounts, your documents and what you've told me, with Apertus, the bank's AI. Nothing leaves the bank without your yes."
          : "I answer from your own accounts. Nothing leaves the bank.")),
      history.map(bubble),
      busy ? h("div", { class: "bubble bot typing" }, h("span"), h("span"), h("span")) : null,
      !busy ? h("div", { class: "chat-chips" }, (history.at(-1)?.suggestions || (history.length ? [] : opts.suggestions)).map((q) =>
        h("button", { class: "chip", onclick: () => ask(q) }, q))) : null,
    );
    list.scrollTop = list.scrollHeight;
    if (!busy) save();
  };

  const sourceLine = (m) => {
    if (m.source === "apertus") {
      const web = m.web?.sources?.length ? " · general facts from the web" : "";
      return (m.checked ? (m.corrected ? " Apertus · corrected, figures checked" : " Apertus · figures checked against your data") : " Apertus") + web;
    }
    if (m.source === "purchase") return " Prices from the sources below · affordability and plan calculated from your data";
    if (m.source === "goal") return " Saved in your TrustRoom · plan calculated from your data";
    if (m.source === "transfer") return " Prepared by the bank's rules · nothing is sent before you confirm";
    if (m.source === "document") return m.intent === "payslip" ? " Your document, read inside the bank · compared with your account by the bank"
      : " Your document, read inside the bank · its figures quoted word for word";
    if (m.source === "widget") return " Built from your data · added to your dashboard only when you click";
    if (m.source === "consent") return " Nothing has left the bank";
    if (m.intent === "chart") return " Calculated from your data · added to your dashboard only when you click";
    if (m.source === "facts") return m.translated ? " Calculated from your data · translated by Apertus" : " Calculated from your data";
    return "";
  };

  const rememberBox = (m) => (m.remember || []).map((text, i) => {
    const state = m.rememberState?.[i];
    if (state === "saved") return h("div", { class: "remember saved" }, iconEl("check", 14), ` Remembered: “${text}”`);
    if (state === "no") return null;
    const decide = async (save) => {
      m.rememberState = { ...(m.rememberState || {}), [i]: save ? "saved" : "no" };
      if (save) {
        try {
          await api.memories.add(text, "chat");
          toast("Saved in your memories");
        } catch (error) {
          m.rememberState[i] = undefined;
          toast(`Could not save it: ${error.message}`);
        }
      }
      paint();
    };
    return h("div", { class: "remember" },
      h("span", { class: "remember-q" }, iconEl("memory", 14), " Remember this for next time? ", h("i", {}, `“${text}”`)),
      h("span", { class: "remember-actions" },
        h("button", { class: "btn btn-primary btn-small", onclick: () => decide(true) }, "Remember"),
        h("button", { class: "btn btn-ghost btn-small", onclick: () => decide(false) }, "No thanks")));
  });

  // "Look this up on the internet?": the exact words that would leave the bank, sent only after a yes.
  async function allowSearch(m, yes) {
    if (busy) return;
    m.consentState = yes ? "yes" : "no";
    if (!yes) { paint(); return; }
    const at = history.indexOf(m);
    const userAt = history.slice(0, at).map((x) => x.role).lastIndexOf("user");
    busy = true;
    paint();
    try {
      const messages = history.slice(0, userAt + 1).map((x) => ({ role: x.role, content: x.role === "user" ? x.content : [x.key, x.text].filter(Boolean).join(" ") }));
      const r = await api.chat(messages, Boolean(opts.calm?.()), { web_query: m.consent.query, document_ids: attached.map((d) => d.id) });
      history.push({ role: "assistant", ...r });
    } catch (error) {
      history.push({ role: "assistant", key: "Sorry, that didn't work.", text: error.message, source: "error" });
    }
    busy = false;
    paint();
  }

  const consentBox = (m) => {
    if (!m.consent) return null;
    if (m.consentState === "no") return h("div", { class: "consent done" }, iconEl("lock", 13), " Not searched. Nothing left the bank.");
    if (m.consentState === "yes") return h("div", { class: "consent done" }, iconEl("check", 13), ` You allowed a search for “${m.consent.query}”.`);
    const words = m.consent.queries?.length ? m.consent.queries : [m.consent.query];
    return h("div", { class: "consent" },
      h("div", { class: "consent-head" }, iconEl("search", 15), h("b", {}, "Look this up on the internet?")),
      h("p", { class: "consent-text" }, words.length > 1 ? "Only these searches would leave the bank, nothing about you:" : "Only these words would leave the bank, nothing about you:"),
      h("div", { class: "consent-words" }, words.map((w) => h("code", {}, w))),
      h("div", { class: "consent-actions" },
        h("button", { class: "btn btn-primary btn-small", type: "button", onclick: () => allowSearch(m, true) }, iconEl("search", 14), "Yes, search"),
        h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: () => allowSearch(m, false) }, "No, thanks")));
  };

  const widgetCard = (m) => {
    let preview = null;
    try { preview = opts.widgetPreview?.(m.widget); } catch (error) { console.error(error); }
    if (!preview) return null;
    const pin = async () => {
      m.widgetState = "pinning";
      paint();
      try {
        await opts.pinWidget(m.widget);
        m.widgetState = "pinned";
      } catch (error) {
        m.widgetState = null;
        toast(`Could not add it: ${error.message}`);
      }
      paint();
    };
    return h("div", { class: "widget-card" },
      h("div", { class: "widget-card-head" }, iconEl("grid", 14), h("b", {}, preview.title), h("span", { class: "widget-tag" }, "Preview")),
      h("div", { class: "widget-card-body" }, preview.body),
      h("div", { class: "widget-card-actions" },
        m.widgetState === "pinned"
          ? [h("span", { class: "widget-done" }, iconEl("check", 14), " It's on your e-banking dashboard."),
             h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: () => opts.nav("/dashboard") }, "Open the dashboard")]
          : h("button", { class: "btn btn-primary btn-small", type: "button", disabled: m.widgetState === "pinning" ? true : null, onclick: pin },
              iconEl("pin", 14), m.widgetState === "pinning" ? "Adding…" : "Add to my dashboard")));
  };

  // A chart answer: drawn here, and pinnable as a bar-chart widget in the bank's declarative format.
  const chartCard = (m) => {
    const c = m.chart;
    const series = c.series.map((s, i) => ({ name: s.name, values: s.values, color: s.color || PALETTE[i % PALETTE.length] }));
    const question = history.slice(0, history.indexOf(m)).filter((x) => x.role === "user").at(-1)?.content || c.title;
    const widget = { title: c.title, custom: { format: "declarative", spec: { type: "bar", currency: "CHF",
      data: series.flatMap((s) => c.labels.map((label, i) => ({ label, value: s.values[i], ...(series.length > 1 ? { series: s.name } : {}) }))) },
      prompt: question, created_by: "Adaptive TrustRoom" } };
    const pin = async () => {
      m.widgetState = "pinning";
      paint();
      try {
        await opts.pinChart(widget);
        m.widgetState = "pinned";
      } catch (error) {
        m.widgetState = null;
        toast(`Could not add it: ${error.message}`);
      }
      paint();
    };
    return h("div", { class: "widget-card chart-card" },
      h("div", { class: "widget-card-head" }, iconEl("chart", 14), h("b", {}, c.title)),
      h("div", { class: "widget-card-body" },
        series.some((s) => s.values.some((v) => v < 0))  // below zero (a projected gap): bars that go down, not cut off at zero
          ? signedBars({ labels: c.labels, series, height: 230, tipFmt: (v) => chf(v, { round: true }),
              fmt: (v) => `${v < 0 ? "−" : ""}${Math.abs(v) >= 1000 ? `${(Math.abs(v) / 1000).toFixed(Math.abs(v) % 1000 ? 1 : 0)}k` : Math.round(Math.abs(v))}` })
          : barChart({ labels: c.labels, series, height: 210, tipFmt: (v) => chf(v, { round: true }) }),
        series.length > 1 ? h("div", { class: "legend-inline" }, series.map((s) => h("span", {}, h("i", { class: "sw", style: { background: s.color } }), s.name))) : null),
      h("div", { class: "widget-card-actions" },
        m.widgetState === "pinned"
          ? [h("span", { class: "widget-done" }, iconEl("check", 14), " It's on your e-banking dashboard."),
             h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: () => opts.nav("/dashboard") }, "Open the dashboard")]
          : h("button", { class: "btn btn-primary btn-small", type: "button", disabled: m.widgetState === "pinning" ? true : null, onclick: pin },
              iconEl("pin", 14), m.widgetState === "pinning" ? "Adding…" : "Add to my dashboard")));
  };

  const bubble = (m) => m.role === "user"
    ? h("div", { class: `bubble user${m.upload ? " upload" : ""}` }, m.upload ? [iconEl("doc", 14), " ", m.upload] : m.content)
    : h("div", { class: `bubble bot ${m.calm ? "calm" : ""}` },
        m.key ? h("p", { class: "bubble-key" }, withFigures(m.key, m.figures)) : null,
        m.text ? h("p", { class: "bubble-body" }, withFigures(m.text, m.figures)) : null,
        m.purchase ? purchaseCard(m.purchase, { onGoal: opts.onGoal, nav: opts.nav }) : null,
        m.transfer ? transferCard(Object.assign(m.transfer, { fromChat: true }), { nav: opts.nav, compact: true, onSent: opts.onSent }) : null,
        m.widget ? widgetCard(m) : null,
        m.chart ? chartCard(m) : null,
        m.step ? h("p", { class: "bubble-step" }, iconEl("arrow", 14), h("span", {}, h("b", {}, "Next step: "), withFigures(m.step, m.figures))) : null,
        m.memories_used?.length ? h("div", { class: "bubble-memories" },
          h("span", { class: "muted small" }, iconEl("memory", 13), " Remembered:"),
          m.memories_used.map((mem) => h("button", { class: "mem-chip", type: "button", title: "Open your memories", onclick: () => opts.openMemory?.() }, mem.text))) : null,
        m.links?.length ? h("div", { class: "bubble-links" }, m.links.map((l) =>
          h("button", { class: "btn btn-ghost btn-small", onclick: () => { opts.track("trace", { module: "chat" }); opts.nav(l.path); } }, iconEl("list", 14), l.label))) : null,
        m.quotes?.length ? h("div", { class: "bubble-quotes" }, m.quotes.map((q) =>
          h("blockquote", { class: `web-quote${q.url ? "" : " doc"}` }, h("span", {}, `«${q.text}»`),
            q.url ? h("a", { href: q.url, target: "_blank", rel: "noopener noreferrer", class: "web-quote-src" }, `${q.domain} [${q.n}]`)
              : h("span", { class: "web-quote-src" }, iconEl("doc", 12), ` ${q.domain}`)))) : null,
        m.web?.sources?.length ? h("div", { class: "bubble-web" },
          h("div", { class: "web-query" }, iconEl("search", 13), " Searched the web for ", h("b", {}, `“${m.web.query}”`),
            h("span", { class: "muted" }, " · nothing personal was sent")),
          h("ol", { class: "web-sources" }, m.web.sources.map((s) => h("li", { value: s.n },
            h("a", { href: s.url, target: "_blank", rel: "noopener noreferrer" }, s.title), h("span", { class: "muted" }, ` · ${s.domain}`))))) : null,
        consentBox(m),
        rememberBox(m),
        m.note ? h("div", { class: "bubble-note" }, m.note) : null,
        h("div", { class: "bubble-source" }, iconEl("shield", 12), sourceLine(m)));

  async function ask(text) {
    text = (text || "").trim();
    if (!text || busy) return;
    history.push({ role: "user", content: text });
    busy = true;
    input.value = "";
    paint();
    const calm = Boolean(opts.calm?.());
    const before = history.slice(0, -1).filter((m) => m.role === "assistant").at(-1);  // "nur 14 Tage" refines the widget just shown
    try {
      // The model sees earlier answers as plain text: key, then explanation.
      const messages = history.map((m) => ({ role: m.role, content: m.role === "user" ? m.content : [m.key, m.text].filter(Boolean).join(" ") }));
      const r = await api.chat(messages, calm, { document_ids: attached.map((d) => d.id), last_widget: before?.widget || null });
      history.push({ role: "assistant", ...r, calm });
      if (r.room_changed) opts.onRoomChanged?.(); // the goal changed: the room (and its goal tab) follow at once
    } catch (error) {
      history.push({ role: "assistant", key: "Sorry, that didn't work.", text: error.message, source: "error" });
    }
    busy = false;
    paint();
    input.focus();
  }

  send.addEventListener("click", () => ask(input.value));
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(input.value); }
  });
  paint();
  paintAttached();
  if (opts.initial) setTimeout(() => ask(opts.initial), 0); // ?tab=chat&ask=… (demo links)
  const box = h("div", { class: "chat" }, list, attachRow, h("div", { class: "chat-input" }, clip, fileInput, input, send));
  // Drop a file anywhere on the chat to upload it.
  box.addEventListener("dragover", (e) => { if (e.dataTransfer?.types?.includes("Files")) { e.preventDefault(); box.classList.add("dropping"); } });
  box.addEventListener("dragleave", (e) => { if (!box.contains(e.relatedTarget)) box.classList.remove("dropping"); });
  box.addEventListener("drop", (e) => { e.preventDefault(); box.classList.remove("dropping"); const f = e.dataTransfer?.files?.[0]; if (f) upload(f); });
  return box;
}
