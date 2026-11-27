// The puzzle: pieces (building blocks) and designs (looks). Anyone can add one by registering it here;
// the composer (composer.js in the browser, app/compose.py on the server) fits them together when the
// customer clicks something. See web/js/pieces/README.md.
//
// A piece renders exactly like a dashboard module:  (ctx) => { body, trace?, widget? }
//   ctx: { facts, mode ("simple" | "balanced" | "detailed"), tone, narrative, nav(path), track(kind, extra) }
// A design is a look for a whole composed page:
//   { label, mood?, fits?: [piece ids or topics], className?, tokens?: { "--accent": "#…" }, css?: "static/designs/x.css" }

import { MODULES } from "./modules.js";

const ID = /^[a-z0-9_-]{1,40}$/;
const pieces = new Map();
const designs = new Map();
const loadedCss = new Set();

export function registerPiece(id, render) {
  if (!ID.test(id)) throw new Error(`Invalid piece id “${id}” (use a-z, 0-9, _ and -)`);
  if (typeof render !== "function") throw new Error(`Piece “${id}”: the renderer must be a function`);
  if (pieces.has(id)) throw new Error(`Piece “${id}” is registered twice`);
  pieces.set(id, render);
}

export function registerDesign(id, design = {}) {
  if (!ID.test(id)) throw new Error(`Invalid design id “${id}” (use a-z, 0-9, _ and -)`);
  if (designs.has(id)) throw new Error(`Design “${id}” is registered twice`);
  designs.set(id, { label: id, ...design });
}

export const getPiece = (id) => pieces.get(id);
export const pieceIds = () => [...pieces.keys()];

/** What the server needs to choose a design (it never sees CSS). */
export const designList = () =>
  [...designs].map(([id, d]) => ({ id, label: String(d.label), mood: String(d.mood || ""), fits: Array.isArray(d.fits) ? d.fits : [] }));

/** Dress an element in a design: a class per design, optional own class, CSS variables and a stylesheet. */
export function applyDesign(el, id) {
  const known = designs.has(id) ? id : "default";
  const d = designs.get(known) || {};
  el.classList.add(`design-${known}`);
  if (d.className) el.classList.add(...String(d.className).split(/\s+/).filter(Boolean));
  for (const [name, value] of Object.entries(d.tokens || {})) {
    if (name.startsWith("--")) el.style.setProperty(name, String(value));
  }
  if (d.css && !loadedCss.has(d.css)) {
    loadedCss.add(d.css);
    document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href: d.css }));
  }
  return known;
}

// Every dashboard module is a piece.
for (const [id, render] of Object.entries(MODULES)) registerPiece(id, render);
