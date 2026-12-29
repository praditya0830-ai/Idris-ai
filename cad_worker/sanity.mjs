/* S3-1 of 15 Dec 2026: deterministic sanity judge shared by every door.
 *
 * One row per check, in the S3-2 decision row format, with `inputs` naming every compared number
 * and its contract provenance (C2). `repairable_by` follows those inputs:
 *   engineer when every input is given or a standard/catalog named in the brief;
 *   brain when any input is assumed/computed or not known (then origin_unknown is true).
 * No LLM is called. A check that cannot be measured is `not_checked` with its reason.
 * The bearing catalogue is an input from physics/catalog.py (single source, C7), not copied here.
 *
 * CLI: node cad_worker/sanity.mjs  (stdin JSON {phase, recipe, measured, brief, contract, catalog})
 */
/* No Node-only static import here: the same module is imported by browsers (Studio kernel/) and run by Node (CLI). */

export const SOURCES = {
  edge: "EN 1993-1-8 Table 3.3 (bolt hole edge distance e >= 1.2 d0)",
  bearing: "ISO 15:2017 boundary dimensions",
};

const ISO_CLEARANCE = { M3: 3.4, M4: 4.5, M5: 5.5, M6: 6.6, M8: 9, M10: 11, M12: 13.5, M16: 17.5, M20: 22, M24: 26 };

function num(v) { return typeof v === "number" && Number.isFinite(v) ? v : null; }
function r3(v) { return v == null ? null : Math.round(v * 1000) / 1000; }
function textOf(brief, contract, recipe) { return [brief || "", JSON.stringify(contract || {}), JSON.stringify(recipe || {})].join(" "); }
function itemsOf(contract) { return Array.isArray(contract && contract.items) ? contract.items : []; }
function itemValue(r) { return num(r && r.value_mm) ?? num(r && r.value); }
function itemProv(r) { return (r && (r.provenance || r.origin)) || (r && r.label === "given" ? "given" : null); }

function catalogOf(opts) {
  const c = opts && opts.catalog;
  if (!c) return {};
  if (Array.isArray(c)) { const out = {}; for (const b of c) if (b && b.designation) out[b.designation] = b; return out; }
  if (Array.isArray(c.bearings)) { const out = {}; for (const b of c.bearings) if (b && b.designation) out[b.designation] = b; return out; }
  if (c.bearings && typeof c.bearings === "object" && !Array.isArray(c.bearings)) return c.bearings;
  return c;
}

function hasCatalog(opts) {
  const c = opts && opts.catalog;
  if (!c) return false;
  if (Array.isArray(c)) return c.length > 0;
  if (Array.isArray(c.bearings)) return c.bearings.length > 0;
  if (c.bearings && typeof c.bearings === "object") return Object.keys(c.bearings).length > 0;
  return Object.keys(c).length > 0;
}

function matchInputs(values, opts, stepIds) {
  const rows = itemsOf(opts && opts.contract);
  const out = [], seen = new Set();
  const preferred = new Set(Array.isArray(stepIds) ? stepIds.map(String) : []);
  for (const raw of values) {
    const v = num(raw);
    if (v == null) continue;
    const hits = rows.filter((r) => { const iv = itemValue(r); return iv != null && Math.abs(iv - v) <= 1e-6 * Math.max(1, Math.abs(v)); });
    const ordered = hits.slice().sort((a, b) => (preferred.has(String(b.id)) ? 1 : 0) - (preferred.has(String(a.id)) ? 1 : 0));
    if (ordered.length) {
      /* Same value may exist on a given contract row and an assumed recipe duplicate. The strongest
       * provenance wins so an assumed duplicate of a given number does not turn engineer ownership into brain. */
      const rank = (p) => p === "given" ? 3 : (p && (p.startsWith("standard:") || p.startsWith("catalog:"))) ? 2 : p ? 1 : 0;
      const top = Math.max(...ordered.map((r) => rank(itemProv(r))));
      for (const r of ordered) {
        const pv = itemProv(r);
        if (rank(pv) !== top) continue;
        const key = String(r.id) + "|" + String(pv);
        if (seen.has(key)) continue;
        seen.add(key);
        out.push({ id: r.id, value: v, provenance: pv || null });
      }
    } else {
      const key = "null|" + String(v);
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ id: null, value: v, provenance: null });
    }
  }
  return out;
}

function namedInBrief(prov, brief) {
  const p = String(prov || "").trim();
  if (p === "given") return true;
  if (p.startsWith("standard:") || p.startsWith("catalog:")) {
    const name = p.split(":").slice(1).join(":").trim().toLowerCase();
    const b = String(brief || "").toLowerCase();
    const tail = name.split(/\s+/).pop() || "";
    return !!name && (b.includes(name) || (tail && b.includes(tail)));
  }
  return false;
}

function ownership(inputs, brief) {
  if (!inputs || !inputs.length) return { repairable_by: "brain", origin_unknown: true };
  let unknown = false;
  for (const inp of inputs) {
    const p = inp.provenance;
    if (!p) { unknown = true; continue; }
    if (p === "given") continue;
    if (p.startsWith("standard:") || p.startsWith("catalog:")) { if (namedInBrief(p, brief)) continue; return { repairable_by: "brain", origin_unknown: unknown }; }
    return { repairable_by: "brain", origin_unknown: unknown };
  }
  return { repairable_by: unknown ? "brain" : "engineer", origin_unknown: unknown };
}

export function repairableBy(origin, brief = "") {
  const p = String(origin || "assumed").trim();
  if (p === "given") return "engineer";
  if (p.startsWith("standard:") || p.startsWith("catalog:")) return namedInBrief(p, brief) ? "engineer" : "brain";
  return "brain";
}

function hint(state) {
  if (state === "conflict") return "ask the engineer which given value is right; do not edit a given number";
  if (state === "not_checked") return "add a check that can measure this item on the built shape";
  if (state === "fail" || state === "warning") return "adjust the feature that sets this measured size; keep the brief numbers unchanged";
  return null;
}

function makeRow(id, check, state, o, brief) {
  const origin = o.origin || "computed";
  const inputs = Array.isArray(o.inputs) ? o.inputs : [];
  const own = ownership(inputs, brief);
  const row = {
    id, kind: "sanity", check, state,
    measured: o.measured == null ? null : r3(num(o.measured)),
    limit: o.limit == null ? null : r3(num(o.limit)),
    unit: o.unit || "mm",
    comparison: o.comparison || "measured vs limit",
    origin, provenance: origin,
    repairable_by: o.repairable_by || own.repairable_by,
    reason: o.reason || null,
    suggestion_hint: state === "pass" ? null : hint(state),
    source: o.source || "deterministic sanity check (cad_worker/sanity.mjs)",
    inputs,
  };
  if (own.origin_unknown) row.origin_unknown = true;
  for (const k of ["material_left", "tolerance_source"]) if (o[k] != null) row[k] = o[k];
  return row;
}

