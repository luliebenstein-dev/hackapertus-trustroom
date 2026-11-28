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
const circle = (cx, cy, r) => `<circle cx="${cx}" cy="${cy}" r="${r}"/>`;
// One drawn set: 24px grid, 1.7 stroke, round joins. Same corner radii and optical weight everywhere.
const ICONS = {
  check: path("M5 12.5l4.2 4.2L19 7.2"),
  eye: path("M2.5 12s3.5-6.5 9.5-6.5S21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z") + circle(12, 12, 2.8),
  alert: path("M10.3 4.3a2 2 0 013.4 0l7.5 13a2 2 0 01-1.7 3H4.5a2 2 0 01-1.7-3z") + path("M12 9.5v4") + path("M12 16.8h.01"),
  gear: path("M4 7h9M17 7h3M4 17h3M11 17h9") + circle(15, 7, 2.2) + circle(9, 17, 2.2),
  pin: path("M12 16.5V21") + path("M8 3.5h8l-1 6 3 3.5v1.5H6V13l3-3.5z"),
  hide: path("M3.5 3.5l17 17") + path("M10.4 5.6A9.6 9.6 0 0112 5.5c6 0 9.5 6.5 9.5 6.5a16 16 0 01-2.9 3.6M6.7 6.8C4 8.5 2.5 12 2.5 12s3.5 6.5 9.5 6.5a9 9 0 004.6-1.2") + path("M9.9 9.9a3 3 0 004.2 4.2"),
  arrow: path("M5 12h14") + path("M13.5 6.5L19 12l-5.5 5.5"),
  info: circle(12, 12, 9) + path("M12 11v5.5") + path("M12 7.8h.01"),
  heart: path("M12 20s-7.2-4.4-8.9-9A4.8 4.8 0 0112 7.3 4.8 4.8 0 0120.9 11C19.2 15.6 12 20 12 20z"),
  sparkle: path("M9.5 18h5M10.5 21h3") + path("M12 3a6 6 0 00-3.6 10.8c.7.6 1.1 1.4 1.1 2.2h5c0-.8.4-1.6 1.1-2.2A6 6 0 0012 3z"),
  close: path("M6.5 6.5l11 11") + path("M17.5 6.5l-11 11"),
  list: path("M9 6.5h11M9 12h11M9 17.5h11") + path("M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01"),
  chart: path("M4 4v16h16") + path("M7.5 15l3.5-4 3 2.5 5-6"),
  calendar: '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/>' + path("M3.5 10h17M8 3v4M16 3v4"),
  wallet: '<rect x="3" y="6" width="18" height="14" rx="2.5"/>' + path("M3 10.5h18") + path("M16 15h1.5"),
  shield: path("M12 3l7.5 2.8V12c0 4.6-3.2 7.7-7.5 9-4.3-1.3-7.5-4.4-7.5-9V5.8z") + path("M9 12.2l2 2 4-4.2"),
  plus: path("M12 5v14M5 12h14"),
  doc: path("M7 3h7l5 5v11.5a1.5 1.5 0 01-1.5 1.5h-10A1.5 1.5 0 016 19.5v-15A1.5 1.5 0 017.5 3z") + path("M14 3v5h5"),
  clock: circle(12, 12, 9) + path("M12 7.5V12l3 2"),
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/>' + path("M8.5 10.5V8a3.5 3.5 0 017 0v2.5"),
  download: path("M12 4v11") + path("M7.5 10.5L12 15l4.5-4.5") + path("M4.5 19.5h15"),
  trash: path("M4.5 7h15M10 11v6M14 11v6") + path("M6.5 7l.9 12a1.5 1.5 0 001.5 1.4h6.2a1.5 1.5 0 001.5-1.4l.9-12M9.5 7V4.5h5V7"),
  edit: path("M4 20h4L18.5 9.5a2.1 2.1 0 00-3-3L5 17v3z") + path("M13.5 8.5l3 3"),
  upload: path("M12 15.5V4.5") + path("M7.5 9L12 4.5 16.5 9") + path("M4.5 19.5h15"),
  memory: '<rect x="5" y="3" width="14" height="18" rx="2.5"/>' + path("M9 3v18") + path("M12.5 8h3M12.5 12h3"),
  search: circle(11, 11, 6.5) + path("M20 20l-4.2-4.2"),
  chat: path("M20 11.5a7.5 7.5 0 01-10.8 6.7L4 19.5l1.4-4.6A7.5 7.5 0 1120 11.5z"),
  grid: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.8"/>',
  phone: path("M5.5 4h3.2l1.8 4.6-2.3 1.4a10.5 10.5 0 005.3 5.3l1.4-2.3 4.6 1.8v3.2a2 2 0 01-2 2A15.5 15.5 0 013.5 6a2 2 0 012-2z"),
  home: path("M4 10.5L12 4l8 6.5V19a1.5 1.5 0 01-1.5 1.5H15v-5.5H9v5.5H5.5A1.5 1.5 0 014 19z"),
  receipt: path("M6 3.5h12v17l-3-1.8-3 1.8-3-1.8-3 1.8z") + path("M9.5 8h5M9.5 11.5h5M9.5 15h3"),
  trend: path("M3.5 17l5.5-5.5 4 4 7.5-7.5") + path("M15 8h5.5v5.5"),
  send: path("M20.5 3.5L10 14") + path("M20.5 3.5L14 20.5l-4-6.5-6.5-4z"),
  user: circle(12, 8, 3.8) + path("M4.5 20.5c.8-3.7 3.9-6 7.5-6s6.7 2.3 7.5 6"),
  clip: path("M20 11.3l-8.1 8.1a5 5 0 01-7.1-7.1l8.5-8.5a3.3 3.3 0 014.7 4.7l-8.4 8.4a1.7 1.7 0 01-2.4-2.4l7.7-7.7"),
  house: path("M3.5 11L12 4l8.5 7") + path("M5.5 9.5V20h13V9.5") + path("M10 20v-5.5h4V20"),
  gauge: path("M4.2 16.5a8.5 8.5 0 1115.6 0") + path("M12 15l3.6-4.6") + circle(12, 15.2, 1.3) + path("M7 19.5h10"),
  flow: path("M7.5 4v14") + path("M4 14.5L7.5 18l3.5-3.5") + path("M16.5 20V6") + path("M13 9.5L16.5 6 20 9.5"),
  pie: path("M12 3.5a8.5 8.5 0 108.5 8.5H12z") + path("M15 3.8a8.6 8.6 0 015.2 5.2H15z"),
  sun: circle(12, 12, 4) + path("M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"),
};

export function icon(name, size = 18) {
  return `<svg class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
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
