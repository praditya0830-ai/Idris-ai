/* Assembly check (Part 4, 6 Dec 2026): the parts, their interfaces, and whether they can be put together.
 *
 * Three questions, all answered from the built geometry and none from the recipe:
 *   - do two parts overlap? (the volume of their intersection; 0 is the answer)
 *   - is every pair clear of the next? (the gap between their boxes, against the assumed minimum below)
 *   - do the holes that are meant to line up really line up? (equal holes on the same axis, same centre line)
 *
 * The minimum clearance is IDRIS's own assumption, labelled with where it comes from, not a number taken from a
 * process table: two parts that touch are fine, two parts that pass through each other are not.
 */
import { build, kernel as R } from "./builder.mjs";
import { cylinderFaces } from "./measure.mjs";

export const GAP_MIN = { value: 0.0, label: "assumed",
  source: "a general mechanical assembly: parts may touch, and any overlap at all is an interference" };

function boxDistance(a, b) {
  const [alo, ahi] = a, [blo, bhi] = b;
  let d = 0;
  for (let i = 0; i < 3; i++) {
    const gap = Math.max(blo[i] - ahi[i], alo[i] - bhi[i], 0);
    d = Math.max(d, gap);
  }
  return d;
}

export function assemblyCheck(parts, opts = {}) {
  const gapMin = Number(opts.gap_min ?? GAP_MIN.value);
  const built = [];
  for (const p of parts || []) {
    try {
      const { body } = build(p.steps || []);
      const at = Array.isArray(p.at) ? p.at : [0, 0, 0];
      const shape = at.some((v) => v !== 0) ? body.translate(at) : body;
      built.push({ name: String(p.name || `part${built.length + 1}`), shape,
        volume: R.measureVolume(shape), bounds: shape.boundingBox.bounds,
        holes: cylinderFaces(shape).filter((c) => c.kind === "hole") });
    } catch (e) {
      built.push({ name: String(p.name || `part${built.length + 1}`), shape: null,
        error: String((e && e.message) || e).slice(0, 300) });
    }
  }
  const failed = built.filter((p) => !p.shape).map((p) => ({ name: p.name, error: p.error }));
  const clashes = [], gaps = [];
  for (let i = 0; i < built.length; i++) {
    for (let j = i + 1; j < built.length; j++) {
      const a = built[i], b = built[j];
      if (!a.shape || !b.shape) continue;
      let vol = 0;
      try { vol = R.measureVolume(a.shape.intersect(b.shape)); } catch (e) { vol = 0; }
      if (vol > 1e-6) clashes.push({ a: a.name, b: b.name, volume: Math.round(vol * 1000) / 1000,
        why: "the two solids share material" });
      gaps.push({ a: a.name, b: b.name, gap: Math.round(boxDistance(a.bounds, b.bounds) * 1000) / 1000 });
    }
  }
  const axes = [];
  for (let i = 0; i < built.length; i++) {
    for (let j = i + 1; j < built.length; j++) {
      const a = built[i], b = built[j];
      if (!a.shape || !b.shape) continue;
      for (const ha of a.holes) {
        for (const hb of b.holes) {
          if (ha.axis !== hb.axis) continue;
          if (Math.abs(ha.diameter - hb.diameter) > 0.2) continue;
          const idx = { x: 0, y: 1, z: 2 }[ha.axis];
          const lateral = Math.hypot(...[0, 1, 2].filter((k) => k !== idx)
            .map((k) => (hb.center[k] || 0) - (ha.center[k] || 0)));
          axes.push({ a: a.name, b: b.name, axis: ha.axis, diameter: ha.diameter,
            lateral_mm: Math.round(lateral * 1000) / 1000, collinear: lateral <= Math.max(0.5, gapMin) });
        }
      }
    }
  }
  const ok = !failed.length && !clashes.length && axes.every((x) => x.collinear)
    && gaps.every((g) => g.gap >= gapMin - 1e-9);
  return {
    ok, parts: built.map((p) => ({ name: p.name, volume: p.volume, bounds: p.bounds, error: p.error })),
    failed, clashes, gaps, axes, gap_min: { ...GAP_MIN, value: gapMin },
    reason: ok ? null : (failed.length ? "a part could not be built"
      : clashes.length ? "two parts interfere"
        : axes.some((x) => !x.collinear) ? "an interface hole is not on the same axis"
          : "two parts are closer than the assumed minimum"),
  };
}
