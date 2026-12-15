/* S3-1 of 15 Dec 2026: deterministic sanity judge shared by every door.
 *
 * One row per check, in the S3-2 decision row format:
 *   id, kind: "sanity", check, state, measured, limit, unit, comparison, origin, provenance,
 *   repairable_by, reason, suggestion_hint, source.
 *
 * Pre-build rows come from recipe numbers (before a kernel is spent). Post-build rows come from
 * the kernel measurement. No LLM is ever called. A check that cannot be measured is
 * `not_checked` with its reason. Standard: EN 1993-1-8 Table 3.3 (bolt hole edge e >= 1.2 d0).
 *
 * CLI: node cad_worker/sanity.mjs  (stdin JSON {phase, recipe, measured, brief, contract})
 */
import { fileURLToPath } from "node:url";

export const SOURCES = {
  edge: "EN 1993-1-8 Table 3.3 (bolt hole edge distance e >= 1.2 d0)",
  bearing: "ISO 15:2017 boundary dimensions; SKF 6209 catalogue table (d 45, D 85, B 19)",
};

/* Mirrors physics/catalog.py BEARINGS and exposes 6209 with its source. */
export const BEARING_CATALOG = {
  "608": { d: 8, D: 22, B: 7, C: 3.45, C0: 1.37, source: "ISO 15:2017 boundary dimensions", verified: false },
  "6202": { d: 15, D: 35, B: 11, C: 8.06, C0: 3.75, source: "SKF 6202 catalogue table", verified: true },
  "6205": { d: 25, D: 52, B: 15, C: 15.4, C0: 7.85, source: "NSK 6205 product page", verified: true },
  "6209": { d: 45, D: 85, B: 19, C: 35.1, C0: 21.6, source: SOURCES.bearing, verified: true },
};

function num(v) { return typeof v === "number" && Number.isFinite(v) ? v : null; }
function r3(v) { return v == null ? null : Math.round(v * 1000) / 1000; }

export function repairableBy(origin, brief = "") {
  const p = String(origin || "assumed").trim();
  if (p === "given") return "engineer";
  if (p.startsWith("standard:") || p.startsWith("catalog:")) {
    const name = p.split(":").slice(1).join(":").trim().toLowerCase();
    return name && String(brief || "").toLowerCase().includes(name) ? "engineer" : "brain";
  }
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
  return {
    id, kind: "sanity", check, state,
    measured: o.measured == null ? null : r3(num(o.measured)),
    limit: o.limit == null ? null : r3(num(o.limit)),
    unit: o.unit || "mm",
    comparison: o.comparison || "measured vs limit",
    origin, provenance: origin,
    repairable_by: repairableBy(origin, brief),
    reason: o.reason || null,
    suggestion_hint: state === "pass" ? null : hint(state),
    source: o.source || "deterministic sanity check (cad_worker/sanity.mjs)",
  };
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
      z = num(q.depth) ?? num(q.dist) ?? num(q.d) ?? num(q.h) ?? 0;
      break;
    }
    if (z > 0 && !body) body = { x0, y0, x1: x0 + w, y1: y0 + h, w, h, z };
  }
  return body;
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
    out.push({ d, at: [num(at[0]) ?? 0, num(at[1]) ?? 0], step: st.id ?? null });
  }
  if (!out.length && measured && Array.isArray(measured.cylinders)) {
    for (const c of measured.cylinders) {
      if (!c || String(c.kind || "").toLowerCase() !== "hole") continue;
      const d = num(c.diameter);
      const at = Array.isArray(c.center) ? c.center : [0, 0];
      if (d != null) out.push({ d, at: [num(at[0]) ?? 0, num(at[1]) ?? 0], axis: c.axis || "z" });
    }
  }
  return out;
}

