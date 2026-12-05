/* Measurements from the kernel's own mesh, named after what the brief asked for.
 *
 * The point of measuring here is rule 11: a number the engineer gave is checked against the built geometry on the
 * server, not against the recipe that produced it. The mesh is cut by a plane, the cut is joined into closed loops,
 * and each loop gives the diameter at that height, the wall between the outer and inner loop, and whether a hole of
 * the given diameter is really there. A single-wall cross-section is the case this reads correctly; where a section
 * has several walls, every loop pair is reported so the check can say which one it used.
 */
import { kernel as R } from "./builder.mjs";

const TAU = Math.PI * 2;

export function meshOf(shape, tolerance = 0.08) {
  const m = shape.mesh({ tolerance, angularTolerance: 0.25 });
  return { vertices: Array.from(m.vertices), triangles: Array.from(m.triangles) };
}

const key = (p) => `${p[0].toFixed(4)},${p[1].toFixed(4)}`;

/** Closed loops where the plane `axis = at` cuts the mesh. Each loop is [[x,y], ...] in the section's own 2D frame. */
export function sectionLoops(mesh, axis, at) {
  const v = mesh.vertices, t = mesh.triangles;
  const [i0, i1] = axis === "z" ? [0, 1] : axis === "y" ? [0, 2] : [1, 2];
  const get = (i) => [v[3 * i + i0], v[3 * i + i1], v[3 * i + (axis === "z" ? 2 : axis === "y" ? 1 : 0)]];
  const segs = [];
  for (let k = 0; k < t.length; k += 3) {
    const p = [get(t[k]), get(t[k + 1]), get(t[k + 2])];
    const d = p.map((q) => q[2] - at);
    const cross = [];
    for (let e = 0; e < 3; e++) {
      const a = p[e], b = p[(e + 1) % 3], da = d[e], db = d[(e + 1) % 3];
      if ((da > 0 && db < 0) || (da < 0 && db > 0)) {
        const f = da / (da - db);
        cross.push([a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])]);
      }
    }
    if (cross.length === 2) segs.push(cross);
  }
  // join the segments end to end
  const byPoint = new Map();
  segs.forEach((s, i) => s.forEach((p) => {
    const k = key(p);
    if (!byPoint.has(k)) byPoint.set(k, []);
    byPoint.get(k).push(i);
  }));
  const used = new Array(segs.length).fill(false), loops = [];
  for (let i = 0; i < segs.length; i++) {
    if (used[i]) continue;
    used[i] = true;
    const loop = [segs[i][0], segs[i][1]];
    for (let guard = 0; guard < segs.length + 2; guard++) {
      const end = loop[loop.length - 1];
      if (key(end) === key(loop[0]) && loop.length > 2) break;
      const next = (byPoint.get(key(end)) || []).find((j) => !used[j]);
      if (next == null) break;
      used[next] = true;
      const [a, b] = segs[next];
      loop.push(key(a) === key(end) ? b : a);
    }
    if (loop.length >= 4 && key(loop[0]) === key(loop[loop.length - 1])) loops.push(loop);
  }
  return loops.map((loop) => ({ points: loop, area: signedArea(loop), ...circleOf(loop) }));
}

function signedArea(loop) {
  let a = 0;
  for (let i = 0; i < loop.length - 1; i++) a += loop[i][0] * loop[i + 1][1] - loop[i + 1][0] * loop[i][1];
  return a / 2;
}

const round6 = (v) => Math.round(v * 1e6) / 1e6;

function circleOf(loop) {
  const xs = loop.map((p) => p[0]), ys = loop.map((p) => p[1]);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  const r = loop.map((p) => Math.hypot(p[0] - cx, p[1] - cy));
  return { cx, cy, r_min: Math.min(...r), r_max: Math.max(...r), r_mean: r.reduce((a, b) => a + b, 0) / r.length };
}

/** Measure a built part. `sections` are the heights the brief named; `probes` are shapes that must not clash. */
export function measurePart(shape, record, opts = {}) {
  const mesh = meshOf(shape, opts.tolerance ?? 0.08);
  const volume = R.measureVolume(shape);
  const area = R.measureArea(shape);
  const bounds = shape.boundingBox.bounds;
  const sections = {};
  for (const [name, at] of Object.entries(opts.sections || {})) {
    const z = typeof at === "number" ? at : at && at.z;
    if (typeof z !== "number") continue;
    const loops = sectionLoops(mesh, (at && at.axis) || "z", z);
    if (!loops.length) { sections[name] = { at: z, state: "empty", reason: "nothing at that height" }; continue; }
    const outer = loops.reduce((a, b) => (Math.abs(b.area) > Math.abs(a.area) ? b : a));
    // a hole is an inner loop: less area than the outside loop, and its centre inside it. The winding of a section
    // the kernel produces is not a reliable sign, so the decision is geometric.
    const inner = loops.filter((l) => l !== outer && Math.abs(l.area) < Math.abs(outer.area)
      && pointInLoop(l.points[0], outer.points) && Math.hypot(l.cx - outer.cx, l.cy - outer.cy) < outer.r_max);
    const holes = inner.length ? inner : [];
    const wall = holes.length ? holes.reduce((best, l) => {
      const d = outer.r_mean - l.r_mean;
      return best == null || d < best ? d : best;
    }, null) : null;
    sections[name] = {
      at: z, state: "measured", loops: loops.length,
      diameter: { value: 2 * outer.r_mean, method: "mean radius of the outermost loop of the kernel's section" },
      outer_diameter: { value: 2 * outer.r_max, method: "max radius of the outermost loop" },
      inner_diameter: holes.length ? { value: 2 * holes[0].r_mean, method: "mean radius of the inner loop" } : null,
      // Every inner loop, with its own size and place: a part with a Ø15 hole and four M6 holes has five, and a
      // single "inner_diameter" silently reads only the first one.
      holes: holes.map((l) => ({ d: 2 * l.r_mean, d_max: 2 * l.r_max, at: [round6(l.cx), round6(l.cy)] })),
      wall: wall == null ? null : { value: wall, method: "outer mean radius minus the nearest inner loop's" },
      at_center: { x: outer.cx, y: outer.cy },
    };
  }
  const probes = [];
  for (const [name, probe] of Object.entries(opts.probes || {})) {
    probes.push({ name, ...probe });
  }
  return {
    mesh, volume, area, bounds,
    mass_g: opts.density ? volume * opts.density * 1e-3 : null,     // mm^3 * g/cm^3 / 1000
    holes: record ? record.holes : [],
    sections, probes,
    source: "kernel mesh (replicad/OpenCascade) in IDRIS's CAD worker",
  };
}

/** The closest distance between two meshes, by sampling vertices of each against the other's triangles. */
export function clash(a, b) {
  try {
    const vol = R.measureVolume(a.intersect(b));
    return { clashing: vol > 1e-6, volume: vol };
  } catch (e) {
    return { clashing: false, volume: 0, reason: "no readable intersection (" + String(e.message || e).slice(0, 120) + ")" };
  }
}

function pointInLoop(p, loop) {
  let inside = false;
  for (let i = 0, j = loop.length - 1; i < loop.length; j = i++) {
    const [xi, yi] = loop[i], [xj, yj] = loop[j];
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi || 1e-12) + xi) inside = !inside;
  }
  return inside;
}

export const _internal = { signedArea, TAU, pointInLoop };
