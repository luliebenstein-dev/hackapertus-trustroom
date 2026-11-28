// Calls to our own backend. The customer's banking token identifies them; the backend asks the bank
// whose token it is, so the browser can't pick another customer's profile.

let token = null;
export const setToken = (t) => { token = t; };

async function call(method, path, body, { keepalive = false, signal } = {}) {
  const response = await fetch(path, {
    method, keepalive, signal,
    headers: { Authorization: `Bearer ${token}`, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    let message = `${response.status}`, errors = null;
    try {
      const detail = (await response.json()).detail;
      if (detail && typeof detail === "object") { message = detail.message || message; errors = detail.errors || null; }
      else message = detail || message;
    } catch { /* not JSON */ }
    const error = new Error(message);
    if (errors) error.errors = errors;
    throw error;
  }
  return response.json();
}

export const api = {
  room: (fresh = false) => call("GET", `api/room${fresh ? "?fresh=true" : ""}`),
  onboarding: (answers) => call("POST", "api/onboarding", answers),
  patch: (changes) => call("PATCH", "api/profile", changes),
  events: (events, opts) => call("POST", "api/events", { events }, opts),
  decide: (id, accept) => call("POST", `api/suggestions/${encodeURIComponent(id)}`, { accept }),
  reset: (scope) => call("POST", "api/profile/reset", { scope }),
  narrative: (calm = false) => call("GET", `api/narrative${calm ? "?calm=true" : ""}`),
  // extra: { web_query (the search words the customer allowed), last_widget, document_ids }
  chat: (messages, calm = false, extra = {}) => call("POST", "api/chat", { messages, calm, ...extra }),
  documents: {
    /** The file as it is (no form encoding), its name in a header: stored at the bank, read by the bank's OCR. */
    upload: async (file) => {
      const response = await fetch("api/documents", { method: "POST", body: file,
        headers: { Authorization: `Bearer ${token}`, "Content-Type": file.type || "application/octet-stream", "X-Filename": encodeURIComponent(file.name) } });
      if (!response.ok) {
        let message = `${response.status}`;
        try { message = (await response.json()).detail || message; } catch { /* not JSON */ }
        throw new Error(message);
      }
      return response.json();
    },
    list: () => call("GET", "api/documents"),
    remove: (id) => call("DELETE", `api/documents/${encodeURIComponent(id)}`),
  },
  exportProfile: () => call("GET", "api/profile/export"),
  deleteProfile: () => call("DELETE", "api/profile"),
  compose: (request, opts) => call("POST", "api/compose", request, opts),
  // Apertus builds the room from a survey (app/builder.py)
  builder: {
    questions: () => call("GET", "api/builder"),
    build: (answers) => call("POST", "api/builder", { answers }),
    skip: () => call("POST", "api/builder/skip"),
    restart: () => call("DELETE", "api/builder"),
  },
  transfers: {
    options: () => call("GET", "api/transfers/options"),
    prepare: (fields) => call("POST", "api/transfers/prepare", fields),
    confirm: (draftId, knowsRecipient) => call("POST", `api/transfers/${encodeURIComponent(draftId)}/confirm`, { knows_recipient: knowsRecipient }),
    undo: (paymentId) => call("DELETE", `api/transfers/${encodeURIComponent(paymentId)}`),
  },
  memories: {
    list: () => call("GET", "api/memories"),
    add: (text, source = "you") => call("POST", "api/memories", { text, source }),
    edit: (id, text) => call("PATCH", `api/memories/${encodeURIComponent(id)}`, { text }),
    remove: (id) => call("DELETE", `api/memories/${encodeURIComponent(id)}`),
    restore: () => call("POST", "api/memories/restore"),
    preview: (text, filename) => call("POST", "api/memories/import/preview", { text, filename }),
    import: (items, origin) => call("POST", "api/memories/import", { items, origin }),
  },
};