function edgeOfHole(h, body, measured) {
  let lo, hi;
  if (body) { lo = [body.x0, body.y0]; hi = [body.x1, body.y1]; }
  else if (measured && Array.isArray(measured.bounds) && measured.bounds.length === 2) {
    lo = measured.bounds[0].slice(0, 2); hi = measured.bounds[1].slice(0, 2);
  } else return null;
  const cx = h.at[0], cy = h.at[1];
  return Math.min(cx - lo[0] - h.d / 2, hi[0] - cx - h.d / 2, cy - lo[1] - h.d / 2, hi[1] - cy - h.d / 2);
}

function textOf(brief, contract, recipe) {
  return [brief || "", JSON.stringify(contract || {}), JSON.stringify(recipe || {})].join(" ");
}

function bearingInfo(recipe, text) {
  const hits = [];
  const re = /\b(6\d{3})\b/g;
  let m;
  while ((m = re.exec(text))) if (!hits.includes(m[1])) hits.push(m[1]);
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];
  for (const st of steps) {
    const p = (st && st.p) || {};
    const name = p.bearing || p.designation || (st && st.type === "bearing" ? p.name : null);
    if (name && !hits.includes(String(name))) hits.push(String(name));
  }
  return hits;
}

function gearSpec(recipe, brief, contract) {
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];
  for (const st of steps) {
    const p = (st && st.p) || {};
    const m = num(p.m) ?? num(p.module);
    const z = num(p.z) ?? num(p.teeth) ?? num(p.n);
    if (m != null && z != null) return { m, z, od: num(p.od) ?? num(p.tip_diameter) ?? num(p.da) };
  }
  const blob = [brief || "", JSON.stringify(contract || {}), JSON.stringify(recipe || {})].join(" ");
  const g = blob.match(/module\s*([0-9]+(?:\.[0-9]+)?)\s*[,; ]\s*(?:z\s*=?\s*)?([0-9]+)\s*(?:teeth|gigi|t)/i)
    || blob.match(/m\s*=?\s*([0-9]+(?:\.[0-9]+)?)\s*[,; ]\s*z\s*=?\s*([0-9]+)/i);
  if (g) return { m: Number(g[1]), z: Number(g[2]), od: null };
  return null;
}

/* ---------------------------------------------------------------- pre-build sanity */