/* ---------------------------------------------------------------- recipe reading (pre-build) */

function bodyOf(recipe) {
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];
  let body = null;
  for (let i = 0; i < steps.length; i++) {
    const st = steps[i];
    if (!st || st.type !== "sketch") continue;
    const p = st.p || {};
    let x0 = (Array.isArray(p.at) ? num(p.at[0]) : null) ?? 0;
    let y0 = (Array.isArray(p.at) ? num(p.at[1]) : null) ?? 0;
    let w = num(p.w), h = num(p.h);
    if (p.shape === "circle") { const d = num(p.d); if (d != null) { w = d; h = d; x0 -= d / 2; y0 -= d / 2; } }
    if (Array.isArray(p.points) && p.points.length >= 3) {
      const xs = p.points.map((q) => num(q[0])).filter((v) => v != null);
      const ys = p.points.map((q) => num(q[1])).filter((v) => v != null);
      if (xs.length && ys.length) { x0 = Math.min(...xs); y0 = Math.min(...ys); w = Math.max(...xs) - x0; h = Math.max(...ys) - y0; }
    }
    if (w == null || h == null) continue;
    let z = 0;
    for (let j = i + 1; j < steps.length; j++) {
      const s2 = steps[j];
      if (!s2 || !["push", "extrude"].includes(s2.type)) continue;
      const q = s2.p || {};
      const d = num(q.depth) ?? num(q.dist) ?? num(q.d) ?? num(q.h);
      if (d != null && d > 0) z += d;
    }
    if (z > 0 && !body) body = { x0, y0, x1: x0 + w, y1: y0 + h, w, h, z };
  }
  return body;
}

function bodyThickness(recipe, measured, body) {
  const b = measured && Array.isArray(measured.bounds) && measured.bounds.length === 2 ? measured.bounds : null;
  if (b && Array.isArray(b[0]) && Array.isArray(b[1])) { const z = num(b[1][2]) - num(b[0][2]); if (z != null && z > 0) return z; }
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];
  let sum = 0;
  for (const s of steps) {
    if (!s || !["push", "extrude"].includes(s.type)) continue;
    const q = s.p || {};
    const d = num(q.depth) ?? num(q.dist) ?? num(q.d) ?? num(q.h);
    if (d != null && d > 0) sum += d;
  }
  if (sum > 0) return sum;
  return body ? body.z : null;
}

function holesOf(recipe, measured) {
  const out = [];
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];
  for (const st of steps) {
    if (!st || st.type !== "hole") continue;
    const p = st.p || {};
    const d = num(p.d) ?? num(p.diameter);
    if (d == null) continue;
    const at = Array.isArray(p.at) ? p.at : Array.isArray(p.center) ? p.center : [0, 0];
    out.push({ d, at: [num(at[0]) ?? 0, num(at[1]) ?? 0], axis: String(p.axis || "z").toLowerCase(), step: st.id ?? null, p, stepIds: st.satisfies || [] });
  }
  if (!out.length && measured && Array.isArray(measured.cylinders)) {
    for (const c of measured.cylinders) {
      if (!c || String(c.kind || "").toLowerCase() !== "hole") continue;
      const d = num(c.diameter);
      const at = Array.isArray(c.center) ? c.center : [0, 0];
      if (d != null) out.push({ d, at: [num(at[0]) ?? 0, num(at[1]) ?? 0], axis: c.axis || "z", p: {}, stepIds: [] });
    }
  }
  return out;
}

function edgeCenter(h, body) {
  if (!body || (h.axis && h.axis !== "z")) return null;
  const cx = h.at[0], cy = h.at[1];
  return Math.min(cx - body.x0, body.x1 - cx, cy - body.y0, body.y1 - cy);
}

function isBearingContext(h, brief, contract, recipe) {
  const t = textOf(brief, contract, recipe).toLowerCase();
  const p = h.p || {};
  const mark = String(p.bearing || p.seat || p.role || p.use || p.purpose || "").toLowerCase();
  if (/bearing|bantalan|laher|bore|shaft|poros|kabel|cable/.test(mark)) return true;
  if (/bearing|bantalan|laher/.test(t) && !/bolt|lubang baut|m\d/.test(String(p.M || p.bolt || p.thread || "").toLowerCase())) return true;
  return false;
}

function boltClearances(brief, contract) {
  const txt = textOf(brief, contract, null);
  const set = new Set();
  const re = /\bM(\d+)\b/g;
  let m;
  while ((m = re.exec(txt))) { const d = ISO_CLEARANCE["M" + m[1]]; if (d) set.add(d); }
  return set;
}

function isBoltHole(h, brief, contract, recipe) {
  const p = h.p || {};
  if (p.M || p.bolt || p.thread || p.tap) return true;
  if (isBearingContext(h, brief, contract, recipe)) return false;
  const clear = boltClearances(brief, contract);
  if (clear.size) return [...clear].some((x) => Math.abs(x - h.d) <= 0.05);
  return true;
}

function isPocketContext(brief, contract) {
  return /\b(pocket|kantong)\b/i.test(textOf(brief, contract, null));
}

function isPocketStep(s, brief, contract) {
  if (!s || !isPocketContext(brief, contract)) return false;
  if (s.type === "pocket") return true;
  if (s.type === "cut") { const p = s.p || {}; return String(p.from || "").toLowerCase() === "top"; }
  return false;
}

