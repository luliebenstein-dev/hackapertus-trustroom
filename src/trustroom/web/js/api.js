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
    let message = `${response.status}`;
    try { message = (await response.json()).detail || message; } catch { /* not JSON */ }
    throw new Error(message);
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
  chat: (messages, calm = false) => call("POST", "api/chat", { messages, calm }),
  exportProfile: () => call("GET", "api/profile/export"),
  deleteProfile: () => call("DELETE", "api/profile"),
  compose: (request, opts) => call("POST", "api/compose", request, opts),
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
