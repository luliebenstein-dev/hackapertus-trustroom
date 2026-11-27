// A small responsive SVG plot for the pieces: an actual line, an extrapolated (dashed) continuation, an
// optional band and zero line. Pure drawing: the values come from the caller, which reads the facts.
import { esc, short } from "../util.js";

/** Text anchor for an axis label: start at the left edge, end at the right edge, else centred. */
export const edge = (i, n) => (i === 0 ? "start" : i === n - 1 ? "end" : "middle");

export function trendPlot({ labels, actual, projected = [], band = null, zero = false, fmt = short, label = "", width = 600 }) {
  // width: the drawing's own width; smaller = bigger text when the card is narrow
  const W = width, H = Math.round(width * 0.36) + 30, L = 48, R = W - 10, T = 12, B = H - 26;
  const vals = [...actual, ...projected, ...(band ? band.flat() : [])].filter((v) => v !== null && v !== undefined);
  let lo = Math.min(...vals, zero ? 0 : Infinity), hi = Math.max(...vals);
  if (lo === hi) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
  const x = (i) => L + ((R - L) * i) / Math.max(labels.length - 1, 1);
  const y = (v) => B - ((v - lo) / (hi - lo)) * (B - T);
  const path = (arr) => arr.map((v, i) => (v === null || v === undefined ? null : [x(i), y(v)])).filter(Boolean)
    .map(([px, py], k) => `${k ? "L" : "M"}${px.toFixed(1)},${py.toFixed(1)}`).join("");
  const ticks = [lo + pad, (lo + hi) / 2, hi - pad];
  const every = Math.ceil(labels.length / Math.max(Math.floor(W / 90), 2));
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(label)}" style="display:block">`;
  ticks.forEach((t) => { svg += `<line x1="${L}" x2="${R}" y1="${y(t)}" y2="${y(t)}" stroke="#e6e8e8"/><text x="${L - 6}" y="${y(t) + 4}" text-anchor="end" font-size="11" fill="#5b6870">${esc(fmt(t))}</text>`; });
  if (zero && lo < 0 && hi > 0) svg += `<line x1="${L}" x2="${R}" y1="${y(0)}" y2="${y(0)}" stroke="#b3261e" stroke-dasharray="3 3"/>`;
  if (band) {
    const up = band.map((b, i) => (b ? [x(i), y(b[1])] : null)).filter(Boolean), dn = band.map((b, i) => (b ? [x(i), y(b[0])] : null)).filter(Boolean).reverse();
    if (up.length) svg += `<path d="M${[...up, ...dn].map(([a, c]) => `${a.toFixed(1)},${c.toFixed(1)}`).join("L")}Z" fill="#2e6b66" opacity="0.10"/>`;
  }
  svg += `<path d="${path(actual)}" fill="none" stroke="#2e6b66" stroke-width="2.4"/>`;
  if (projected.some((v) => v !== null && v !== undefined)) svg += `<path d="${path(projected)}" fill="none" stroke="#c98a1b" stroke-width="2.4" stroke-dasharray="6 4"/>`;
  const last = labels.length - 1;
  labels.forEach((l, i) => { if ((i % every === 0 && last - i >= every / 2) || i === last) svg += `<text x="${x(i)}" y="${H - 8}" text-anchor="${edge(i, labels.length)}" font-size="11" fill="#5b6870">${esc(l)}</text>`; });
  return svg + "</svg>";
}

// Shared bits for the bigger plots (advanced / expert pieces): a fixed 600-wide viewBox that scales.
export const PAL = { c1: "#2e6b66", c2: "#c98a1b", c3: "#c8dcda", c4: "#7fb3ae", c5: "#5c7c9c", red: "#b3261e", grid: "#e6e8e8", ink: "#12202a", muted: "#5b6870" };
export const svgOpen = (W, H, label) => `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(label)}" style="display:block">`;
export const txt = (x, y, s, { anchor = "middle", size = 11, fill = PAL.muted, weight = 400 } = {}) =>
  `<text x="${x}" y="${y}" text-anchor="${anchor}" font-size="${size}" font-weight="${weight}" fill="${fill}">${esc(s)}</text>`;
