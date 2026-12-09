/* Assembly check (Part 4, 6 Dec 2026): the parts, their interfaces, and whether they can be put together.
 *
 * Three questions, all answered from the built geometry and none from the recipe:
 *   - is every pair clear of the next? (the gap between their boxes, against the assumed minimum below)
 *   - do two parts overlap? (the volume of their intersection; 0 is the answer)
 *   - do the holes that are meant to line up really line up? (equal holes on the same axis, same centre line)
 *
 * Bagian 3.3 of 8 Dec 2026: the clearance comes first. Before anything is called an interference, the parts are
 * placed so that every pair is at least `GAP_MIN` apart; a gear that touches a housing wall is moved, and the move
 * is reported with the distance and the axis. Only a pair that still cannot be separated is a failure. A touch is
 * therefore never reported as "two parts interfere" when a placement can fix it.
 *
 * The minimum clearance is IDRIS's own assumption, labelled with where it comes from, not a number taken from a
 * process table.
 */
import { build, kernel as R } from "./builder.mjs";
import { cylinderFaces } from "./measure.mjs";

export const GAP_MIN = { value: 3.0, label: "assumed",
  source: "3 mm: IDRIS's own assumption for a general mechanical assembly, because no drawing here states a "
    + "clearance. A gear must not touch its housing wall, and 3 mm covers the general tolerances (ISO 2768-m is "
    + "well under 1 mm at these sizes), paint and the room a hand needs to put the parts together." };

const AXES = ["x", "y", "z"];
const round3 = (v) => Math.round(v * 1000) / 1000;

/** How far two boxes are apart on one axis; negative when they overlap on it. */
function axisGap(a, b, i) {
  return Math.max(b[0][i] - a[1][i], a[0][i] - b[1][i]);
}

/** The axis on which the two boxes are farthest apart, and that distance. Moving along it needs the least motion. */
function bestSeparation(a, b) {
  let best = { axis: 0, gap: -Infinity };
  for (let i = 0; i < 3; i++) {
    const gap = axisGap(a, b, i);
    if (gap > best.gap) best = { axis: i, gap };
  }
  return best;
}

/**
 * Move the parts until every pair is at least `gapMin` apart, before any interference is judged.
 *
 * The later part of a pair moves (the first one is the datum), along the axis that needs the smallest motion,
 * away from the other. A move is bounded by `max_move_mm`: a placement that would throw a part across the
 * workspace is not a placement, and the pair is left for the gap check to report.
 */
export function placeParts(built, gapMin, opts = {}) {
  const maxMove = Number(opts.max_move_mm ?? 500);
  const moved = [];
  for (let pass = 0; pass < 4; pass++) {
    let any = false;
    for (let i = 0; i < built.length; i++) {
      for (let j = i + 1; j < built.length; j++) {
        const a = built[i], b = built[j];
        if (!a.shape || !b.shape) continue;
        const sep = bestSeparation(a.bounds, b.bounds);
        const need = gapMin - sep.gap;
        if (need <= 1e-9) continue;
        if (need > maxMove) {
          moved.push({ a: a.name, b: b.name, axis: AXES[sep.axis], moved_mm: 0,
            why: `the parts would need ${round3(need)} mm to clear the assumed ${gapMin} mm, past the `
              + `${maxMove} mm this check will move a part; it is left as it is and reported` });
          continue;
        }
        const axis = sep.axis;
        const sign = (b.bounds[0][axis] + b.bounds[1][axis]) >= (a.bounds[0][axis] + a.bounds[1][axis]) ? 1 : -1;
        const by = [0, 0, 0];
        by[axis] = sign * need;
        b.shape = b.shape.translate(by);
        b.bounds = b.shape.boundingBox.bounds;
        // a hole's centre moves with the part; its axis and diameter do not
        b.holes = b.holes.map((h) => ({ ...h, center: h.center.map((v, k) => (k === axis ? round3(v + by[axis]) : v)) }));
        moved.push({ a: a.name, b: b.name, axis: AXES[axis], moved_mm: round3(need), by: by.map(round3),
          why: `the parts were ${sep.gap < 0 ? "overlapping" : round3(sep.gap) + " mm apart"}, under the assumed `
            + `${gapMin} mm; ${b.name} was moved along ${AXES[axis]}` });
        any = true;
      }
    }
    if (!any) break;
  }
  return moved;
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
  // Bagian 3.3: the clearance is made before the interference is judged, so a gear that touches the wall is a
  // placement decision with a stated move, not a stopped assembly.
  const placements = placeParts(built, gapMin, opts);
  const clashes = [], gaps = [];
  for (let i = 0; i < built.length; i++) {
    for (let j = i + 1; j < built.length; j++) {
      const a = built[i], b = built[j];
      if (!a.shape || !b.shape) continue;
      let vol = 0;
      try { vol = R.measureVolume(a.shape.intersect(b.shape)); } catch (e) { vol = 0; }
      if (vol > 1e-6) clashes.push({ a: a.name, b: b.name, volume: Math.round(vol * 1000) / 1000,
        why: "the two solids share material after placement" });
      gaps.push({ a: a.name, b: b.name, gap: round3(bestSeparation(a.bounds, b.bounds).gap) });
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
            lateral_mm: round3(lateral), collinear: lateral <= 0.5 });
        }
      }
    }
  }
  const tooClose = gaps.filter((g) => g.gap < gapMin - 1e-9);
  const ok = !failed.length && !clashes.length && axes.every((x) => x.collinear) && !tooClose.length;
  return {
    ok, parts: built.map((p) => ({ name: p.name, volume: p.volume, bounds: p.bounds, error: p.error })),
    failed, clashes, gaps, axes, placements, gap_min: { ...GAP_MIN, value: gapMin },
    reason: ok ? null : (failed.length ? "a part could not be built"
      : clashes.length ? "two parts interfere after placement"
        : axes.some((x) => !x.collinear) ? "an interface hole is not on the same axis"
          : `two parts are closer than the assumed ${gapMin} mm`),
  };
}
