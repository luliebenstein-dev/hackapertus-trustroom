// Learns from usage: how long each module is actually on screen, and what the customer opens,
// traces, pins or hides. Events are batched to our backend (inside the bank), never to third parties.

import { api } from "./api.js";

let queue = [];
let timer = null;
let onResult = () => {};
const visibleSince = new Map();
let observer = null;

export function initTracker(callback) {
  onResult = callback;
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") { closeViews(); flush(true); }
  });
  window.addEventListener("pagehide", () => { closeViews(); flush(true); });
}

export function track(kind, extra = {}) {
  queue.push({ kind, ...extra, at: Date.now() });
  clearTimeout(timer);
  timer = setTimeout(() => flush(), kind === "view" ? 8000 : 1200);
}

export async function flush(keepalive = false) {
  clearTimeout(timer);
  if (!queue.length) return;
  const batch = queue;
  queue = [];
  try {
    const result = await api.events(batch, { keepalive });
    if (!keepalive) onResult(result);
  } catch {
    /* usage learning is best effort */
  }
}

function closeViews() {
  for (const [id, since] of visibleSince) {
    const ms = Date.now() - since;
    if (ms > 1500) queue.push({ kind: "view", module: id, ms });
  }
  visibleSince.clear();
}

/** Watch module cards (elements with data-module) for time on screen. */
export function observe(cards) {
  observer?.disconnect();
  closeViews();
  observer = new IntersectionObserver((entries) => {
    for (const e of entries) {
      const id = e.target.dataset.module;
      if (e.isIntersecting && e.intersectionRatio >= 0.5) {
        if (!visibleSince.has(id)) visibleSince.set(id, Date.now());
      } else if (visibleSince.has(id)) {
        const ms = Date.now() - visibleSince.get(id);
        visibleSince.delete(id);
        if (ms > 1500) track("view", { module: id, ms });
      }
    }
  }, { threshold: [0, 0.5] });
  cards.forEach((c) => observer.observe(c));
}