function bearingInfo(recipe, brief, contract) {
  const hits = [];
  const add = (raw) => {
    if (!raw) return;
    const s = String(raw).trim();
    const m = s.match(/\b(6\d{3})(?:-[A-Za-z0-9]+)?\b/);
    const name = m ? m[1] : s;
    if (name && !hits.includes(name)) hits.push(name);
  };
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];
  for (const st of steps) {
    if (!st) continue;
    const p = st.p || {};
    if (st.type === "bearing") add(p.designation || p.name || p.bearing || p.value);
    if (p.bearing) add(p.bearing);
  }
  for (const r of itemsOf(contract)) {
    if (String(r.kind || "").toLowerCase() === "bearing") add(r.value || r.quote || r.label);
  }
  const b = String(brief || "");
  let m;
  const re1 = /\b(?:bearing|bantalan|laher)\b[^.;,\n]{0,28}?\b(6\d{3})(?:-[A-Za-z0-9]+)?\b/gi;
  while ((m = re1.exec(b))) add(m[1]);
  const re2 = /\b(6\d{3})(?:-[A-Za-z0-9]+)?\b[^.;,\n]{0,20}?\b(?:bearing|bantalan|laher)\b/gi;
  while ((m = re2.exec(b))) add(m[1]);
  for (const r of itemsOf(contract)) {
    const q = String(r.quote || r.label || r.name || "");
    if (/\b(?:bearing|bantalan|laher)\b/i.test(q)) {
      const mm = q.match(/\b(6\d{3})(?:-[A-Za-z0-9]+)?\b/);
      if (mm) add(mm[1]);
    }
  }
  return hits;
}

function isSeatHole(h, brief, contract, recipe) {
  const p = h.p || {};
  /* PR S: a tapped/clearance bolt hole is never the bearing seat, even in a housing brief. */
  if (p.M || p.bolt || p.thread || p.tap || p.type === "tap" || p.type === "clear") return false;
  const mark = String(p.bearing || p.seat || p.for || p.role || p.use || p.purpose || "").toLowerCase();
  if (/bearing|seat|housing|dudukan|rumah/.test(mark)) return true;
  const bt = String(brief || "").toLowerCase();
  if (/bearing|bantalan|laher/.test(bt) && /housing|dudukan|rumah|seat/.test(bt) && !/cover|tutup|shaft|poros/.test(bt)) return true;
  for (const r of itemsOf(contract)) {
    const k = String(r.kind || "").toLowerCase();
    const q = String(r.quote || r.label || r.id || "") + " " + String(r.value || "");
    const iv = itemValue(r);
    /* 22 Dec 2026 (uji-100 brief 23 "bearing 6310", judged by Tim solver): the catalog item the reader adds for a
       bearing ("6310: bore 50 mm, ...") made the bearing's OWN Ø50 bore a housing seat, and the seat check then
       compared it with D = 110 (conflict). A cited standard is not a seat, and the word "bearing" alone names the
       bearing itself; only a seat or housing word makes a hole the place a bearing sits in. */
    if (k === "standard" || String(r.id || "").startsWith("std:")) continue;
    if (iv != null && Math.abs(iv - h.d) <= 0.05 && /seat|dudukan|housing|rumah/.test(q)) return true;
    if (k === "bearing_bore" || k === "bearing_seat") return true;
  }
  return false;
}

function fitOf(brief, contract) {
  const txt = textOf(brief, contract, null);
  const m = txt.match(/\b(?:fit|suaian)\s*[:=]?\s*(H\d|h\d|[A-Z]\d+)\b/) || txt.match(/\b(H7|H8|H9|k6|m6|js6|g6|f7)\b/);
  return m ? m[1] : null;
}

function gearSpec(recipe, brief, contract) {
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];
  for (const st of steps) {
    const p = (st && st.p) || {};
    const m = num(p.m) ?? num(p.module);
    const z = num(p.z) ?? num(p.teeth) ?? num(p.n);
    /* 29 Dec: an internal (ring) gear has its tips inside, tip Ø = m*(z-2); only an external gear has m*(z+2). */
    const internal = p.kind === "internal" || st.type === "ring_gear" || p.internal === true;
    if (m != null && z != null) return { m, z, internal, od: num(p.od) ?? num(p.tip_diameter) ?? num(p.da) };
  }
  const blob = [brief || "", JSON.stringify(contract || {}), JSON.stringify(recipe || {})].join(" ");
  const g = blob.match(/module\s*([0-9]+(?:\.[0-9]+)?)\s*[,; ]\s*(?:z\s*=?\s*)?([0-9]+)\s*(?:teeth|gigi|t)/i)
    || blob.match(/m\s*=?\s*([0-9]+(?:\.[0-9]+)?)\s*[,; ]\s*z\s*=?\s*([0-9]+)/i);
  if (g) return { m: Number(g[1]), z: Number(g[2]), od: null };
  return null;
}

function keywaySpec(recipe, brief) {
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];
  let shaft = null, kwStep = null;
  for (const st of steps) {
    if (!st) continue;
    const p = st.p || {};
    if (["cyl", "shaft", "cylinder"].includes(st.type)) {
      const d = num(p.D) ?? num(p.d) ?? num(p.diameter);
      if (d != null) shaft = { d, stepIds: st.satisfies || [] };
    }
    if (st.type === "sketch" && p.shape === "circle" && num(p.d) != null && !shaft) shaft = { d: num(p.d), stepIds: st.satisfies || [] };
    if (st.type === "keyway" || st.type === "slot" || (/keyway/i.test(String(st.name || "")) && st.type !== "hole")) {
      const w = num(p.w) ?? num(p.width) ?? num(p.b) ?? num(p.lebar);
      const depth = num(p.depth) ?? num(p.t) ?? num(p.h) ?? num(p.dalam);
      if (w != null || depth != null) kwStep = { w, depth, stepIds: st.satisfies || [] };
    }
  }
  if (!shaft) {
    const b = String(brief || "");
    const m = b.match(/(?:poros|shaft)[^.;\n]{0,20}?(?:Ø|ø|d\s*=?)\s*([0-9]+(?:\.[0-9]+)?)/i) || b.match(/(?:Ø|ø)\s*([0-9]+(?:\.[0-9]+)?)\s*mm?[^.;\n]{0,20}(?:poros|shaft)/i);
    if (m) shaft = { d: Number(m[1]), stepIds: [] };
  }
  if (!kwStep) {
    /* Uji final 20 Dec (brief 10): "a 6 x 6 mm keyway 40 mm long" was read as width 40 (the first number after the
       word), so a Ø20 shaft got a keyway_width conflict 40/20 and was never built. A width is read only where the
       brief says it: "W x H keyway", "keyway W x H", or "keyway ... width W"; a length is never a width, and a
       keyway whose width is not written stays unread (the row says not_checked, nothing is guessed). */
    const b = String(brief || ""), n = "([0-9]+(?:[.,][0-9]+)?)";
    const mk = b.match(new RegExp(n + "\\s*(?:mm\\s*)?[x×]\\s*" + n + "\\s*(?:mm)?\\s*(?:key\\s*way|keyway|keyseat|alur pasak|pasak)", "i"))
      || b.match(new RegExp("(?:key\\s*way|keyway|keyseat|alur pasak|pasak)\\s*(?:of\\s*)?" + n + "\\s*(?:mm\\s*)?[x×]\\s*" + n, "i"))
      || b.match(new RegExp("(?:key\\s*way|keyway|keyseat|alur pasak|pasak)[^.;\\n]{0,30}?(?:width|wide|lebar)\\s*(?:of\\s*|=\\s*)?" + n, "i"))
      || b.match(new RegExp("(?:key\\s*way|keyway|keyseat|alur pasak|pasak)[^.;\\n]{0,30}?" + n + "\\s*(?:mm\\s*)?(?:wide|lebar)", "i"));
    if (mk) kwStep = { w: Number(String(mk[1]).replace(",", ".")), depth: null, stepIds: [] };
    else if (/key\s*way|keyway|keyseat|alur pasak/i.test(b)) kwStep = { w: null, depth: null, stepIds: [] };   /* named, width not written: not_checked */   /* the key height is not the keyseat depth (DIN 6885 t1 / ANSI H/2): not read */
  }
  return { shaft, kw: kwStep };
}

