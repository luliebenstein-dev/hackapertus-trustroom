// Dependency-free SVG charts. Each chart is drawn at the real pixel width of its box and redrawn on
// resize, so text stays readable in the narrow side panel as well as on the full page.
// Hover: any element with data-tip shows a tooltip. Click: elements with data-i call onClick(index, series).

import { esc, h, short } from "./util.js";

export const PALETTE = ["#2E6B66", "#E0A458", "#5C7C9C", "#7FB3AE", "#B5838D", "#8AA05B", "#C46B4B", "#6D5C8F", "#A3A3A3"];
export const CLASS_COLORS = { "Cash & savings": "#2E6B66", "Pillar 3a": "#7FB3AE", Investments: "#E0A458", Mortgage: "#B5838D" };

/** A box that renders `draw(width)` → SVG string, and redraws when its width changes. */
export function chartBox(draw, { height = 220, onClick } = {}) {
  const box = h("div", { class: "chart", style: { height: `${height}px` } });
  let last = 0;
  const render = () => {
    const w = Math.floor(box.clientWidth);
    if (!w || w === last) return;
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

function niceMax(v) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  return [1, 2, 2.5, 5, 10].map((m) => m * p).find((m) => m >= v);
}

function axis(min, max, top, bottom, left, right, fmt) {
  const ticks = 4;
  let out = "";
  for (let i = 0; i <= ticks; i++) {
    const v = min + ((max - min) * i) / ticks;
    const y = bottom - ((bottom - top) * i) / ticks;
    out += `<line x1="${left}" x2="${right}" y1="${y}" y2="${y}" class="gl${v === 0 ? " zero" : ""}"/>`;
    out += `<text x="${left - 6}" y="${y + 4}" class="tick" text-anchor="end">${esc(fmt(v))}</text>`;
  }
  return out;
}

function xLabels(labels, x, bottom, w, every) {
  return labels
    .map((l, i) => (i % every === 0 ? `<text x="${x(i)}" y="${bottom + 16}" class="tick" text-anchor="middle">${esc(l)}</text>` : ""))
    .join("");
}

/** Grouped or stacked bars. series: [{name, values, color}] */
export function barChart({ labels, series, stacked = false, height = 220, fmt = short, tipFmt, onClick, highlightLast = false }) {
  return chartBox(
    (W, H) => {
      const left = 46, right = W - 8, top = 10, bottom = H - 24;
      const totals = labels.map((_, i) => series.reduce((s, se) => s + Math.max(se.values[i] || 0, 0), 0));
      const max = niceMax(stacked ? Math.max(...totals) : Math.max(...series.flatMap((s) => s.values)));
      const band = (right - left) / labels.length;
      const groupW = band * 0.72;
      const barW = stacked ? groupW : groupW / series.length;
      const y = (v) => bottom - (v / max) * (bottom - top);
      let bars = "";
      labels.forEach((label, i) => {
        let acc = 0;
        series.forEach((s, si) => {
          const v = Math.max(s.values[i] || 0, 0);
          const x0 = left + band * i + (band - groupW) / 2 + (stacked ? 0 : si * barW);
          const y0 = stacked ? y(acc + v) : y(v);
          const hgt = stacked ? y(acc) - y(acc + v) : bottom - y(v);
          acc += v;
          const tip = `${label} · ${s.name}: ${(tipFmt || fmt)(s.values[i] || 0)}`;
          const dim = highlightLast && i !== labels.length - 1 ? ' opacity="0.55"' : "";
          bars += `<rect x="${x0 + 0.5}" y="${y0}" width="${Math.max(barW - 1.5, 1)}" height="${Math.max(hgt, 0)}" rx="2" fill="${s.color}"${dim} data-tip="${esc(tip)}" data-i="${i}" data-s="${esc(s.name)}" class="${onClick ? "clickable" : ""}"/>`;
        });
      });
      const every = Math.ceil(labels.length / Math.max(Math.floor((right - left) / 44), 1));
      return `<svg width="${W}" height="${H}">${axis(0, max, top, bottom, left, right, fmt)}${bars}${xLabels(labels, (i) => left + band * i + band / 2, bottom, W, every)}</svg>`;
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
      const min = minZero ? Math.min(0, rawMin) : rawMin - (rawMax - rawMin) * 0.1;
      const max = niceMax(rawMax);
      const x = (i) => left + ((right - left) * i) / Math.max(labels.length - 1, 1);
      const y = (v) => bottom - ((v - min) / (max - min)) * (bottom - top);
      let paths = "";
      series.forEach((s, si) => {
        const vals = stacked ? stackedVals[si] : s.values;
        const line = vals.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
        if (stacked || s.area) {
          const base = stacked && si > 0 ? stackedVals[si - 1] : labels.map(() => Math.max(min, 0));
          const back = base.map((v, i) => `L${x(base.length - 1 - i).toFixed(1)},${y(base[base.length - 1 - i]).toFixed(1)}`).join("");
          paths += `<path d="${line}${back}Z" fill="${s.color}" opacity="${stacked ? 0.85 : 0.15}"/>`;
        }
        if (!stacked) paths += `<path d="${line}" fill="none" stroke="${s.color}" stroke-width="2.2" ${s.dashed ? 'stroke-dasharray="5 4"' : ""}/>`;
      });
      // Hover columns with a tooltip listing every series at that point.
      const colW = (right - left) / Math.max(labels.length - 1, 1);
      const hovers = labels
        .map((l, i) => {
          const tip = `${l}\n` + series.map((s) => `${s.name}: ${(tipFmt || fmt)(s.values[i] || 0)}`).join("\n");
          return `<rect x="${x(i) - colW / 2}" y="${top}" width="${colW}" height="${bottom - top}" fill="transparent" data-tip="${esc(tip)}" class="hover-col"/>`;
        })
        .join("");
      const every = Math.ceil(labels.length / Math.max(Math.floor((right - left) / 52), 1));
      return `<svg width="${W}" height="${H}">${axis(min, max, top, bottom, left, right, fmt)}${paths}${hovers}${xLabels(labels, x, bottom, W, every)}</svg>`;
    },
    { height },
  );
}

export function sparkline(values, { color = "#2E6B66", height = 44 } = {}) {
  return chartBox(
    (W, H) => {
      const min = Math.min(...values), max = Math.max(...values);
      const x = (i) => 2 + ((W - 4) * i) / Math.max(values.length - 1, 1);
      const y = (v) => H - 4 - ((v - min) / (max - min || 1)) * (H - 8);
      const d = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
      return `<svg width="${W}" height="${H}"><path d="${d}L${x(values.length - 1)},${H}L2,${H}Z" fill="${color}" opacity="0.12"/><path d="${d}" fill="none" stroke="${color}" stroke-width="2"/></svg>`;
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
      return `<path d="${d}" fill="${it.color}" fill-rule="evenodd" data-tip="${esc(`${it.label}: ${fmt(it.value)} (${((it.value / total) * 100).toFixed(1)}%)`)}" data-i="${i}" class="${onClick ? "clickable" : ""}"/>`;
    })
    .join("");
  const centerText = center ? `<text x="${c}" y="${c + 5}" text-anchor="middle" class="donut-center">${esc(center)}</text>` : "";
  const svg = h("div", { class: "donut-svg", html: `<svg width="${size}" height="${size}">${arcs}${centerText}</svg>` });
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
          h("div", { class: "hbar-fill", style: { width: `${(Math.max(it.value, 0) / top) * 100}%`, background: it.color || PALETTE[0] } }),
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
