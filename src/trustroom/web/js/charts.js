// Dependency-free SVG charts. Each chart is drawn at the real pixel width of its box and redrawn on
// resize, so text stays readable in the narrow side panel as well as on the full page.
// Hover: any element with data-tip shows a tooltip. Click: elements with data-i call onClick(index, series).

import { esc, h, short } from "./util.js";

// Earthy and calm, tuned together: evergreen, ochre, slate, sage, clay, moss, heather, sand, stone.
export const PALETTE = ["#1F5C55", "#D19A3F", "#4E6A85", "#8DB4A5", "#C0704F", "#7F9A5C", "#8C6C88", "#BFA889", "#A6ABAE"];
export const IN_OUT = { in: "#1F5C55", out: "#D9A85C" };
export const CLASS_COLORS = { "Cash & savings": "#1F5C55", "Pillar 3a": "#8DB4A5", Investments: "#D19A3F", Mortgage: "#C0704F" };
let uid = 0;

/** A box that renders `draw(width)` → SVG string, and redraws when its width changes. */
export function chartBox(draw, { height = 220, onClick } = {}) {
  const box = h("div", { class: "chart", style: { height: `${height}px` } });
  let last = 0;
  const render = () => {
    const w = Math.floor(box.clientWidth);
    if (!w || w === last) return;
    // Grow in on the first drawing after the page or tab changed; a resize redraws without animation.
    if (!last && document.body.classList.contains("animate-in")) {
      box.classList.add("grow");
      setTimeout(() => box.classList.remove("grow"), 1400);
    }
    last = w;
    box.innerHTML = draw(w, height);
  };
  new ResizeObserver(render).observe(box);
  if (onClick) {
    box.addEventListener("click", (e) => {
      const t = e.target.closest("[data-i]");
      if (t) onClick(Number(t.dataset.i), t.dataset.s ?? null);
    });
  }
  return box;
}

export function niceMax(v) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  return [1, 2, 2.5, 5, 10].map((m) => m * p).find((m) => m >= v);
}

/** Round axis limits and a round step (1, 2, 2.5 or 5 × a power of ten) that always passes through zero. */
export function niceScale(lo, hi, count = 4) {
  if (hi <= lo) hi = lo + 1;
  const raw = (hi - lo) / count, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((m) => m >= raw - 1e-9);
  return { lo: Math.floor(lo / step + 1e-9) * step, hi: Math.ceil(hi / step - 1e-9) * step, step };
}

export function axis(min, max, top, bottom, left, right, fmt, step) {
  const ticks = step ? Math.round((max - min) / step) : 4;
  let out = "";
  for (let i = 0; i <= ticks; i++) {
    const v = Math.abs(min + ((max - min) * i) / ticks) < 1e-9 ? 0 : min + ((max - min) * i) / ticks;
    const y = bottom - ((bottom - top) * i) / ticks;
    out += `<line x1="${left}" x2="${right}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" class="gl${v === 0 ? " zero" : ""}"/>`;
    out += `<text x="${left - 6}" y="${y + 4}" class="tick" text-anchor="end">${esc(fmt(v))}</text>`;
  }
  return out;
}

export function xLabels(labels, x, bottom, w, every) {
  return labels
    .map((l, i) => (i % every === 0 ? `<text x="${x(i)}" y="${bottom + 16}" class="tick" text-anchor="middle">${esc(l)}</text>` : ""))
    .join("");
}

/** A bar with rounded top corners (radius r) and a square base on the axis. */
export function barPath(x, y, w, hgt, r) {
  if (hgt <= 0) return "";
  r = Math.min(r, hgt);
  return `M${x.toFixed(1)},${(y + hgt).toFixed(1)}V${(y + r).toFixed(1)}Q${x.toFixed(1)},${y.toFixed(1)} ${(x + r).toFixed(1)},${y.toFixed(1)}`
    + `H${(x + w - r).toFixed(1)}Q${(x + w).toFixed(1)},${y.toFixed(1)} ${(x + w).toFixed(1)},${(y + r).toFixed(1)}V${(y + hgt).toFixed(1)}Z`;
}