/* PR S (brief 34): wall/cavity geometry. For a shell of thickness t on a body dim x dim x dim,
 * the cavity inner size per axis is dim - 2t, except the open face axis which keeps one wall
 * (dim - t). Any inner <= 0 is a named conflict: the wall leaves no cavity, whatever the
 * kernel later measures (a failed shell must not become a solid pass). */
/* Holdout H8 (21 Dec): "open box 100 x 40 x 50 with 20 mm wall" was built as a solid box with no wall step, and the
 * judge fell back to "smallest dimension > 0 = pass". The judge reads the wall from the brief as well as the recipe:
 * for a hollow body (box, enclosure, housing, case, tray) whose wall thickness the brief writes, the cavity is
 * checked against the body even when the recipe dropped the wall. A wall the brief does not write is never guessed;
 * a profile part (U-channel, tube, angle) is not a hollow body and is not read here. */
const HOLLOW_BODY = /\b(?:open\s+box|box|enclosure|housing|casing|case|tray|container|kotak|wadah|rumah)\b/i;
function wallFromBrief(recipe, brief) {
  const b = String(brief || "");
  if (!HOLLOW_BODY.test(b) || /\b(?:channel|tube|pipe|profile|angle|kanal|pipa)\b/i.test(b)) return null;
  const n = "([0-9]+(?:[.,][0-9]+)?)";
  const m = b.match(new RegExp(n + "\\s*mm\\s*(?:thick\\s+)?walls?\\b", "i"))
    || b.match(new RegExp("\\bwalls?\\s*(?:thickness\\s*)?(?:of\\s*|=\\s*|:\\s*)?" + n + "\\s*(?:mm)?\\b", "i"))
    || b.match(new RegExp("\\b(?:tebal\\s+)?dinding\\s*(?:tebal\\s*)?(?:=\\s*|:\\s*)?" + n + "\\s*(?:mm)?\\b", "i"));
  if (!m) return null;
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];
  const first = steps.find((st) => st && st.type === "sketch");
  if (!first || (first.p || {}).shape === "circle") return null;   /* a round body (bushing, tube housing) is not read as a box shell */
  const hollowed = steps.some((st) => st && (["cut", "pocket", "shell", "hole"].includes(st.type) || (st.p && st.p.op === "cut")));
  const open = /open\s+(?:at\s+the\s+)?(?:front|back)\b/i.test(b) ? "front" : /open\s+(?:at\s+the\s+)?(?:left|right|side)\b/i.test(b) ? "left" : "top";
  return { t: Number(String(m[1]).replace(",", ".")), open, err: null, stepIds: [], fromBrief: true, hollowed };
}
function wallCavity(recipe, dims, brief) {
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];
  let wall = null;
  for (const st of steps) {
    if (!st || st.type !== "wall") continue;
    const q = st.p || {};
    const t = num(q.t) ?? num(q.thickness) ?? num(q.wall);
    wall = { t, open: String(q.open || "").toLowerCase() || null, err: q.err || st.err || null, stepIds: st.satisfies || [] };
  }
  if (!wall) wall = wallFromBrief(recipe, brief);
  if (!wall) return null;
  if (wall.t == null || wall.t <= 0) return { ...wall, bad: { axis: "wall", dim: null, inner: wall.t }, inners: [] };
  if (!dims || dims.some((d) => d == null || !(d > 0))) return { ...wall, inners: null };
  const axes = ["x", "y", "z"];
  const openAxis = wall.open === "top" || wall.open === "bottom" ? "z"
    : wall.open === "front" || wall.open === "back" ? "y"
    : wall.open === "left" || wall.open === "right" ? "x"
    /* Tim solver review: the Studio kernel's wall always removes one Z face (top if open = "top", else bottom),
       so an unstated open face is still a Z opening with one wall, never a closed box */
    : "z";
  const inners = dims.map((dim, i) => {
    const walls = axes[i] === openAxis ? 1 : 2;
    return { axis: axes[i], dim, walls, inner: dim - walls * wall.t };
  });
  const bad = inners.filter((r) => r.inner <= 0).sort((a, b) => a.inner - b.inner)[0] || null;
  return { ...wall, inners, bad };
}
function wallRow(cav, opts, brief, phase) {
  const t = cav.t;
  if (cav.err) return makeRow("sanity:wall_positive", "wall and cavity stay positive", "conflict",
    { measured: t, limit: 0, comparison: "shell builds a cavity (inner = dim - 2t per axis, open face dim - t)",
      origin: "computed", inputs: matchInputs([t], opts, cav.stepIds),
      reason: `the shell failed (${String(cav.err).slice(0, 120)}); the remaining solid is not a pass` }, brief);
  if (cav.bad && cav.bad.axis === "wall") return makeRow("sanity:wall_positive", "wall and cavity stay positive", "conflict",
    { measured: t, limit: 0, comparison: "wall thickness > 0", origin: "computed",
      inputs: matchInputs([t], opts, cav.stepIds), reason: "a wall or cavity size is negative or zero" }, brief);
  if (!cav.inners) return makeRow("sanity:wall_positive", "wall and cavity stay positive", "not_checked",
    { measured: t, limit: 0, comparison: "cavity inner = dim - 2t per axis (open face dim - t) > 0",
      origin: "computed", inputs: matchInputs([t], opts, cav.stepIds),
      reason: "body dimensions could not be read, so the cavity inner size was not checked" }, brief);
  const worst = cav.inners.slice().sort((a, b) => a.inner - b.inner)[0];
  const detail = cav.inners.map((r) => `inner_${r.axis} = ${r3(r.dim)} - ${r.walls}x${r3(t)} = ${r3(r.inner)}`).join(", ");
  if (cav.fromBrief && !cav.bad && !cav.hollowed) return makeRow("sanity:wall_positive", "wall and cavity stay positive", "warning",
    { measured: worst.inner, limit: 0, comparison: "cavity inner = dim - 2t per axis (open face dim - t) > 0",
      origin: "computed", inputs: matchInputs([t, ...cav.inners.map((r) => r.dim)], opts, cav.stepIds),
      reason: `the brief asks for a ${r3(t)} mm wall (${detail} mm would fit), but the recipe has no wall or cut step: the part is solid, the cavity was not built` }, brief);
  return makeRow("sanity:wall_positive", "wall and cavity stay positive", cav.bad ? "conflict" : "pass",
    { measured: worst.inner, limit: 0,
      comparison: "cavity inner = dim - 2t per axis (open face dim - t) > 0",
      origin: "computed", inputs: matchInputs([t, ...cav.inners.map((r) => r.dim)], opts, cav.stepIds),
      reason: cav.bad ? `wall ${r3(t)} leaves no cavity: ${detail} mm; inner_${cav.bad.axis} <= 0` : null }, brief);
}

