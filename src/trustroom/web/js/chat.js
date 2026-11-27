// The chat tab: a light way to ask about one's own money. Answers come from the backend (/api/chat),
// grounded in the customer's data, with links to the bookings behind them.

import { api } from "./api.js";
import { h, icon, iconEl } from "./util.js";

const history = []; // [{role, content, links?, source?, note?}]
let busy = false;

/** Forget the conversation (e.g. when another customer logs in). */
export function resetChat() {
  history.length = 0;
  busy = false;
}

/** opts: { firstName, suggestions, llm, nav(path), track(kind, extra) } */
export function renderChat(opts) {
  const list = h("div", { class: "chat-list", "aria-live": "polite" });
  const input = h("textarea", { rows: 1, placeholder: "Ask about your money…", "aria-label": "Your question" });
  const send = h("button", { class: "btn btn-primary chat-send", "aria-label": "Send", html: icon("arrow", 18) });

  const paint = () => {
    list.replaceChildren(...[ // replaceChildren would print null and arrays as text: flatten and drop empties
      history.length ? null : h("div", { class: "chat-hello" },
        h("div", { class: "chat-avatar big", html: icon("shield", 26) }),
        h("h3", {}, `Hi ${opts.firstName}, what would you like to know?`),
        h("p", { class: "muted" }, opts.llm
          ? "I answer from your own accounts, with Apertus, the bank's AI. Nothing leaves the bank."
          : "I answer from your own accounts. Nothing leaves the bank.")),
      history.map(bubble),
      busy ? h("div", { class: "bubble bot typing" }, h("span"), h("span"), h("span")) : null,
      !busy ? h("div", { class: "chat-chips" }, (history.at(-1)?.suggestions || (history.length ? [] : opts.suggestions)).map((q) =>
        h("button", { class: "chip", onclick: () => ask(q) }, q))) : null,
    ].flat().filter(Boolean));
    list.scrollTop = list.scrollHeight;
  };

  const bubble = (m) => m.role === "user"
    ? h("div", { class: "bubble user" }, m.content)
    : h("div", { class: "bubble bot" },
        h("div", { class: "bubble-text" }, m.content),
        m.links?.length ? h("div", { class: "bubble-links" }, m.links.map((l) =>
          h("button", { class: "btn btn-ghost btn-small", onclick: () => { opts.track("trace", { module: "chat" }); opts.nav(l.path); } }, iconEl("list", 14), l.label))) : null,
        m.note ? h("div", { class: "bubble-note" }, m.note) : null,
        h("div", { class: "bubble-source" }, iconEl("shield", 12),
          m.source === "apertus" ? (m.checked ? " Apertus · figures checked against your data" : " Apertus") :
          m.source === "facts" ? " Calculated from your data" : ""));

  async function ask(text) {
    text = (text || "").trim();
    if (!text || busy) return;
    history.push({ role: "user", content: text });
    busy = true;
    input.value = "";
    paint();
    try {
      const r = await api.chat(history.map(({ role, content }) => ({ role, content })));
      history.push({ role: "assistant", content: r.text, links: r.links, source: r.source, checked: r.checked, note: r.note, suggestions: r.suggestions });
    } catch (error) {
      history.push({ role: "assistant", content: `Sorry, that didn't work (${error.message}).`, source: "error" });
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
  return h("div", { class: "chat" }, list, h("div", { class: "chat-input" }, input, send));
}
