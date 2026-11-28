// "Your documents": what the customer uploaded in the chat, where it is kept, and a delete button for each.
// Deleting removes it from the TrustRoom and from the bank's document storage (DELETE /api/documents/{id}).

import { api } from "./api.js";
import { fill, h, iconEl, toast } from "./util.js";

export function renderDocuments() {
  const box = h("section", { class: "docs-panel" });
  let items = null;
  const load = async () => {
    try { items = (await api.documents.list()).items; } catch { items = []; }
    paint();
  };
  const remove = async (d) => {
    if (!confirm(`Delete “${d.name}”? It is removed from your TrustRoom and from the bank's document storage.`)) return;
    try {
      await api.documents.remove(d.id);
      items = items.filter((x) => x.id !== d.id);
      toast("Document deleted");
    } catch (error) {
      toast(`That didn't work: ${error.message}`);
    }
    paint();
  };
  function paint() {
    fill(box,
      h("div", { class: "docs-head" },
        h("h3", {}, iconEl("doc", 16), " Your documents"),
        h("p", { class: "muted small" }, "Uploaded in the chat. Kept in your bank's document storage and read by the bank's own text recognition; nothing leaves the bank.")),
      items === null ? h("p", { class: "muted small" }, "Loading…")
        : !items.length ? h("p", { class: "muted small docs-empty" }, "None yet. Upload a payslip, an offer or a contract with the paper clip in the chat.")
        : h("ul", { class: "docs-list" }, items.map((d) => h("li", {},
            iconEl("doc", 15),
            h("div", { class: "docs-name" }, h("b", {}, d.name), h("span", { class: "muted small" },
              `${d.kind_label}${d.title ? ` · ${d.title}` : ""} · ${new Date(d.uploaded * 1000).toLocaleDateString("de-CH")}`)),
            h("button", { class: "btn btn-ghost btn-small", type: "button", onclick: () => remove(d) }, iconEl("trash", 14), "Delete")))));
  }
  paint();
  load();
  return box;
}