/* ---------------------------------------------------------------- pre-build sanity */

function tubeWallSpec(brief) {
  const b = String(brief || ""), n = "([0-9]+(?:[.,][0-9]+)?)";
  const num = (m) => (m ? Number(String(m[1]).replace(",", ".")) : null);
  const od = num(b.match(new RegExp("\\b(?:OD|outer diameter|outside diameter|diameter luar)\\s*[:=]?\\s*(?:Ø|ø)?\\s*" + n, "i")))
    ?? num(b.match(new RegExp("(?:Ø|ø)\\s*" + n + "\\s*(?:mm\\s*)?(?:OD|outer|outside)\\b", "i")));
  const id = num(b.match(new RegExp("\\b(?:ID|inner diameter|inside diameter|bore|diameter dalam)\\s*[:=]?\\s*(?:Ø|ø)?\\s*" + n, "i")))
    ?? num(b.match(new RegExp("(?:Ø|ø)\\s*" + n + "\\s*(?:mm\\s*)?(?:ID|inner|inside|bore)\\b", "i")));
  if (od == null || id == null) return null;
  if (!/\b(?:bushing|bush|sleeve|tube|pipe|spacer|ring|collar|hub|bus|selongsong|pipa|cincin)\b/i.test(b)) return null;
  return { od, id };
}
export function sanityPre(recipe, opts = {}) {
  const brief = opts.brief || "";
  const contract = opts.contract || null;
  const catalog = catalogOf(opts);
  const catalogReady = hasCatalog(opts);
  const rows = [];
  const body = bodyOf(recipe);
  const holes = holesOf(recipe, null);
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];

  // 5. feature larger than its parent / hole outside the body (C2/C8)
  if (body && holes.length) {
    const parentDims = [body.w, body.h];
    const minParent = Math.min(body.w, body.h);
    let worst = null;
    for (const h of holes) {
      const out = Math.min(h.at[0] - body.x0 + h.d / 2, body.x1 - h.at[0] + h.d / 2,
                           h.at[1] - body.y0 + h.d / 2, body.y1 - h.at[1] + h.d / 2);
      if (h.d > minParent || (h.axis === "z" && out <= 0)) { worst = { d: h.d, parent: minParent, stepIds: h.stepIds }; break; }
    }
    const inputs = matchInputs([worst ? worst.d : Math.max(...holes.map((h) => h.d))].concat(parentDims), opts, worst ? worst.stepIds : []);
    rows.push(worst
      ? makeRow("sanity:feature_parent", "feature fits inside parent", "conflict",
        { measured: worst.d, limit: worst.parent, comparison: "feature size <= parent size", origin: "computed",
          inputs, reason: "a hole is larger than or outside its parent body; the recipe cannot be built as asked" }, brief)
      : makeRow("sanity:feature_parent", "feature fits inside parent", "pass",
        { measured: Math.max(...holes.map((h) => h.d)), limit: minParent, comparison: "feature size <= parent size", origin: "computed", inputs }, brief));
  } else if (holes.some((h) => h.axis !== "z")) {
    rows.push(makeRow("sanity:feature_parent", "feature fits inside parent", "not_checked",
      { origin: "computed", comparison: "feature size <= parent size", reason: "hole axis x/y is not read on the XY parent pre-build" }, brief));
  } else {
    rows.push(makeRow("sanity:feature_parent", "feature fits inside parent", "not_checked",
      { origin: "computed", comparison: "feature size <= parent size", reason: "no hole and parent body could be read from the recipe" }, brief));
  }

  // Holdout H4, 22 Dec 2026: "bushing OD 40 ID 25 length 30" built right, but the wall (OD - ID) / 2 = 7.5 mm was
  // shown nowhere. A brief that writes both diameters of a tube, bushing or sleeve gets that wall as a row; an ID at
  // or above the OD is a conflict before the kernel.
  const tw = tubeWallSpec(brief);
  if (tw) {
    const wall = (tw.od - tw.id) / 2;
    rows.push(makeRow("sanity:tube_wall", "tube wall (OD - ID) / 2 stays positive", wall > 0 ? "pass" : "conflict",
      { measured: Math.round(wall * 1e4) / 1e4, limit: 0, comparison: "(OD - ID) / 2 > 0", origin: "computed",
        inputs: matchInputs([tw.od, tw.id], opts, []),
        reason: wall > 0 ? `wall = (${tw.od} - ${tw.id}) / 2 = ${Math.round(wall * 1e4) / 1e4} mm`
          : `ID ${tw.id} is not smaller than OD ${tw.od}: there is no wall` }, brief));
  }

  // keyway vs shaft (C8, brief 33)
  const ks = keywaySpec(recipe, brief);
  if (ks.kw) {
    const shaftD = ks.shaft ? ks.shaft.d : null;
    if (ks.kw.w != null && shaftD != null) {
      const inputs = matchInputs([ks.kw.w, shaftD], opts, ks.kw.stepIds);
      const bad = ks.kw.w >= shaftD;
      rows.push(makeRow("sanity:keyway_width", "keyway width is smaller than shaft diameter", bad ? "conflict" : "pass",
        { measured: ks.kw.w, limit: shaftD, comparison: "keyway width < shaft diameter", origin: "computed", inputs,
          reason: bad ? "the keyway is at least as wide as the shaft" : null }, brief));
    } else {
      rows.push(makeRow("sanity:keyway_width", "keyway width is smaller than shaft diameter", "not_checked",
        { origin: "computed", comparison: "keyway width < shaft diameter", reason: "keyway width or shaft diameter was not readable" }, brief));
    }
    if (ks.kw.depth != null && shaftD != null) {
      const rad = shaftD / 2;
      const inputs = matchInputs([ks.kw.depth, shaftD], opts, ks.kw.stepIds);
      const bad = ks.kw.depth >= rad;
      rows.push(makeRow("sanity:keyway_depth", "keyway depth is smaller than shaft radius", bad ? "conflict" : "pass",
        { measured: ks.kw.depth, limit: rad, comparison: "keyway depth < shaft radius", origin: "computed", inputs,
          reason: bad ? "the keyway depth reaches or passes the shaft radius" : null }, brief));
    }
  }

  // 2. hole edge distance from centre (C3); standard only for bolt holes
  const standardHoles = holes.filter((h) => h.axis === "z");
  const unsupportedAxis = holes.length && !standardHoles.length;
  if (standardHoles.length && body) {
    let worst = null;
    for (const h of standardHoles) {
      const center = edgeCenter(h, body);
      if (center == null) continue;
      const left = center - h.d / 2;
      const bolt = isBoltHole(h, brief, contract, recipe);
      const limit = bolt ? 1.2 * h.d : body.z;
      const measured = bolt ? center : left;
      if (!worst || (left <= 0 && worst.left > 0) || (left > 0 && worst.left > 0 && (measured - limit) < (worst.measured - worst.limit))) {
        worst = { center, left, limit, d: h.d, bolt, measured, stepIds: h.stepIds };
      }
    }
    if (worst) {
      const state = worst.left <= 0 ? "conflict" : worst.measured < worst.limit ? "warning" : "pass";
      const inputs = matchInputs([worst.d, body.w, body.h], opts, worst.stepIds);
      rows.push(makeRow("sanity:hole_edge", worst.bolt ? "bolt hole edge distance from centre" : "hole edge distance (assumed rule)", state,
        { measured: worst.measured, limit: worst.limit, material_left: worst.left,
          comparison: worst.bolt ? "centre distance >= 1.2 * hole diameter (material left > 0)" : "edge material >= 1 * part thickness",
          origin: worst.bolt ? "standard:EN 1993-1-8" : "assumed",
          source: worst.bolt ? SOURCES.edge : "assumed rule for non-bolt holes: edge material >= 1 * part thickness",
          inputs,
          reason: state === "conflict" ? "the hole leaves no material to its edge"
            : state === "warning" ? (worst.bolt ? "centre distance is below EN 1993-1-8 1.2*d0" : "assumed rule: material left at edge is below one part thickness")
            : null }, brief));
    }
  } else if (unsupportedAxis) {
    rows.push(makeRow("sanity:hole_edge", "bolt hole edge distance from centre", "not_checked",
      { origin: "standard:EN 1993-1-8", comparison: "centre distance >= 1.2 * hole diameter", reason: "hole axis x/y is not read on the XY parent pre-build", source: SOURCES.edge }, brief));
  } else {
    rows.push(makeRow("sanity:hole_edge", "bolt hole edge distance from centre", "not_checked",
      { origin: "standard:EN 1993-1-8", comparison: "centre distance >= 1.2 * hole diameter",
        reason: "no hole could be read from the recipe", source: SOURCES.edge }, brief));
  }

  // 3. pocket through (C4): only pocket or top cut with pocket context
  const pockets = steps.filter((s) => isPocketStep(s, brief, contract));
  const thickness = bodyThickness(recipe, null, body);
  if (pockets.length && thickness != null) {
    let worst = null;
    for (const c of pockets) {
      const p = c.p || {};
      const depth = num(p.depth) ?? num(p.d) ?? num(p.h);
      if (depth == null) continue;
      if (!worst || depth > worst.depth) worst = { depth, stepIds: c.satisfies || [] };
    }
    if (worst) {
      const state = weakest(worst.depth, thickness);
      const inputs = matchInputs([worst.depth, thickness], opts, worst.stepIds);
      rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", state,
        { measured: worst.depth, limit: thickness, comparison: "pocket depth < body thickness", origin: "computed", inputs,
          reason: worst.depth <= 0 ? "pocket depth is not positive"
            : state === "conflict" ? "the pocket is as deep as the body and breaks through" : null }, brief));
    } else rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", "not_checked",
      { origin: "computed", comparison: "pocket depth < body thickness", reason: "pocket has no readable depth" }, brief));
  } else if (pockets.length) {
    rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", "not_checked",
      { origin: "computed", comparison: "pocket depth < body thickness", reason: "body thickness could not be read" }, brief));
  } else {
    rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", "not_checked",
      { origin: "computed", comparison: "pocket depth < body thickness",
        reason: isPocketContext(brief, contract) ? "no pocket in the recipe" : "cut is not a pocket (window, slot or through cut is allowed)" }, brief));
  }

  // 4. wall or cavity positive (C6, PR S brief 34): inner = dim - 2t per axis (open face dim - t)
  const cavPre = wallCavity(recipe, body ? [body.w, body.h, body.z] : null, brief);
  if (cavPre) {
    rows.push(wallRow(cavPre, opts, brief, "pre"));
  } else if (body) {
    const smallest = Math.min(body.w, body.h, body.z);
    rows.push(makeRow("sanity:wall_positive", "wall and cavity stay positive", "pass",
      { measured: smallest, limit: 0, comparison: "wall thickness > 0", origin: "computed", inputs: matchInputs([smallest], opts) }, brief));
  } else {
    rows.push(makeRow("sanity:wall_positive", "wall and cavity stay positive", "not_checked",
      { origin: "computed", comparison: "wall thickness > 0", reason: "no wall or cavity size could be read from the recipe" }, brief));
  }

  // 6a. bearing catalogue cross-check (C5): context only, catalog from physics/catalog.py (C7)
  const bearings = bearingInfo(recipe, brief, contract);
  for (const name of bearings) {
    if (!catalogReady) {
      rows.push(makeRow("sanity:catalog_bearing", `bearing ${name} in catalog`, "not_checked",
        { measured: null, limit: null, comparison: "designation found in catalog",
          origin: `catalog:bearing ${name}`, reason: "the bearing catalog was not provided; the designation cannot be looked up",
          source: "physics/catalog.py BEARINGS" }, brief));
      rows.push(makeRow("sanity:bearing_bore", `housing bore accepts bearing ${name}`, "not_checked",
        { origin: `catalog:bearing ${name}`, comparison: "housing bore == bearing outer diameter D",
          reason: "the bearing catalog was not provided; D is not known", source: "physics/catalog.py BEARINGS" }, brief));
      continue;
    }
    const b = catalog[name];
    if (!b) {
      rows.push(makeRow("sanity:catalog_bearing", `bearing ${name} in catalog`, "warning",
        { measured: null, limit: null, comparison: "designation found in catalog",
          origin: `catalog:bearing ${name}`, reason: `bearing ${name} is not in the catalog`,
          source: "physics/catalog.py BEARINGS" }, brief));
      continue;
    }
    const inputsB = [{ id: null, value: b.D, provenance: `catalog:bearing ${name}` }];
    rows.push(makeRow("sanity:catalog_bearing", `bearing ${name} in catalog`, "cited",
      { measured: b.D, limit: b.D, comparison: "bearing dimensions cited from catalog (not a comparison)",
        origin: `catalog:bearing ${name}`, source: b.source || SOURCES.bearing, inputs: inputsB }, brief));
    const seats = holes.filter((h) => isSeatHole(h, brief, contract, recipe));
    if (seats.length) {
      const seat = seats.slice().sort((a, b) => b.d - a.d)[0]; /* the bore, not a smaller bolt hole */
      const fit = fitOf(brief, contract);
      const ok = Math.abs(seat.d - b.D) <= 0.05;
      const inputs = matchInputs([seat.d], opts, seat.stepIds).concat([{ id: null, value: b.D, provenance: `catalog:bearing ${name}` }]);
      rows.push(makeRow("sanity:bearing_bore", `housing bore accepts bearing ${name}`, ok ? "pass" : "conflict",
        { measured: seat.d, limit: b.D, comparison: "housing bore == bearing outer diameter D (with fit)",
          origin: `catalog:bearing ${name}`, source: b.source || SOURCES.bearing, inputs,
          tolerance_source: fit ? `contract fit ${fit}` : "assumed: exact match within 0.05 mm (no fit in contract)",
          reason: ok ? null : `housing bore does not match bearing ${name} outer diameter D from the catalog` }, brief));
    } else {
      rows.push(makeRow("sanity:bearing_bore", `housing bore accepts bearing ${name}`, "not_checked",
        { origin: `catalog:bearing ${name}`, comparison: "housing bore == bearing outer diameter D",
          reason: "no hole is stated as the bearing housing bore", source: b.source || SOURCES.bearing }, brief));
    }
  }

  // 6b. gear: only judged when an outer diameter is requested (C6)
  const g = gearSpec(recipe, brief, contract);
  if (g) {
    const pitch = g.m * g.z, tip = g.m * (g.z + (g.internal ? -2 : 2)), rule = g.internal ? "m*(z-2) (internal gear)" : "m*(z+2)";
    if (g.od == null) {
      rows.push(makeRow("sanity:gear_tip", "gear tip diameter", "not_checked",
        { origin: "computed", comparison: `stated tip diameter == ${rule}`,
          reason: `outer diameter not requested; pitch Ø ${r3(pitch)} mm and tip Ø ${r3(tip)} mm are outputs only` }, brief));
    } else {
      const ok = Math.abs(g.od - tip) <= 0.5;
      rows.push(makeRow("sanity:gear_tip", "gear tip diameter", ok ? "pass" : "conflict",
        { measured: g.od, limit: tip, comparison: `stated tip diameter == ${rule}`,
          origin: "computed", inputs: matchInputs([g.od], opts),
          reason: ok ? null : `stated tip diameter does not equal ${rule} = ${tip}` }, brief));
    }
  }

  return rows;
}

