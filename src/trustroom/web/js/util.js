// Small helpers: DOM building (text is always set as text, never as HTML), formatting, icons.

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v; // only for our own static markup (icons, charts)
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style" && typeof v === "object") {
      // CSS custom properties (--accent) only work via setProperty, not via assignment.
      for (const [prop, val] of Object.entries(v)) {
        if (prop.startsWith("--")) el.style.setProperty(prop, val);
        else el.style[prop] = val;
      }
    }
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

/** Like el.replaceChildren, but skips null/undefined/false (replaceChildren would print them as text). */
export function fill(el, ...children) {
  el.replaceChildren(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const nf = (d) => new Intl.NumberFormat("de-CH", { minimumFractionDigits: d, maximumFractionDigits: d });

/** CHF 1’234.50; whole francs when `round` or for large amounts. */
export function chf(n, { round = false, sign = false } = {}) {
  if (n === null || n === undefined || Number.isNaN(n)) return "–";
  const whole = round || Math.abs(n) >= 1000;
  const s = nf(whole ? 0 : 2).format(Math.abs(n));
  const prefix = n < 0 ? "−" : sign && n > 0 ? "+" : "";
  return `${prefix}CHF ${s}`;
}

export function short(n) {
  const a = Math.abs(n);
  const s = a >= 1e6 ? `${(a / 1e6).toFixed(a >= 1e7 ? 0 : 1)}M` : a >= 1e3 ? `${(a / 1e3).toFixed(a >= 1e4 ? 0 : 1)}k` : `${Math.round(a)}`;
  return (n < 0 ? "−" : "") + s;
}

export const pct = (x, d = 0) => (x === null || x === undefined ? "–" : `${(x * 100).toFixed(d)}%`);

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export function day(iso, { weekday = true, year = false } = {}) {
  const d = new Date(`${iso.slice(0, 10)}T12:00:00`);
  return `${weekday ? DAYS[d.getDay()] + " " : ""}${d.getDate()} ${MONTHS[d.getMonth()]}${year ? " " + d.getFullYear() : ""}`;
}

/** "2026-10" -> "Oct" (or "Oct 26" with year) */
export function month(ym, { year = false, long = false } = {}) {
  const m = Number(ym.slice(5, 7)) - 1;
  return `${(long ? MONTHS_LONG : MONTHS)[m]}${year ? " " + (long ? ym.slice(0, 4) : ym.slice(2, 4)) : ""}`;
}

export function daysUntil(iso, today) {
  return Math.round((new Date(`${iso}T12:00:00`) - new Date(`${today}T12:00:00`)) / 86400000);
}

export function relDay(iso, today) {
  const n = daysUntil(iso, today);
  if (n === 0) return "today";
  if (n === 1) return "tomorrow";
  if (n < 0) return `${-n} days ago`;
  return `in ${n} days`;
}

const path = (d) => `<path d="${d}"/>`;
const ICONS = {
  check: path("M5 12.5l4.2 4.2L19 7"),
  eye: path("M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z") + '<circle cx="12" cy="12" r="3"/>',
  alert: path("M12 3l10 18H2L12 3z") + path("M12 10v5") + path("M12 18h.01"),
  gear: '<circle cx="12" cy="12" r="3"/>' + path("M19.4 15a1.7 1.7 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.8-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.8.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.8 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.8.3H9a1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.8-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.8V9a1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z"),
  pin: path("M12 17v5") + path("M5 17h14l-2-4V4H7v9l-2 4z"),
  hide: path("M3 3l18 18") + path("M10.6 6.1A10 10 0 0112 6c6.4 0 10 6 10 6a17 17 0 01-3.2 3.9M6.6 6.6C3.7 8.4 2 12 2 12s3.6 6 10 6a9.7 9.7 0 005.4-1.6"),
  arrow: path("M5 12h14") + path("M13 6l6 6-6 6"),
  info: '<circle cx="12" cy="12" r="9"/>' + path("M12 11v5") + path("M12 8h.01"),
  heart: path("M12 20s-7-4.4-9-9a5 5 0 019-3 5 5 0 019 3c-2 4.6-9 9-9 9z"),
  sparkle: path("M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3z") + path("M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16z"),
  close: path("M6 6l12 12") + path("M18 6L6 18"),
  list: path("M8 6h13M8 12h13M8 18h13") + path("M3 6h.01M3 12h.01M3 18h.01"),
  chart: path("M3 3v18h18") + path("M7 15l4-4 3 3 5-6"),
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/>' + path("M3 10h18M8 3v4M16 3v4"),
  wallet: '<rect x="3" y="6" width="18" height="14" rx="2"/>' + path("M16 13h2M3 10h18"),
  shield: path("M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3z") + path("M9 12l2 2 4-4"),
  plus: path("M12 5v14M5 12h14"),
  doc: path("M7 3h7l5 5v13H7z") + path("M14 3v5h5"),
  clock: '<circle cx="12" cy="12" r="9"/>' + path("M12 7v5l3 2"),
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/>' + path("M8 11V8a4 4 0 018 0v3"),
  download: path("M12 4v12") + path("M7 11l5 5 5-5") + path("M4 20h16"),
  trash: path("M4 7h16M10 11v6M14 11v6") + path("M6 7l1 13h10l1-13M9 7V4h6v3"),
  edit: path("M4 20h4L19 9l-4-4L4 16v4z") + path("M13.5 6.5l4 4"),
  upload: path("M12 16V4") + path("M7 9l5-5 5 5") + path("M4 20h16"),
  memory: path("M9 3a3 3 0 00-3 3 3 3 0 00-2 5 3 3 0 002 5 3 3 0 003 3h1V3H9z") + path("M15 3a3 3 0 013 3 3 3 0 012 5 3 3 0 01-2 5 3 3 0 01-3 3h-1V3h1z"),
  search: '<circle cx="11" cy="11" r="7"/>' + path("M20 20l-3.6-3.6"),
  chat: path("M21 12a8 8 0 01-11.6 7.1L4 20l1.1-4.4A8 8 0 1121 12z"),
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  phone: path("M5 4h4l2 5-2.5 1.5a11 11 0 005 5L15 13l5 2v4a2 2 0 01-2 2A16 16 0 013 6a2 2 0 012-2"),
};

export function icon(name, size = 18) {
  return `<svg class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}

export const iconEl = (name, size, cls = "") => h("span", { class: `ic ${cls}`, html: icon(name, size) });

let toastTimer;
export function toast(text) {
  let el = document.getElementById("toast");
  if (!el) {
    el = h("div", { id: "toast", role: "status" });
    document.body.append(el);
  }
  el.textContent = text;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 3200);
}
