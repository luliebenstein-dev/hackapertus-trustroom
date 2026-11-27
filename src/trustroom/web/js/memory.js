// The Memory tab: everything the TrustRoom remembers about the customer, in plain sentences they can read,
// correct, delete or add to, plus an import of memories from another AI assistant (ChatGPT, Claude, …).
// Memories give the chat context. The numbers in the TrustRoom always come from the accounts.

import { api } from "./api.js";
import { fill, h, icon, iconEl, toast } from "./util.js";

const SOURCES = {
  data: { label: "From your accounts", short: "Accounts" },
  you: { label: "From you", short: "You" },
  learned: { label: "Learned from your use", short: "Learned" },
  import: { label: "Imported", short: "Imported" },
  chat: { label: "From our chats", short: "Chat" },
};

/** opts: { nav(path), llm } → element; loads its own data. */
export function renderMemory(opts) {
  let data = null; // { items, deleted }
  let filter = "all";
  let editing = null; // memory id
  let importOpen = false;
  let preview = null; // { origin, items: [{text, relevant, checked}] }
  let adding = false;

  const root = h("div", { class: "memory" }, h("div", { class: "loading" }, h("span", { class: "spinner" }), "Loading your memories…"));

  const run = async (promise, message) => {
    try {
      const result = await promise;
      // Only memory-list responses carry "deleted"; an import preview also has "items" but must not replace the list.
      if (result && "deleted" in result) data = { items: result.items, deleted: result.deleted };
      if (message) toast(message);
      return result;
    } catch (error) {
      toast(`That didn't work: ${error.message}`);
      return null;
    } finally {
      paint();
    }
  };

  function paint() {
    if (!data) return;
    const counts = Object.fromEntries(Object.keys(SOURCES).map((s) => [s, data.items.filter((m) => m.source === s).length]));
    const shown = data.items.filter((m) => filter === "all" || m.source === filter);

    const toolbar = h("div", { class: "mem-toolbar" },
      h("div", { class: "chips" },
        h("button", { class: `chip ${filter === "all" ? "on" : ""}`, onclick: () => { filter = "all"; paint(); } }, `All ${data.items.length}`),
        Object.entries(SOURCES).filter(([s]) => counts[s]).map(([s, v]) =>
          h("button", { class: `chip ${filter === s ? "on" : ""}`, onclick: () => { filter = s; paint(); } }, `${v.short} ${counts[s]}`))),
      h("div", { class: "mem-actions" },
        h("button", { class: "btn btn-ghost btn-small", onclick: () => { adding = !adding; importOpen = false; paint(); } }, iconEl("plus", 14), "Add"),
        h("button", { class: "btn btn-primary btn-small", onclick: () => { importOpen = !importOpen; adding = false; paint(); } }, iconEl("upload", 14), "Import from another AI")));

    fill(root,
      h("div", { class: "mem-head" },
        h("div", {},
          h("h2", {}, "What your TrustRoom remembers"),
          h("p", { class: "muted" }, "Plain sentences that help your TrustRoom understand you. Correct or delete anything; it stays inside the bank. "
            + "The numbers in your TrustRoom always come from your accounts, never from here."))),
      toolbar,
      adding ? addForm() : null,
      importOpen ? importPanel() : null,
      shown.length
        ? h("ul", { class: "mem-list" }, shown.map(row))
        : h("p", { class: "muted mem-empty" }, "No memories here yet."),
      data.deleted ? h("p", { class: "muted small mem-restore" }, `${data.deleted} memor${data.deleted > 1 ? "ies" : "y"} from your accounts removed. `,
        h("button", { class: "link", onclick: () => run(api.memories.restore(), "Restored") }, "Restore")) : null,
      h("p", { class: "muted small" }, opts.llm
        ? "The chat (Apertus) picks the memories that fit each question and shows which ones it used. Things you mention in the chat can be saved here with one click."
        : "When Apertus is connected, the chat uses these memories as background."));
  }

  function row(m) {
    const src = SOURCES[m.source] || { short: m.source };
    if (editing === m.id) {
      const ta = h("textarea", { rows: 2, maxlength: 500 });
      ta.value = m.text;
      setTimeout(() => ta.focus(), 0);
      return h("li", { class: "mem-item editing" },
        h("span", { class: `mem-src src-${m.source}` }, src.short), ta,
        h("div", { class: "mem-tools" },
          h("button", { class: "btn btn-primary btn-small", onclick: () => { editing = null; run(api.memories.edit(m.id, ta.value), "Saved"); } }, "Save"),
          h("button", { class: "btn btn-ghost btn-small", onclick: () => { editing = null; paint(); } }, "Cancel")));
    }
    return h("li", { class: "mem-item" },
      h("span", { class: `mem-src src-${m.source}`, title: src.label }, src.short),
      h("div", { class: "mem-text" }, m.text,
        h("div", { class: "mem-meta muted small" },
          m.topic ? h("span", {}, m.topic) : null,
          m.edited ? h("span", {}, " · edited by you") : null,
          m.origin ? h("span", {}, ` · from ${m.origin}`) : null,
          m.used ? h("span", { class: "mem-used", title: m.last_used ? `Last used ${m.last_used}` : "" }, ` · used in ${m.used} chat answer${m.used > 1 ? "s" : ""}`) : null,
          m.path ? [h("span", {}, " · "), h("button", { class: "link small", onclick: () => opts.nav(m.path) }, "show source")] : null)),
      h("div", { class: "mem-tools" },
        h("button", { class: "icon-btn small", title: "Edit", "aria-label": "Edit", html: icon("edit", 15), onclick: () => { editing = m.id; paint(); } }),
        h("button", { class: "icon-btn small", title: "Delete", "aria-label": "Delete", html: icon("close", 15), onclick: () => run(api.memories.remove(m.id), "Deleted") })));
  }

  function addForm() {
    const ta = h("textarea", { rows: 2, maxlength: 500, placeholder: "e.g. “I'd like to retire at 60” or “My partner pays half the rent”" });
    setTimeout(() => ta.focus(), 0);
    return h("div", { class: "mem-panel" },
      h("b", {}, "Something your TrustRoom should know"), ta,
      h("div", { class: "row-buttons" },
        h("button", { class: "btn btn-primary btn-small", onclick: () => { if (!ta.value.trim()) return; adding = false; run(api.memories.add(ta.value), "Saved"); } }, "Save"),
        h("button", { class: "btn btn-ghost btn-small", onclick: () => { adding = false; paint(); } }, "Cancel")));
  }

  function importPanel() {
    if (preview) {
      const chosen = preview.items.filter((i) => i.checked).length;
      return h("div", { class: "mem-panel" },
        h("b", {}, `${preview.items.length} memories found from ${preview.origin}`),
        h("p", { class: "muted small" }, "Only what you tick is kept. Memories that don't look related to money are unticked; tick them if you want."),
        h("label", { class: "mem-all" }, h("input", { type: "checkbox", checked: chosen === preview.items.length ? true : null,
          onchange: (e) => { preview.items.forEach((i) => { i.checked = e.target.checked; }); paint(); } }), " Select all"),
        h("ul", { class: "mem-preview" }, preview.items.map((i) => {
          const box = h("input", { type: "checkbox", checked: i.checked ? true : null });
          box.addEventListener("change", () => { i.checked = box.checked; paint(); });
          return h("li", {}, h("label", {}, box, h("span", {}, i.text), i.relevant ? null : h("span", { class: "muted small" }, " (not about money?)")));
        })),
        h("div", { class: "row-buttons" },
          h("button", { class: "btn btn-primary btn-small", disabled: chosen ? null : true, onclick: async () => {
            const r = await run(api.memories.import(preview.items.filter((i) => i.checked).map((i) => i.text), preview.origin));
            if (r) { toast(`${r.added} memories imported`); preview = null; importOpen = false; filter = "import"; paint(); }
          } }, `Import ${chosen}`),
          h("button", { class: "btn btn-ghost btn-small", onclick: () => { preview = null; paint(); } }, "Back")));
    }
    const ta = h("textarea", { rows: 5, placeholder: "Paste your memories here, one per line, or upload a file below." });
    let filename = "";
    const file = h("input", { type: "file", accept: ".txt,.md,.json,text/plain,application/json" });
    file.addEventListener("change", async () => {
      const f = file.files?.[0];
      if (!f) return;
      if (f.size > 500_000) { toast("That file is too big (max 500 KB)."); return; }
      filename = f.name;
      ta.value = await f.text();
    });
    return h("div", { class: "mem-panel" },
      h("b", {}, "Bring your memories from another AI assistant"),
      h("ol", { class: "muted small mem-howto" },
        h("li", {}, "In ChatGPT, Claude or Gemini, open the settings and find the saved memories."),
        h("li", {}, "Copy them, or export them as a file (.txt, .md or .json)."),
        h("li", {}, "Paste or upload them here. You'll see each memory and choose what to keep.")),
      ta, file,
      h("div", { class: "row-buttons" },
        h("button", { class: "btn btn-primary btn-small", onclick: async () => {
          if (!ta.value.trim()) { toast("Paste some memories or choose a file first."); return; }
          const r = await run(api.memories.preview(ta.value, filename));
          if (r) {
            if (!r.items.length) { toast("No memories found in that text."); return; }
            preview = { origin: r.origin, items: r.items.map((i) => ({ ...i, checked: i.relevant })) };
            paint();
          }
        } }, "Read memories"),
        h("button", { class: "btn btn-ghost btn-small", onclick: () => { importOpen = false; paint(); } }, "Cancel")),
      h("p", { class: "muted small" }, iconEl("shield", 12), " The text is read inside the bank and nothing is kept until you confirm."));
  }

  run(api.memories.list());
  return root;
}