/** A smooth line through the points that never overshoots them (monotone cubic, Fritsch–Carlson). */
export function smooth(pts, move = true) {
  const n = pts.length;
  if (n < 3) return pts.map(([x, y], i) => `${i || !move ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join("");
  const d = [], m = [];
  for (let i = 0; i < n - 1; i++) d.push((pts[i + 1][1] - pts[i][1]) / (pts[i + 1][0] - pts[i][0] || 1));
  m[0] = d[0]; m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
  for (let i = 0; i < n - 1; i++) {
    if (d[i] === 0) { m[i] = 0; m[i + 1] = 0; continue; }
    const a = m[i] / d[i], b = m[i + 1] / d[i], t = a * a + b * b;
    if (t > 9) { const k = 3 / Math.sqrt(t); m[i] = k * a * d[i]; m[i + 1] = k * b * d[i]; }
  }
  let out = `${move ? "M" : "L"}${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < n - 1; i++) {
    const [x0, y0] = pts[i], [x1, y1] = pts[i + 1], dx = (x1 - x0) / 3;
    out += `C${(x0 + dx).toFixed(1)},${(y0 + m[i] * dx).toFixed(1)} ${(x1 - dx).toFixed(1)},${(y1 - m[i + 1] * dx).toFixed(1)} ${x1.toFixed(1)},${y1.toFixed(1)}`;
  }
  return out;
}

/** Grouped or stacked bars. series: [{name, values, color}] */
export function barChart({ labels, series, stacked = false, height = 220, fmt = short, tipFmt, onClick, highlightLast = false }) {
  return chartBox(
    (W, H) => {
      const left = 46, right = W - 8, top = 10, bottom = H - 24;
      const totals = labels.map((_, i) => series.reduce((s, se) => s + Math.max(se.values[i] || 0, 0), 0));
      const max = niceMax(stacked ? Math.max(...totals) : Math.max(...series.flatMap((s) => s.values)));
      const band = (right - left) / labels.length;
      const groupW = Math.min(band * 0.62, stacked ? 34 : 22 * series.length + 3 * (series.length - 1));
      const gap = stacked ? 0 : Math.min(3, groupW * 0.06);
      const barW = stacked ? groupW : (groupW - gap * (series.length - 1)) / series.length;
      const y = (v) => bottom - (v / max) * (bottom - top);
      let bars = "";
      labels.forEach((label, i) => {
        let acc = 0;
        series.forEach((s, si) => {
          const v = Math.max(s.values[i] || 0, 0);
          const x0 = left + band * i + (band - groupW) / 2 + (stacked ? 0 : si * (barW + gap));
          const y0 = stacked ? y(acc + v) : y(v);
          const hgt = stacked ? y(acc) - y(acc + v) : bottom - y(v);
          acc += v;
          const tip = `${label} · ${s.name}: ${(tipFmt || fmt)(s.values[i] || 0)}`;
          const dim = highlightLast && i !== labels.length - 1 ? ' opacity="0.55"' : "";
          const top = !stacked || si === series.length - 1;  // only the top of a stack is rounded
          bars += `<path d="${barPath(x0, y0, barW, Math.max(hgt, 0), top ? Math.min(4, barW / 2) : 0)}" fill="${s.color}"${dim} data-tip="${esc(tip)}" data-i="${i}" data-s="${esc(s.name)}" class="bar${onClick ? " clickable" : ""}" style="--d:${i * 28 + si * 40}ms"/>`;
        });
      });
      const every = Math.ceil(labels.length / Math.max(Math.floor((right - left) / 44), 1));
      return `<svg width="${W}" height="${H}" class="bars">${axis(0, max, top, bottom, left, right, fmt)}<g class="bar-set">${bars}</g>${xLabels(labels, (i) => left + band * i + band / 2, bottom, W, every)}</svg>`;
    },
    { height, onClick },
  );
}

/** Lines, optionally as stacked areas. series: [{name, values, color, dashed, area}] */
export function lineChart({ labels, series, stacked = false, height = 220, fmt = short, tipFmt, minZero = true }) {
  return chartBox(
    (W, H) => {
      const left = 50, right = W - 10, top = 10, bottom = H - 24;
      const stackedVals = [];
      if (stacked) {
        const acc = labels.map(() => 0);
        series.forEach((s) => {
          stackedVals.push(s.values.map((v, i) => (acc[i] += v || 0)));
        });
      }
      const all = stacked ? stackedVals.flat() : series.flatMap((s) => s.values);
      const rawMin = Math.min(...all), rawMax = Math.max(...all);
      const { lo: min, hi: max, step } = niceScale(minZero ? Math.min(0, rawMin) : rawMin - (rawMax - rawMin) * 0.08, rawMax);
      const x = (i) => left + ((right - left) * i) / Math.max(labels.length - 1, 1);
      const y = (v) => bottom - ((v - min) / (max - min)) * (bottom - top);
      const id = `lc${++uid}`;
      let defs = "", areas = "", lines = "";
      series.forEach((s, si) => {
        const vals = stacked ? stackedVals[si] : s.values;
        const pts = vals.map((v, i) => [x(i), y(v)]);
        const line = smooth(pts);
        if (stacked || s.area) {
          const base = stacked && si > 0 ? stackedVals[si - 1] : labels.map(() => Math.max(min, 0));
          const back = smooth(base.map((v, i) => [x(i), y(v)]).reverse(), false);
          const g = `${id}g${si}`;
          defs += `<linearGradient id="${g}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${s.color}" stop-opacity="${stacked ? 0.92 : 0.26}"/>`
            + `<stop offset="1" stop-color="${s.color}" stop-opacity="${stacked ? 0.78 : 0.02}"/></linearGradient>`;
          areas += `<path d="${line}${back}Z" fill="url(#${g})"/>`;
          if (stacked) lines += `<path d="${line}" fill="none" stroke="#fff" stroke-opacity="0.7" stroke-width="1.2"/>`;
        }
        if (!stacked) lines += `<path d="${line}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linecap="round" ${s.dashed ? 'stroke-dasharray="4 4"' : ""}/>`;
      });
      const last = labels.length - 1;
      const dots = stacked ? "" : series.filter((s) => !s.dashed).map((s) =>
        `<circle cx="${x(last).toFixed(1)}" cy="${y(s.values[last] || 0).toFixed(1)}" r="3.5" fill="#fff" stroke="${s.color}" stroke-width="2" class="end-dot"/>`).join("");
      const paths = `<defs>${defs}</defs><g class="reveal">${areas}${lines}${dots}</g>`;
      // Hover columns with a tooltip listing every series at that point.
      const colW = (right - left) / Math.max(labels.length - 1, 1);
      const hovers = labels
        .map((l, i) => {
          const tip = `${l}\n` + series.map((s) => `${s.name}: ${(tipFmt || fmt)(s.values[i] || 0)}`).join("\n");
          return `<rect x="${x(i) - colW / 2}" y="${top}" width="${colW}" height="${bottom - top}" fill="transparent" data-tip="${esc(tip)}" class="hover-col"/>`;
        })
        .join("");
      const every = Math.ceil(labels.length / Math.max(Math.floor((right - left) / 52), 1));
      return `<svg width="${W}" height="${H}" class="lines">${axis(min, max, top, bottom, left, right, fmt, step)}${paths}${hovers}${xLabels(labels, x, bottom, W, every)}</svg>`;
    },
    { height },
  );
}

export function sparkline(values, { color = "#1F5C55", height = 44 } = {}) {
  return chartBox(
    (W, H) => {
      const min = Math.min(...values), max = Math.max(...values);
      const x = (i) => 2 + ((W - 4) * i) / Math.max(values.length - 1, 1);
      const y = (v) => H - 4 - ((v - min) / (max - min || 1)) * (H - 8);
      const d = smooth(values.map((v, i) => [x(i), y(v)]));
      const g = `sp${++uid}`;
      return `<svg width="${W}" height="${H}"><defs><linearGradient id="${g}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity="0.22"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>`
        + `<g class="reveal"><path d="${d}L${x(values.length - 1)},${H}L2,${H}Z" fill="url(#${g})"/><path d="${d}" fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round"/></g></svg>`;
    },
    { height },
  );
}

/** Donut with a legend next to (or below) it. items: [{label, value, color}] */
export function donut({ items, size = 150, fmt = short, center, onClick }) {
  const total = items.reduce((s, i) => s + i.value, 0) || 1;
  const r = size / 2 - 4, ir = r * 0.62, c = size / 2;
  let a0 = -Math.PI / 2;
  const arcs = items
    .map((it, i) => {
      const a1 = a0 + (it.value / total) * Math.PI * 2;
      const large = a1 - a0 > Math.PI ? 1 : 0;
      const p = (a, rad) => `${(c + rad * Math.cos(a)).toFixed(2)},${(c + rad * Math.sin(a)).toFixed(2)}`;
      const d = items.length === 1
        ? `M${c - r},${c}a${r},${r} 0 1,0 ${2 * r},0a${r},${r} 0 1,0 ${-2 * r},0M${c - ir},${c}a${ir},${ir} 0 1,1 ${2 * ir},0a${ir},${ir} 0 1,1 ${-2 * ir},0`
        : `M${p(a0, r)}A${r},${r} 0 ${large} 1 ${p(a1, r)}L${p(a1, ir)}A${ir},${ir} 0 ${large} 0 ${p(a0, ir)}Z`;
      a0 = a1;
      return `<path d="${d}" fill="${it.color}" fill-rule="evenodd" stroke="#fff" stroke-width="2" stroke-linejoin="round" class="seg" style="--d:${i * 70}ms" data-tip="${esc(`${it.label}: ${fmt(it.value)} (${((it.value / total) * 100).toFixed(1)}%)`)}" data-i="${i}" class="${onClick ? "clickable" : ""}"/>`;
    })
    .join("");
  const centerText = center ? `<text x="${c}" y="${c + 5}" text-anchor="middle" class="donut-center">${esc(center)}</text>` : "";
  const svg = h("div", { class: `donut-svg${document.body.classList.contains("animate-in") ? " grow" : ""}`, html: `<svg width="${size}" height="${size}">${arcs}${centerText}</svg>` });
  if (onClick) svg.addEventListener("click", (e) => { const t = e.target.closest("[data-i]"); if (t) onClick(Number(t.dataset.i)); });
  const legend = h(
    "ul",
    { class: "legend" },
    items.map((it, i) =>
      h("li", { class: onClick ? "clickable" : "", onclick: onClick ? () => onClick(i) : null },
        h("span", { class: "swatch", style: { background: it.color } }),
        h("span", { class: "legend-label" }, it.label),
        h("span", { class: "legend-value" }, `${((it.value / total) * 100).toFixed(0)}%`),
      ),
    ),
  );
  return h("div", { class: "donut" }, svg, legend);
}

/** Horizontal bars in HTML (readable at any width). items: [{label, value, sub, color, marker, onClick}] */
export function hbars(items, { fmt = short, max } = {}) {
  const top = max ?? Math.max(...items.map((i) => Math.max(i.value, i.marker || 0)), 1);
  return h(
    "div",
    { class: "hbars" },
    items.map((it) =>
      h(
        it.onClick ? "button" : "div",
        { class: `hbar${it.onClick ? " clickable" : ""}`, onclick: it.onClick || null, type: it.onClick ? "button" : null },
        h("div", { class: "hbar-head" }, h("span", { class: "hbar-label" }, it.label), h("span", { class: "hbar-value" }, fmt(it.value))),
        h("div", { class: "hbar-track" },
          h("div", { class: "hbar-fill", style: { width: `${(Math.max(it.value, 0) / top) * 100}%`, background: it.color || PALETTE[0], "--d": `${items.indexOf(it) * 60}ms` } }),
          it.marker ? h("div", { class: "hbar-marker", style: { left: `${(it.marker / top) * 100}%` }, title: it.markerLabel || "" }) : null,
        ),
        it.sub ? h("div", { class: "hbar-sub" }, it.sub) : null,
      ),
    ),
  );
}

// One tooltip for the whole page.
export function installTooltip() {
  const tip = h("div", { id: "tip", role: "tooltip" });
  document.body.append(tip);
  document.addEventListener("mousemove", (e) => {
    const t = e.target.closest?.("[data-tip]");
    if (!t) { tip.classList.remove("show"); return; }
    tip.textContent = t.dataset.tip;
    tip.classList.add("show");
    const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
    const y = e.clientY + 16 + tip.offsetHeight > window.innerHeight ? e.clientY - tip.offsetHeight - 10 : e.clientY + 16;
    tip.style.transform = `translate(${x}px, ${y}px)`;
  });
}