function weakest(depth, thickness) {
  if (depth <= 0 || depth >= thickness) return "conflict";
  return "pass";
}

function edgeOfHolePost(h, m) {
  const b = m && Array.isArray(m.bounds) && m.bounds.length === 2 ? m.bounds : null;
  if (!b) return null;
  const c = Array.isArray(h.center) ? h.center : (Array.isArray(h.at) ? h.at : null);
  if (!c) return null;
  const ax = String(h.axis || "z").toLowerCase();
  const idx = ax === "x" ? [1, 2] : ax === "y" ? [0, 2] : [0, 1];
  const d = num(h.diameter) ?? num(h.d);
  if (d == null) return null;
  const out = [];
  for (const i of idx) {
    const v = num(c[i]);
    if (v == null) return null;
    out.push(v - b[0][i], b[1][i] - v);
  }
  return { center: Math.min(...out), d, axis: ax };
}

/* ---------------------------------------------------------------- post-build sanity */

export function sanityPost(measured, opts = {}) {
  const brief = opts.brief || "";
  const recipe = opts.recipe || {};
  const contract = opts.contract || null;
  const rows = [];
  const m = measured || {};
  const solids = Array.isArray(m.solids) ? m.solids : (num(m.solid_count) != null ? Array(Number(m.solid_count)).fill(1) : null);

  // 1. body count: one part is one body
  if (solids) {
    const n = solids.length;
    rows.push(makeRow("sanity:body_count", "part is one body", n === 1 ? "pass" : "conflict",
      { measured: n, limit: 1, unit: "bodies", comparison: "number of bodies == 1", origin: "computed",
        inputs: [], reason: n === 1 ? null : `the kernel measured ${n} separate bodies; the part must be one body` }, brief));
  } else {
    rows.push(makeRow("sanity:body_count", "part is one body", "not_checked",
      { unit: "bodies", origin: "computed", comparison: "number of bodies == 1",
        reason: "the kernel measurement did not report separate solids" }, brief));
  }

  // 4. wall/cavity after build (PR S brief 34): a shell recipe is judged on its cavity inner
  // sizes from the measured bounds, never on volume alone (a failed shell leaves a solid).
  const vol = num(m.volume);
  const boundsDims = Array.isArray(m.bounds) && m.bounds.length === 2
    ? [0, 1, 2].map((i) => num(m.bounds[1][i]) - num(m.bounds[0][i])) : null;
  const pbodyDims = (() => { const b = bodyOf(recipe); return b ? [b.w, b.h, b.z] : null; })();
  const cavPost = wallCavity(recipe, boundsDims && boundsDims.every((d) => d > 0) ? boundsDims : pbodyDims, brief);
  if (cavPost) {
    rows.push(wallRow(cavPost, opts, brief, "post"));
  } else if (vol != null) {
    rows.push(makeRow("sanity:wall_positive", "wall and cavity stay positive", vol > 0 ? "pass" : "conflict",
      { measured: vol, limit: 0, unit: "mm3", comparison: "volume > 0", origin: "computed",
        reason: vol > 0 ? null : "the built shape has no material or negative volume" }, brief));
  } else {
    rows.push(makeRow("sanity:wall_positive", "wall and cavity stay positive", "not_checked",
      { unit: "mm3", origin: "computed", comparison: "volume > 0", reason: "the kernel measurement has no volume" }, brief));
  }

  // 2. hole edge distance from centre after build (C3)
  const holes = (Array.isArray(m.cylinders) ? m.cylinders : []).filter(
    (c) => c && String(c.kind || "").toLowerCase() === "hole" && num(c.diameter) != null);
  const hs = holes.length
    ? holes.map((c) => ({ d: c.diameter, center: Array.isArray(c.center) ? c.center : null, at: null, axis: c.axis || "z", p: {} }))
    : holesOf(recipe, null);
  if (hs.length && Array.isArray(m.bounds) && m.bounds.length === 2) {
    let worst = null;
    for (const h of hs) {
      const e = edgeOfHolePost(h, m);
      if (!e) continue;
      const left = e.center - h.d / 2;
      const bolt = isBoltHole(h, brief, contract, recipe);
      const limit = bolt ? 1.2 * h.d : bodyThickness(recipe, m, bodyOf(recipe));
      const measured = bolt ? e.center : left;
      if (!worst || (left <= 0 && worst.left > 0) || (left > 0 && worst.left > 0 && (measured - limit) < (worst.measured - worst.limit))) {
        worst = { center: e.center, left, limit, d: h.d, bolt, measured };
      }
    }
    if (worst) {
      const state = worst.left <= 0 ? "conflict" : worst.measured < worst.limit ? "warning" : "pass";
      const inputs = matchInputs([worst.d], opts);
      rows.push(makeRow("sanity:hole_edge", worst.bolt ? "bolt hole edge distance from centre" : "hole edge distance (assumed rule)", state,
        { measured: worst.measured, limit: worst.limit, material_left: worst.left,
          comparison: worst.bolt ? "centre distance >= 1.2 * hole diameter (material left > 0)" : "edge material >= 1 * part thickness",
          origin: worst.bolt ? "standard:EN 1993-1-8" : "assumed",
          source: worst.bolt ? SOURCES.edge : "assumed rule for non-bolt holes: edge material >= 1 * part thickness",
          inputs,
          reason: state === "conflict" ? "the built hole leaves no material to its edge"
            : state === "warning" ? (worst.bolt ? "built centre distance is below EN 1993-1-8 1.2*d0" : "assumed rule: material left at edge is below one part thickness")
            : null }, brief));
    } else {
      rows.push(makeRow("sanity:hole_edge", "bolt hole edge distance from centre", "not_checked",
        { origin: "standard:EN 1993-1-8", comparison: "centre distance >= 1.2 * hole diameter",
          reason: "built holes have no measured centre", source: SOURCES.edge }, brief));
    }
  } else {
    rows.push(makeRow("sanity:hole_edge", "bolt hole edge distance from centre", "not_checked",
      { origin: "standard:EN 1993-1-8", comparison: "centre distance >= 1.2 * hole diameter",
        reason: "no built hole and bounds could be measured", source: SOURCES.edge }, brief));
  }

  // 3. pocket through after build (C4)
  const pbody = bodyOf(recipe);
  const pockets = (Array.isArray(recipe.steps) ? recipe.steps : []).filter((st) => isPocketStep(st, brief, contract));
  const pthick = bodyThickness(recipe, m, pbody);
  if (pockets.length && pthick != null) {
    let worst = null;
    for (const c of pockets) {
      const p = c.p || {};
      const depth = num(p.depth) ?? num(p.d) ?? num(p.h);
      if (depth == null) continue;
      if (!worst || depth > worst.depth) worst = { depth };
    }
    if (worst) {
      const state = weakest(worst.depth, pthick);
      rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", state,
        { measured: worst.depth, limit: pthick, comparison: "pocket depth < body thickness", origin: "computed",
          inputs: matchInputs([worst.depth, pthick], opts),
          reason: worst.depth <= 0 ? "pocket depth is not positive"
            : state === "conflict" ? "the pocket is as deep as the body and breaks through" : null }, brief));
    } else {
      rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", "not_checked",
        { origin: "computed", comparison: "pocket depth < body thickness", reason: "pocket has no readable depth" }, brief));
    }
  } else {
    rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", "not_checked",
      { origin: "computed", comparison: "pocket depth < body thickness",
        reason: isPocketContext(brief, contract) ? "no pocket in the recipe" : "cut is not a pocket (window, slot or through cut is allowed)" }, brief));
  }

  // 6b. gear after build (kernel measured tip vs m*(z+2))
  const g = gearSpec(recipe, brief, contract);
  if (g && m.gear && num(m.gear.tip_diameter) != null) {
    const tip = g.m * (g.z + (g.internal ? -2 : 2)), rule = g.internal ? "m*(z-2) (internal gear)" : "m*(z+2)";
    const ok = Math.abs(m.gear.tip_diameter - tip) <= 0.5;
    rows.push(makeRow("sanity:gear_tip", "gear tip diameter", ok ? "pass" : "conflict",
      { measured: m.gear.tip_diameter, limit: tip, comparison: `measured tip diameter == ${rule}`,
        origin: "computed", reason: ok ? null : `measured gear tip diameter does not equal ${rule}` }, brief));
  }

  return rows;
}

export function sanity(phase, opts = {}) {
  return phase === "post" ? sanityPost(opts.measured, opts) : sanityPre(opts.recipe, opts);
}

function isCliMain() {
  if (typeof process === "undefined" || !process.argv || !process.argv[1]) return false;
  try {
    const here = decodeURIComponent(new URL(import.meta.url).pathname);
    const arg = String(process.argv[1]).replace(/\\/g, "/");
    return here === arg || here === "/" + arg || here.endsWith("/" + arg);
  } catch (e) { return false; }
}
const isMain = isCliMain();
if (isMain) {
  const chunks = [];
  process.stdin.on("data", (c) => chunks.push(c));
  process.stdin.on("end", () => {
    try {
      const input = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}");
      process.stdout.write(JSON.stringify(sanity(input.phase || "pre", input)));
    } catch (e) {
      process.stderr.write(String((e && e.stack) || e) + "\n");
      process.exit(2);
    }
  });
}