export function sanityPre(recipe, opts = {}) {
  const brief = opts.brief || "";
  const contract = opts.contract || null;
  const rows = [];
  const body = bodyOf(recipe);
  const holes = holesOf(recipe, null);
  const steps = Array.isArray(recipe && recipe.steps) ? recipe.steps : [];

  // 5. a feature larger than its parent is refused before the kernel (brief 27, 33)
  if (body && holes.length) {
    const minParent = Math.min(body.w, body.h);
    let worst = null;
    for (const h of holes) {
      const out = Math.min(h.at[0] - body.x0 + h.d / 2, body.x1 - h.at[0] + h.d / 2,
                           h.at[1] - body.y0 + h.d / 2, body.y1 - h.at[1] + h.d / 2);
      if (h.d > minParent || out <= 0) { worst = { d: h.d, parent: minParent }; break; }
    }
    rows.push(worst
      ? makeRow("sanity:feature_parent", "feature fits inside parent", "conflict",
        { measured: worst.d, limit: worst.parent, comparison: "feature size <= parent size", origin: "computed",
          reason: "a hole is larger than or outside its parent body; the recipe cannot be built as asked" }, brief)
      : makeRow("sanity:feature_parent", "feature fits inside parent", "pass",
        { measured: Math.max(...holes.map((h) => h.d)), limit: minParent, comparison: "feature size <= parent size", origin: "computed" }, brief));
  } else {
    rows.push(makeRow("sanity:feature_parent", "feature fits inside parent", "not_checked",
      { origin: "computed", comparison: "feature size <= parent size", reason: "no hole and parent body could be read from the recipe" }, brief));
  }

  // 2. hole edge distance: <= 0 conflict (brief 32); below EN 1993-1-8 1.2*d0 warning (brief 36)
  if (holes.length && body) {
    let worst = null;
    for (const h of holes) {
      const e = edgeOfHole(h, body, null);
      if (e == null) continue;
      const lim = 1.2 * h.d;
      if (!worst || e - lim < worst.e - worst.lim) worst = { e, lim, d: h.d };
    }
    if (worst) {
      const state = worst.e <= 0 ? "conflict" : worst.e < worst.lim ? "warning" : "pass";
      rows.push(makeRow("sanity:hole_edge", "bolt hole edge distance", state,
        { measured: worst.e, limit: worst.lim, comparison: "edge distance >= 1.2 * hole diameter",
          origin: "standard:EN 1993-1-8", source: SOURCES.edge,
          reason: state === "conflict" ? "the hole leaves no material to its edge"
            : state === "warning" ? "edge distance is below the standard's minimum" : null }, brief));
    }
  } else {
    rows.push(makeRow("sanity:hole_edge", "bolt hole edge distance", "not_checked",
      { origin: "standard:EN 1993-1-8", comparison: "edge distance >= 1.2 * hole diameter",
        reason: "no hole could be read from the recipe", source: SOURCES.edge }, brief));
  }

  // 3. pocket through (brief 28): a cut or blind pocket as deep as the body breaks through
  const cuts = steps.filter((s) => s && ["cut", "pocket"].includes(s.type));
  if (cuts.length && body) {
    let worst = null;
    for (const c of cuts) {
      const p = c.p || {};
      const depth = num(p.depth) ?? num(p.d);
      if (depth == null) continue;
      if (!worst || depth > worst.depth) worst = { depth };
    }
    if (worst) {
      const state = weakest(worst.depth, body.z);
      rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", state,
        { measured: worst.depth, limit: body.z, comparison: "pocket depth < body thickness", origin: "computed",
          reason: worst.depth <= 0 ? "pocket depth is not positive"
            : state === "conflict" ? "the pocket is as deep as the body and breaks through" : null }, brief));
    } else rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", "not_checked",
      { origin: "computed", comparison: "pocket depth < body thickness", reason: "cut has no readable depth" }, brief));
  } else {
    rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", "not_checked",
      { origin: "computed", comparison: "pocket depth < body thickness", reason: "no pocket or cut in the recipe" }, brief));
  }

  // 4. wall or cavity negative (brief 30, 34)
  const wallStep = steps.find((s) => s && s.type === "wall");
  let bad = null;
  for (const s of steps) {
    if (!s) continue;
    const p = s.p || {};
    const keys = s.type === "wall" ? ["t", "thickness", "wall", "d", "w", "h"] : ["d", "w", "h"];
    for (const k of keys) if (p[k] != null && num(p[k]) != null && num(p[k]) <= 0) { bad = { v: num(p[k]) }; break; }
    if (bad) break;
  }
  rows.push(makeRow("sanity:wall_positive", "wall and cavity stay positive", bad ? "conflict" : "pass",
    { measured: bad ? bad.v : 1, limit: 0, comparison: "wall thickness > 0", origin: "computed",
      reason: bad ? "a wall or cavity size is negative or zero" : null }, brief));
  void wallStep;

  // 6a. bearing catalogue cross-check (6209 d 45, D 85, B 19, with source); bore housing vs bearing D
  const text = textOf(brief, contract, recipe);
  const bearings = bearingInfo(recipe, text);
  for (const name of bearings) {
    const b = BEARING_CATALOG[name];
    if (!b) {
      rows.push(makeRow("sanity:catalog_bearing", `bearing ${name} in catalog`, "warning",
        { measured: null, limit: null, comparison: "designation found in catalog",
          origin: `catalog:bearing ${name}`, reason: `bearing ${name} is not in the catalog`,
          source: "physics/catalog.py BEARINGS" }, brief));
      continue;
    }
    rows.push(makeRow("sanity:catalog_bearing", `bearing ${name} in catalog`, "pass",
      { measured: b.D, limit: b.D, comparison: "bearing outer diameter from catalog",
        origin: `catalog:bearing ${name}`, source: b.source }, brief));
    const seat = holes.slice().sort((a, c) => c.d - a.d)[0];
    if (seat) {
      const ok = Math.abs(seat.d - b.D) <= 0.05;
      rows.push(makeRow("sanity:bearing_bore", `housing bore accepts bearing ${name}`, ok ? "pass" : "conflict",
        { measured: seat.d, limit: b.D, comparison: "housing bore == bearing outer diameter D",
          origin: `catalog:bearing ${name}`, source: b.source,
          reason: ok ? null : `housing bore does not match bearing ${name} outer diameter D from the catalog` }, brief));
    } else if (body) {
      rows.push(makeRow("sanity:bearing_bore", `housing bore accepts bearing ${name}`, "not_checked",
        { origin: `catalog:bearing ${name}`, comparison: "housing bore == bearing outer diameter D",
          reason: "no housing bore hole in the recipe", source: b.source }, brief));
    }
  }

  // 6b. gear: m*z and m*(z+2) (brief 35)
  const g = gearSpec(recipe, brief, contract);
  if (g) {
    const pitch = g.m * g.z, tip = g.m * (g.z + 2);
    const ok = g.od == null || Math.abs(g.od - tip) <= 0.5;
    rows.push(makeRow("sanity:gear_tip", "gear tip diameter", ok ? "pass" : "conflict",
      { measured: pitch, limit: tip, comparison: "pitch diameter m*z; tip diameter m*(z+2)",
        origin: "computed", reason: ok ? null : `stated outside diameter does not equal m*(z+2) = ${tip}` }, brief));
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
  const ax = String(h.axis || 'z').toLowerCase();
  const idx = ax === 'x' ? [1, 2] : ax === 'y' ? [0, 2] : [0, 1];
  const d = num(h.diameter) ?? num(h.d);
  if (d == null) return null;
  const out = [];
  for (const i of idx) {
    const v = num(c[i]);
    if (v == null) return null;
    out.push(v - b[0][i] - d / 2, b[1][i] - v - d / 2);
  }
  return Math.min(...out);
}

