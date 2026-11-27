// Motion: the page morphs from one state to the next instead of jumping.
//
// - transition(update): runs update() inside a View Transition where the browser supports it. Elements that
//   carry the same data-vt name before and after (header, the tab underline, a card, the goal) move and resize
//   into their new place; new cards rise in, old ones fade out. Browsers without it simply update.
// - animateIn(): marks the next drawing as "new" for a moment, so bars and charts grow in once (not on every
//   small refresh, and not when a chart is redrawn on resize).
// - countUp(root): the big amounts count up on the first visit.
// Everything respects "reduce motion" in the system settings.

const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
let running = null;

export function transition(update) {
  if (!document.startViewTransition || reduced() || document.hidden) {
    update();
    return;
  }
  running?.skipTransition?.();
  running = document.startViewTransition(() => {
    update();
    nameMorphs(document);
  });
  running.ready.catch(() => {});  // a skipped morph is fine: the page has already updated
  running.finished.catch(() => {}).finally(() => { running = null; });
}

/** Gives each element with data-vt its view-transition-name, once per name (a duplicate would cancel the morph). */
export function nameMorphs(root) {
  const used = new Set();
  for (const el of root.querySelectorAll("[data-vt]")) {
    const name = el.dataset.vt.replace(/[^a-zA-Z0-9_-]/g, "-");
    if (used.has(name)) { el.style.viewTransitionName = ""; continue; }
    used.add(name);
    el.style.viewTransitionName = name;
  }
}

let animTimer;
export function animateIn() {
  if (reduced()) return;
  document.body.classList.add("animate-in");
  clearTimeout(animTimer);
  animTimer = setTimeout(() => document.body.classList.remove("animate-in"), 1600);
}

const NUMBER = /^([^\d]*?)(\d{1,3}(?:[’']\d{3})+|\d+)([.,]\d+)?(.*)$/s;

/** Counts the first number in each element's first text node up from zero (amounts keep their format). */
export function countUp(root, selector = ".gh-amount, .sp-money, .kpi-value, .dream-amount, .az-stat-value") {
  if (reduced()) return;
  for (const el of root.querySelectorAll(selector)) {
    const node = [...el.childNodes].find((n) => n.nodeType === Node.TEXT_NODE && /\d/.test(n.textContent));
    const m = node && node.textContent.match(NUMBER);
    if (!m) continue;
    const [, before, whole, frac = "", after] = m;
    const sep = whole.includes("’") ? "’" : whole.includes("'") ? "'" : "";
    const decimals = frac ? frac.length - 1 : 0;
    const target = Number(whole.replace(/[’']/g, "") + (frac ? "." + frac.slice(1) : ""));
    if (!Number.isFinite(target) || target === 0) continue;
    const format = (v) => {
      const [i, f] = v.toFixed(decimals).split(".");
      const grouped = sep ? i.replace(/\B(?=(\d{3})+(?!\d))/g, sep) : i;
      return `${before}${grouped}${f ? frac[0] + f : ""}${after}`;
    };
    const t0 = performance.now(), dur = 900;
    const step = (now) => {
      const p = Math.min((now - t0) / dur, 1);
      node.textContent = format(target * (1 - (1 - p) ** 3));
      if (p < 1 && node.isConnected) requestAnimationFrame(step);
    };
    node.textContent = format(0);
    requestAnimationFrame(step);
  }
}
