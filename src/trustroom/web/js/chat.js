// The chat tab: a light way to ask about one's own money. Answers come from the backend (/api/chat),
// grounded in the customer's data, with links to the bookings behind them.
//
// Every answer has the same shape: the key in bold first, then a short explanation (justified), one next step.
// Figures are highlighted and say on hover what they are; memories the answer used are shown, and new things the
// customer mentioned can be saved as a memory with one click.

import { api } from "./api.js";
import { transferCard } from "./pay.js";
import { purchaseCard } from "./purchase.js";
import { fill, h, icon, iconEl, toast } from "./util.js";

const history = []; // [{role, content, key?, text?, step?, links?, source?, figures?, memories_used?, remember?, ...}]
let busy = false;

/** Forget the conversation (e.g. when another customer logs in). */
export function resetChat() {
  history.length = 0;
  busy = false;
}

/** Text with its figures highlighted: each known figure becomes a mark that tells its meaning on hover. */
function withFigures(text, figures) {
  if (!text) return [];
  const known = (figures || []).filter((f) => f.value && text.includes(f.value)).sort((a, b) => b.value.length - a.value.length);
  if (!known.length) return [text];
  const pattern = new RegExp(`(${known.map((f) => f.value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g");
  return text.split(pattern).filter((part) => part !== "").map((part) => {
    const fig = known.find((f) => f.value === part);
    return fig ? h("mark", { class: "fig", title: fig.means, "data-tip": fig.means, tabindex: "0" }, part) : part;
  });
}

/** opts: { firstName, suggestions, llm, nav(path), track(kind, extra), calm(): boolean, openMemory() } */
export function renderChat(opts) {
  const list = h("div", { class: "chat-list", "aria-live": "polite" });
  const input = h("textarea", { rows: 1, placeholder: "Ask about your money…", "aria-label": "Your question" });
  const send = h("button", { class: "btn btn-primary chat-send", "aria-label": "Send", html: icon("arrow", 18) });

  const paint = () => {
    const calm = opts.calm?.();
    input.placeholder = calm ? "Tell me what's on your mind…" : "Ask about your money…";
    fill(list,
      history.length ? null : h("div", { class: "chat-hello" },
        h("div", { class: `chat-avatar big ${calm ? "calm" : ""}`, html: icon(calm ? "heart" : "shield", 26) }),
        h("h3", {}, calm ? `I'm here, ${opts.firstName}. One thing at a time.` : `Hi ${opts.firstName}, what would you like to know?`),
        h("p", { class: "muted" }, opts.llm
          ? "I answer from your own accounts and what you've told me, with Apertus, the bank's AI. Nothing leaves the bank."
          : "I answer from your own accounts. Nothing leaves the bank.")),
      history.map(bubble),
      busy ? h("div", { class: "bubble bot typing" }, h("span"), h("span"), h("span")) : null,
      !busy ? h("div", { class: "chat-chips" }, (history.at(-1)?.suggestions || (history.length ? [] : opts.suggestions)).map((q) =>
        h("button", { class: "chip", onclick: () => ask(q) }, q))) : null,
    );
    list.scrollTop = list.scrollHeight;
  };

  const sourceLine = (m) => {
    if (m.source === "apertus") {
      const web = m.web?.sources?.length ? " · general facts from the web" : "";
      return (m.checked ? (m.corrected ? " Apertus · corrected, figures checked" : " Apertus · figures checked against your data") : " Apertus") + web;
    }
    if (m.source === "purchase") return " Prices from the sources below · affordability and plan calculated from your data";
    if (m.source === "goal") return " Saved in your TrustRoom · plan calculated from your data";
    if (m.source === "transfer") return " Prepared by the bank's rules · nothing is sent before you confirm";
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

  const bubble = (m) => m.role === "user"
    ? h("div", { class: "bubble user" }, m.content)
    : h("div", { class: `bubble bot ${m.calm ? "calm" : ""}` },
        m.key ? h("p", { class: "bubble-key" }, withFigures(m.key, m.figures)) : null,
        m.text ? h("p", { class: "bubble-body" }, withFigures(m.text, m.figures)) : null,
        m.purchase ? purchaseCard(m.purchase, { onGoal: opts.onGoal, nav: opts.nav }) : null,
        m.transfer ? transferCard(Object.assign(m.transfer, { fromChat: true }), { nav: opts.nav, compact: true, onSent: opts.onSent }) : null,
        m.step ? h("p", { class: "bubble-step" }, iconEl("arrow", 14), h("span", {}, h("b", {}, "Next step: "), withFigures(m.step, m.figures))) : null,
        m.memories_used?.length ? h("div", { class: "bubble-memories" },
          h("span", { class: "muted small" }, iconEl("memory", 13), " Remembered:"),
          m.memories_used.map((mem) => h("button", { class: "mem-chip", type: "button", title: "Open your memories", onclick: () => opts.openMemory?.() }, mem.text))) : null,
        m.links?.length ? h("div", { class: "bubble-links" }, m.links.map((l) =>
          h("button", { class: "btn btn-ghost btn-small", onclick: () => { opts.track("trace", { module: "chat" }); opts.nav(l.path); } }, iconEl("list", 14), l.label))) : null,
        m.quotes?.length ? h("div", { class: "bubble-quotes" }, m.quotes.map((q) =>
          h("blockquote", { class: "web-quote" }, h("span", {}, `«${q.text}»`),
            h("a", { href: q.url, target: "_blank", rel: "noopener noreferrer", class: "web-quote-src" }, `${q.domain} [${q.n}]`)))) : null,
        m.web?.sources?.length ? h("div", { class: "bubble-web" },
          h("div", { class: "web-query" }, iconEl("search", 13), " Searched the web for ", h("b", {}, `“${m.web.query}”`),
            h("span", { class: "muted" }, " · nothing personal was sent")),
          h("ol", { class: "web-sources" }, m.web.sources.map((s) => h("li", { value: s.n },
            h("a", { href: s.url, target: "_blank", rel: "noopener noreferrer" }, s.title), h("span", { class: "muted" }, ` · ${s.domain}`))))) : null,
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
    try {
      // The model sees earlier answers as plain text: key, then explanation.
      const messages = history.map((m) => ({ role: m.role, content: m.role === "user" ? m.content : [m.key, m.text].filter(Boolean).join(" ") }));
      const r = await api.chat(messages, calm);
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
  if (opts.initial) setTimeout(() => ask(opts.initial), 0); // ?tab=chat&ask=… (demo links)
  return h("div", { class: "chat" }, list, h("div", { class: "chat-input" }, input, send));
}