/* ---------------------------------------------------------------- post-build sanity (kernel measurement) */

export function sanityPost(measured, opts = {}) {
  const brief = opts.brief || "";
  const recipe = opts.recipe || {};
  const rows = [];
  const m = measured || {};
  const solids = Array.isArray(m.solids) ? m.solids : (num(m.solid_count) != null ? Array(Number(m.solid_count)).fill(1) : null);

  // 1. body count: one part is one body (brief 31)
  if (solids) {
    const n = solids.length;
    rows.push(makeRow("sanity:body_count", "part is one body", n === 1 ? "pass" : "conflict",
      { measured: n, limit: 1, unit: "bodies", comparison: "number of bodies == 1", origin: "computed",
        reason: n === 1 ? null : `the kernel measured ${n} separate bodies; the part must be one body` }, brief));
  } else {
    rows.push(makeRow("sanity:body_count", "part is one body", "not_checked",
      { unit: "bodies", origin: "computed", comparison: "number of bodies == 1",
        reason: "the kernel measurement did not report separate solids" }, brief));
  }

  // 4. negative wall or cavity after build
  const vol = num(m.volume);
  if (vol != null) {
    rows.push(makeRow("sanity:wall_positive", "wall and cavity stay positive", vol > 0 ? "pass" : "conflict",
      { measured: vol, limit: 0, unit: "mm3", comparison: "volume > 0", origin: "computed",
        reason: vol > 0 ? null : "the built shape has no material or negative volume" }, brief));
  } else {
    rows.push(makeRow("sanity:wall_positive", "wall and cavity stay positive", "not_checked",
      { unit: "mm3", origin: "computed", comparison: "volume > 0", reason: "the kernel measurement has no volume" }, brief));
  }

  // 2. hole edge distance from measured cylinders and bounds (brief 32, 36)
  const holes = (Array.isArray(m.cylinders) ? m.cylinders : []).filter(
    (c) => c && String(c.kind || "").toLowerCase() === "hole" && num(c.diameter) != null);
  const hs = holes.length
    ? holes.map((c) => ({ d: c.diameter, at: Array.isArray(c.center) ? c.center : [0, 0], center: c.center, axis: c.axis || 'z' }))
    : holesOf(recipe, null);
  if (hs.length && Array.isArray(m.bounds) && m.bounds.length === 2) {
    let worst = null;
    for (const h of hs) {
      const e = edgeOfHolePost(h, m);
      if (e == null) continue;
      const lim = 1.2 * h.d;
      if (!worst || e - lim < worst.e - worst.lim) worst = { e, lim, d: h.d };
    }
    if (worst) {
      const state = worst.e <= 0 ? "conflict" : worst.e < worst.lim ? "warning" : "pass";
      rows.push(makeRow("sanity:hole_edge", "bolt hole edge distance", state,
        { measured: worst.e, limit: worst.lim, comparison: "edge distance >= 1.2 * hole diameter",
          origin: "standard:EN 1993-1-8", source: SOURCES.edge,
          reason: state === "conflict" ? "the built hole leaves no material to its edge"
            : state === "warning" ? "built edge distance is below the standard's minimum" : null }, brief));
    }
  } else {
    rows.push(makeRow("sanity:hole_edge", "bolt hole edge distance", "not_checked",
      { origin: "standard:EN 1993-1-8", comparison: "edge distance >= 1.2 * hole diameter",
        reason: "no built hole and bounds could be measured", source: SOURCES.edge }, brief));
  }

  // 3. pocket through after build: the recipe's cut/pocket depth against the body thickness (pre-build judge
  //    already refuses it before the kernel; this row keeps the post-build report honest and never treats a
  //    through hole or a corner fillet as a pocket).
  const pbody = bodyOf(recipe);
  const pcuts = (Array.isArray(recipe.steps) ? recipe.steps : []).filter((st) => st && ["cut", "pocket"].includes(st.type));
  if (pcuts.length && pbody) {
    let worst = null;
    for (const c of pcuts) {
      const p = c.p || {};
      const depth = num(p.depth) ?? num(p.d);
      if (depth == null) continue;
      if (!worst || depth > worst.depth) worst = { depth };
    }
    if (worst) {
      const state = weakest(worst.depth, pbody.z);
      rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", state,
        { measured: worst.depth, limit: pbody.z, comparison: "pocket depth < body thickness", origin: "computed",
          reason: worst.depth <= 0 ? "pocket depth is not positive"
            : state === "conflict" ? "the pocket is as deep as the body and breaks through" : null }, brief));
    } else {
      rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", "not_checked",
        { origin: "computed", comparison: "pocket depth < body thickness", reason: "cut has no readable depth" }, brief));
    }
  } else {
    rows.push(makeRow("sanity:pocket_through", "pocket does not go through the part", "not_checked",
      { origin: "computed", comparison: "pocket depth < body thickness", reason: "no pocket or cut in the recipe" }, brief));
  }

  // 6b. gear after build
  const g = gearSpec(recipe, brief, opts.contract || null);
  if (g && m.gear && num(m.gear.tip_diameter) != null) {
    const tip = g.m * (g.z + 2);
    const ok = Math.abs(m.gear.tip_diameter - tip) <= 0.5;
    rows.push(makeRow("sanity:gear_tip", "gear tip diameter", ok ? "pass" : "conflict",
      { measured: m.gear.tip_diameter, limit: tip, comparison: "measured tip diameter == m*(z+2)",
        origin: "computed", reason: ok ? null : "measured gear tip diameter does not equal m*(z+2)" }, brief));
  }

  return rows;
}

export function sanity(phase, opts = {}) {
  return phase === "post" ? sanityPost(opts.measured, opts) : sanityPre(opts.recipe, opts);
}

const isMain = process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1];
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
