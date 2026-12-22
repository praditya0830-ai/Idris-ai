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
    // S3-1 of 15 Dec 2026: separate solids of the built mesh, so sanity can count bodies without a second mesh.
    solids: meshSolids(mesh),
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

/* ---------------------------------------------------------------- faces, holes and the material a cut removed
 *
 * Part 3 of the 6 Dec 2026 order. The section measure above reads the wall and the diameter at one height; that is
 * not enough to check "an L bracket", "a keyway" or "8 holes on a Ø95 PCD". These functions read the built faces:
 *
 *   faces     every cylindrical face: diameter, axis, centre, and whether it is a hole or a boss. The kind is
 *             decided by probing the point on the face's own axis (material there = a boss). Face orientation is
 *             not used: in the 5 Dec test it was wrong for an extruded sketch.
 *   planes    every flat face: centre, normal, area, and the angle between each pair (a bend is two planes at an
 *             angle; an L bracket is two large planes at 90 degrees).
 *   holes     hole counts per diameter, and for a ring of equal holes the bolt circle and its angular spacing.
 *   removed   the material a cut took away, as boxes: the complement of the solid inside its own bounding box,
 *             scanned in 1 mm columns along z. A pocket that does not reach the outside is `enclosed`; a keyway or
 *             a slot that opens to the outside is not, and its box is narrower than the part in two directions.
 */

function hasMaterial(shape, p, s = 0.2) {
  try {
    const box = R.makeBaseBox(s, s, s).translate([p[0] - s / 2, p[1] - s / 2, p[2] - s / 2]);
    return R.measureVolume(shape.intersect(box)) > 1e-9;
  } catch (e) {
    return false;
  }
}

const round = (v, n = 4) => Math.round(v * 10 ** n) / 10 ** n;

const pt = (p) => (Array.isArray(p) ? p : [p.x ?? 0, p.y ?? 0, p.z ?? 0]);
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

/** The radius and the plane normal of a circular edge, from three points on it. */
function circleRadius(edge) {
  try {
    const a = pt(edge.pointAt(0)), b = pt(edge.pointAt(0.3)), c = pt(edge.pointAt(0.7));
    const ab = dist(a, b), bc = dist(b, c), ca = dist(c, a);
    const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
    const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
    const cx = uy * vz - uz * vy, cy = uz * vx - ux * vz, cz = ux * vy - uy * vx;
    const twiceArea = Math.hypot(cx, cy, cz);
    if (twiceArea < 1e-9) return null;
    const r = (ab * bc * ca) / (2 * twiceArea);
    if (!(Number.isFinite(r) && r > 1e-6)) return null;
    return { r, normal: [cx / twiceArea, cy / twiceArea, cz / twiceArea] };
  } catch (e) {
    return null;
  }
}

/** true when the cylinder face is convex (a boss), false when concave (a hole), null when it cannot be read:
 *  the face normal at a point on the face, against the direction from the cylinder axis to that point. */
function convexByNormal(f) {
  const OC = typeof R.getOC === "function" ? R.getOC() : null;
  if (!OC) return null;
  const ad = new OC.BRepAdaptor_Surface(f.wrapped, false), cyl = ad.Cylinder(), ax = cyl.Axis(), loc = ax.Location(), dir = ax.Direction();
  try {
    const d = [dir.X(), dir.Y(), dir.Z()], p = f.pointOnSurface(0.5, 0.5), n = f.normalAt(p);
    const P = pt(p), N = pt(n);
    const px = P[0] - loc.X(), py = P[1] - loc.Y(), pz = P[2] - loc.Z(), al = px * d[0] + py * d[1] + pz * d[2];
    const rad = [px - al * d[0], py - al * d[1], pz - al * d[2]], rl = Math.hypot(...rad);
    if (!(rl > 1e-9)) return null;
    const dot = (N[0] * rad[0] + N[1] * rad[1] + N[2] * rad[2]) / rl;
    if (Math.abs(dot) < 1e-6) return null;
    return dot > 0;
  } finally { ad.delete(); cyl.delete(); ax.delete(); loc.delete(); dir.delete(); }
}

/** Every cylindrical face of the built shape, with the face normal (fallback: an axis probe) that says hole or boss. */
export function cylinderFaces(shape) {
  const out = [];
  for (const f of shape.faces || []) {
    if (String(f.geomType) !== "CYLINDRE") continue;
    const b = f.boundingBox.bounds;
    const ext = [b[1][0] - b[0][0], b[1][1] - b[0][1], b[1][2] - b[0][2]];
    let axisIdx = ext.indexOf(Math.max(...ext));
    const perp = [0, 1, 2].filter((i) => i !== axisIdx).map((i) => ext[i]);
    const d_bbox = Math.max(...perp);
    let area = null;
    try { area = R.measureArea(f); } catch (e) { area = null; }
    const h = ext[axisIdx];
    const d_area = area && h > 1e-9 ? area / (Math.PI * h) : null;        // area of a full cylinder = pi d h
    // A quarter-round corner's bbox is r x r, so its longest side is r, not 2r. The circular edges of the face
    // carry the radius itself, so they are read first; the bbox and the area are only fallbacks.
    const circles = (f.edges || []).filter((e) => String(e.geomType) === "CIRCLE")
      .map(circleRadius).filter((r) => r != null);
    const radii = circles.map((c) => c.r).sort((x, y) => x - y);
    const r_edge = radii.length ? radii[Math.floor(radii.length / 2)] : null;
    // The axis is the circle's plane normal, not the longest side of a box: a Ø10 hole through a 10 mm plate has
    // three equal box sides, and guessing x there would put every interface hole on the wrong axis.
    if (circles.length) {
      const n = circles[0].normal.map((v) => Math.abs(v));
      axisIdx = n.indexOf(Math.max(...n));
    }
    const mid = [(b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2, (b[0][2] + b[1][2]) / 2];
    /* 22 Dec 2026 (uji-100 brief 38): a hub Ø40 with a Ø12 bore from the top and a Ø14 bore from the bottom, 25 deep
       each, has no material at its axis mid-point (the two bores meet there), so the axis probe called the OUTSIDE
       of the hub a Ø40 hole and the edge check said "no material left". The face itself says which side the
       material is on: its outward normal points toward the axis for a hole and away from it for a boss (the Studio
       reads it this way too). The probe stays only as the fallback when the surface cannot be read. */
    let boss = null;
    try { boss = convexByNormal(f); } catch (e) { boss = null; }
    if (boss == null) boss = hasMaterial(shape, mid);
    out.push({
      axis: ["x", "y", "z"][axisIdx],
      center: [round(mid[0]), round(mid[1]), round(mid[2])],
      diameter: round(r_edge != null ? 2 * r_edge : d_bbox, 3),
      radius: r_edge == null ? null : round(r_edge, 4),
      radius_method: r_edge != null ? "circle through three points on the face's circular edge" : "face bounding box across the axis",
      diameter_from_bbox: round(d_bbox, 3),
      diameter_from_area: d_area == null ? null : round(d_area, 3),
      length: round(h, 3),
      kind: boss ? "convex" : "hole",
      method: "diameter from the face's circular edge; kind from the face normal against the axis (point probe only if unreadable)",
      area: area == null ? null : round(area, 3),
    });
  }
  return out;
}

/** Every flat face, with its normal; and every pair of large faces with the angle between them. */
export function planeFaces(shape, minArea = 0) {
  const rows = [];
  for (const f of shape.faces || []) {
    if (String(f.geomType) !== "PLANE") continue;
    let area = 0, n = null, c = null;
    try {
      area = R.measureArea(f);
      c = f.center;
      n = f.normalAt(Array.isArray(c) ? c : [c.x, c.y, c.z]);
    } catch (e) { continue; }
    const nn = Array.isArray(n) ? n : [n.x, n.y, n.z];
    const len = Math.hypot(nn[0], nn[1], nn[2]) || 1;
    rows.push({
      center: [round(c.x ?? c[0], 3), round(c.y ?? c[1], 3), round(c.z ?? c[2], 3)],
      normal: [round(nn[0] / len, 4), round(nn[1] / len, 4), round(nn[2] / len, 4)],
      area: round(area, 3),
    });
  }
  const angles = [];
  for (let i = 0; i < rows.length; i++) {
    for (let j = i + 1; j < rows.length; j++) {
      if (rows[i].area < minArea || rows[j].area < minArea) continue;
      let dot = 0;
      for (let k = 0; k < 3; k++) dot += rows[i].normal[k] * rows[j].normal[k];
      const deg = (Math.acos(Math.max(-1, Math.min(1, dot))) * 180) / Math.PI;
      angles.push({ a: i, b: j, angle_deg: round(deg, 2), area_a: rows[i].area, area_b: rows[j].area });
    }
  }
  return { planes: rows, angles };
}

/** Hole counts per diameter, and the bolt circle when equal holes sit on one circle. */
export function holePatterns(cylinders, tol = 0.2) {
  const holes = (cylinders || []).filter((c) => c.kind === "hole");
  const byD = [];
  for (const h of holes) {
    const row = byD.find((r) => Math.abs(r.diameter - h.diameter) <= tol);
    if (row) row.count += 1;
    else byD.push({ diameter: h.diameter, count: 1 });
  }
  const circles = [];
  for (const row of byD) {
    const same = holes.filter((h) => Math.abs(h.diameter - row.diameter) <= tol);
    if (same.length < 3) continue;
    const cx = same.reduce((a, h) => a + h.center[0], 0) / same.length;
    const cy = same.reduce((a, h) => a + h.center[1], 0) / same.length;
    const radii = same.map((h) => Math.hypot(h.center[0] - cx, h.center[1] - cy));
    const mean = radii.reduce((a, b) => a + b, 0) / radii.length;
    if (mean < 1e-6 || radii.some((r) => Math.abs(r - mean) > 0.02 * mean + 0.05)) continue;
    const angles = same.map((h) => (Math.atan2(h.center[1] - cy, h.center[0] - cx) * 180) / Math.PI)
      .map((a) => (a + 360) % 360).sort((a, b) => a - b);
    const gaps = angles.map((a, i) => round(((angles[(i + 1) % angles.length] - a + 360) % 360) || 360, 2));
    const even = gaps.every((g) => Math.abs(g - 360 / same.length) <= Math.max(1.5, 0.02 * (360 / same.length)));
    circles.push({ count: same.length, diameter: row.diameter, pcd: round(2 * mean, 3), center: [round(cx, 3), round(cy, 3)],
                   spacing_deg: round(360 / same.length, 3), even, gaps, method: "centroid of the equal holes, then their radii and angles" });
  }
  byD.sort((a, b) => b.count - a.count || a.diameter - b.diameter);
  return { holes, counts: byD, circles };
}

/* Ray/triangle (Möller–Trumbore) along +z: the intervals of material in one column. */
function columnIntervals(mesh, ox, oy, z0) {
  const v = mesh.vertices, t = mesh.triangles, hits = [];
  for (let k = 0; k < t.length; k += 3) {
    const a = 3 * t[k], b = 3 * t[k + 1], c = 3 * t[k + 2];
    const ax = v[a], ay = v[a + 1], az = v[a + 2];
    const e1x = v[b] - ax, e1y = v[b + 1] - ay, e1z = v[b + 2] - az;
    const e2x = v[c] - ax, e2y = v[c + 1] - ay, e2z = v[c + 2] - az;
    // direction (0, 0, 1): p = d x e2 = (-e2y, e2x, 0)
    const det = -e1x * e2y + e1y * e2x;
    if (Math.abs(det) < 1e-12) continue;
    const inv = 1 / det;
    const tx = ox - ax, ty = oy - ay, tz = z0 - az;
    const u = (-tx * e2y + ty * e2x) * inv;
    if (u < 0 || u > 1) continue;
    const qx = ty * e1z - tz * e1y, qy = tz * e1x - tx * e1z, qz = tx * e1y - ty * e1x;
    const vv = qz * inv;
    if (vv < 0 || u + vv > 1) continue;
    const tt = (qx * e2x + qy * e2y + qz * e2z) * inv;
    hits.push(z0 + tt);
  }
  hits.sort((p, q) => p - q);
  const spans = [];
  for (let i = 0; i + 1 < hits.length; i += 2) if (hits[i + 1] - hits[i] > 1e-6) spans.push([hits[i], hits[i + 1]]);
  return spans;
}

/** The round stock a turned part was cut from: the outer cylinder's own diameter and length.
 *
 * The plain bbox complement below cannot read a keyway on a round shaft: the four empty corners of the box are
 * outside the shaft from the start, so the keyway joins them and both lose their size. The stock is the shape the
 * machinist starts from (a cylinder), and what the cut took away is the stock minus the built part.
 */
function stockCylinder(cylinders, bounds) {
  if (!Array.isArray(bounds) || bounds.length !== 2) return null;
  const [lo, hi] = bounds;
  const ext = [hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]];
  const i = ext.indexOf(Math.max(...ext));
  const across = [0, 1, 2].filter((k) => k !== i);
  const want = Math.max(ext[across[0]], ext[across[1]]);
  const axis = ["x", "y", "z"][i];
  const face = (cylinders || []).find((c) => c.kind === "convex" && c.axis === axis
    && Math.abs(Number(c.diameter) - want) <= Math.max(0.5, 0.02 * want)
    && Math.abs(Number(c.length) - ext[i]) <= Math.max(0.5, 0.02 * ext[i]));
  if (!face || !Array.isArray(face.center)) return null;
  const start = [face.center[0], face.center[1], face.center[2]];
  start[i] -= ext[i] / 2;
  const dir = [0, 0, 0];
  dir[i] = 1;
  return R.makeCylinder(want / 2, ext[i], start, dir);
}

/** The separate solids of one mesh, each with the box its own vertices give and its own volume.
 *
 * A boolean result's `boundingBox` can come back shifted by half a box (seen on a keyway on a O50.8 shaft),
 * while the mesh vertices are in the part's own coordinates. The mesh is also already needed for the volume.
 */
export function meshSolids(mesh) {
  const v = mesh.vertices, t = mesh.triangles;
  if (!v || !t || !t.length) return [];
  const keyOf = (i) => `${v[3 * i].toFixed(3)},${v[3 * i + 1].toFixed(3)},${v[3 * i + 2].toFixed(3)}`;
  const parent = new Map();
  const find = (x) => {
    let p = x;
    while (parent.get(p) !== p) p = parent.get(p);
    return p;
  };
  const union = (a, b) => {
    const ra = find(a), rb = find(b);
    if (ra !== rb) parent.set(ra, rb);
  };
  for (let k = 0; k < t.length; k += 3) {
    const keys = [keyOf(t[k]), keyOf(t[k + 1]), keyOf(t[k + 2])];
    for (const key of keys) if (!parent.has(key)) parent.set(key, key);
    union(keys[0], keys[1]);
    union(keys[1], keys[2]);
  }
  const groups = new Map();
  for (let k = 0; k < t.length; k += 3) {
    const root = find(keyOf(t[k]));
    if (!groups.has(root)) groups.set(root, { lo: [Infinity, Infinity, Infinity], hi: [-Infinity, -Infinity, -Infinity], volume: 0 });
    const g = groups.get(root);
    const a = [v[3 * t[k]], v[3 * t[k] + 1], v[3 * t[k] + 2]];
    const b = [v[3 * t[k + 1]], v[3 * t[k + 1] + 1], v[3 * t[k + 1] + 2]];
    const c = [v[3 * t[k + 2]], v[3 * t[k + 2] + 1], v[3 * t[k + 2] + 2]];
    for (const p of [a, b, c]) for (let i = 0; i < 3; i++) { g.lo[i] = Math.min(g.lo[i], p[i]); g.hi[i] = Math.max(g.hi[i], p[i]); }
    // signed volume of the tetrahedron (origin, a, b, c), summed by the divergence theorem
    g.volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
      + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6;
  }
  return [...groups.values()].map((g) => ({ bbox: [g.lo.map((x) => round(x, 3)), g.hi.map((x) => round(x, 3))],
    size: [round(g.hi[0] - g.lo[0], 3), round(g.hi[1] - g.lo[1], 3), round(g.hi[2] - g.lo[2], 3)],
    volume: round(Math.abs(g.volume), 3) })).filter((b) => b.volume > 1e-3).sort((a, b) => b.volume - a.volume);
}

/** What a cut removed from the round stock, as boxes. A block here is open by construction. */
export function stockRemoved(shape, cylinders, bounds, opts = {}) {
  const stock = stockCylinder(cylinders, bounds);
  if (!stock || !shape) return [];
  let left = null;
  try { left = stock.cut(shape); } catch (e) { return []; }
  if (!(R.measureVolume(left) > 1e-6)) return [];
  const mesh = meshOf(left, opts.tolerance ?? 0.1);
  return meshSolids(mesh).map((b) => ({ ...b, open: true, enclosed: false, stock: true,
    step: null, method: "the round stock minus the built part: the material the cut removed from the outside "
      + "surface, sized by the mesh vertices of the leftover solid" }));
}

/** The material a cut removed, inside the part's own bounding box, as connected boxes. */
export function removedBlocks(mesh, bounds, opts = {}) {
  if (!mesh || !mesh.triangles || !mesh.triangles.length) return [];
  const [lo, hi] = bounds;
  const sx = hi[0] - lo[0], sy = hi[1] - lo[1], sz = hi[2] - lo[2];
  if (!(sx > 0 && sy > 0 && sz > 0)) return [];
  // The column grid is capped so a big flange does not become a million rays; the step is reported with the boxes.
  const budget = Number(opts.columns || 6000);
  const step = Math.max(Number(opts.step || 1), Math.sqrt((sx * sy) / budget));
  const nx = Math.max(1, Math.ceil(sx / step)), ny = Math.max(1, Math.ceil(sy / step));
  const nz = Math.max(1, Math.ceil(sz / step));
  const key = (i, j, k) => `${i},${j},${k}`;
  const cells = new Set();
  for (let i = 0; i < nx; i++) {
    for (let j = 0; j < ny; j++) {
      const x = lo[0] + (i + 0.5) * step, y = lo[1] + (j + 0.5) * step;
      const spans = columnIntervals(mesh, x, y, lo[2] - 1).map(([a, b]) => [Math.max(a, lo[2]), Math.min(b, hi[2])]);
      const solid = new Uint8Array(nz);
      for (const [a, b] of spans) {
        for (let k = 0; k < nz; k++) {
          const z = lo[2] + (k + 0.5) * step;
          if (z >= a && z <= b) solid[k] = 1;
        }
      }
      for (let k = 0; k < nz; k++) if (!solid[k]) cells.add(key(i, j, k));
    }
  }
  const seen = new Set(), out = [];
  const neigh = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]];
  for (const start of cells) {
    if (seen.has(start)) continue;
    const queue = [start];
    seen.add(start);
    const members = [];
    while (queue.length) {
      const cur = queue.pop();
      members.push(cur);
      const [i, j, k] = cur.split(",").map(Number);
      for (const [di, dj, dk] of neigh) {
        const nk = key(i + di, j + dj, k + dk);
        if (cells.has(nk) && !seen.has(nk)) { seen.add(nk); queue.push(nk); }
      }
    }
    let i0 = Infinity, i1 = -Infinity, j0 = Infinity, j1 = -Infinity, k0 = Infinity, k1 = -Infinity, open = false;
    for (const m of members) {
      const [i, j, k] = m.split(",").map(Number);
      i0 = Math.min(i0, i); i1 = Math.max(i1, i);
      j0 = Math.min(j0, j); j1 = Math.max(j1, j);
      k0 = Math.min(k0, k); k1 = Math.max(k1, k);
      if (i === 0 || j === 0 || k === 0 || i === nx - 1 || j === ny - 1 || k === nz - 1) open = true;
    }
    const size = [round((i1 - i0 + 1) * step, 3), round((j1 - j0 + 1) * step, 3), round((k1 - k0 + 1) * step, 3)];
    if (members.length < 2) continue;                       // a single cell of mesh noise is not a cut
    out.push({
      bbox: [[round(lo[0] + i0 * step, 3), round(lo[1] + j0 * step, 3), round(lo[2] + k0 * step, 3)],
             [round(lo[0] + (i1 + 1) * step, 3), round(lo[1] + (j1 + 1) * step, 3), round(lo[2] + (k1 + 1) * step, 3)]],
      size,
      volume: round(members.length * step ** 3, 3),
      open,
      enclosed: !open,
      step: round(step, 3),
      method: "complement of the solid inside its bounding box, scanned in columns along z",
    });
  }
  out.sort((a, b) => b.volume - a.volume);
  return out.slice(0, 30);
}

/* ---------------------------------------------------------------- a gear's teeth
 *
 * Bagian 3.2 of 8 Dec 2026: a gear's tooth count is a size the kernel can read, not a word the recipe claims. The
 * section through the middle of the gear's thickness is a closed outline; the teeth are the parts of that outline
 * that stand further out than the gap between the root circle and the tip circle. Count those runs and you have the
 * count, and the furthest point of each run gives the tip diameter. A plain cylinder or a polygon plate has no such
 * runs and is reported as no gear, never as a gear with zero teeth.
 */
const GEAR_SAMPLES = 1440;

function radiusAt(angle, loop, cx, cy) {
  // the furthest point where the ray from the centre leaves the closed outline, at this angle
  const dx = Math.cos(angle), dy = Math.sin(angle);
  let far = null;
  for (let i = 0; i < loop.length - 1; i++) {
    const [x1, y1] = loop[i], [x2, y2] = loop[i + 1];
    const ex = x2 - x1, ey = y2 - y1;
    const den = dx * ey - dy * ex;
    if (Math.abs(den) < 1e-12) continue;
    const t = ((x1 - cx) * ey - (y1 - cy) * ex) / den;          // along the ray
    const u = ((x1 - cx) * dy - (y1 - cy) * dx) / den;          // 0..1 along the edge
    if (t > 0 && u >= -1e-9 && u <= 1 + 1e-9 && (far == null || t > far)) far = t;
  }
  return far;
}

function quantile(sorted, q) {
  if (!sorted.length) return null;
  const at = (sorted.length - 1) * q;
  const lo = Math.floor(at), hi = Math.ceil(at);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (at - lo);
}

/** Teeth on the gear's mid-thickness section, and the tip diameter the section shows. */
export function gearProfile(mesh, bounds) {
  if (!mesh || !mesh.triangles || !mesh.triangles.length || !bounds) return null;
  const [lo, hi] = bounds;
  const z = (lo[2] + hi[2]) / 2;
  const loops = sectionLoops(mesh, "z", z);
  if (!loops.length) return null;
  const outer = loops.reduce((a, b) => (Math.abs(b.area) > Math.abs(a.area) ? b : a));
  const xs = outer.points.map((p) => p[0]), ys = outer.points.map((p) => p[1]);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  const r = [];
  for (let i = 0; i < GEAR_SAMPLES; i++) {
    const got = radiusAt((i / GEAR_SAMPLES) * TAU, outer.points, cx, cy);
    if (got != null) r.push(got);
  }
  if (r.length < GEAR_SAMPLES * 0.9) return null;
  r.sort((a, b) => a - b);
  const r_min = quantile(r, 0.01), r_max = quantile(r, 0.99);
  // a circle, a rectangle with rounded corners or a plain polygon is not a gear: its outline does not step in and out
  if (!(r_max > 0) || (r_max - r_min) < 0.02 * r_max) return null;
  const threshold = (r_min + r_max) / 2;
  // the samples above are sorted to read the percentiles, so the outline is read again in angular order here
  const run = [];
  for (let i = 0; i < GEAR_SAMPLES; i++) {
    const got = radiusAt((i / GEAR_SAMPLES) * TAU, outer.points, cx, cy);
    run.push(got != null && got > threshold);
  }
  let teeth = 0;
  for (let i = 0; i < GEAR_SAMPLES; i++) if (run[i] && !run[(i - 1 + GEAR_SAMPLES) % GEAR_SAMPLES]) teeth += 1;
  if (teeth < 4) return null;                     // fewer than four is a boss or a keyway, not a gear
  return {
    teeth,
    tip_diameter: round(2 * r_max, 3),
    root_diameter: round(2 * r_min, 3),
    at: round(z, 3),
    method: "protrusions of the outline between the root and tip radius, on the section at the middle of the "
      + "gear's thickness; tip diameter from the furthest point of that outline",
  };
}

/** The whole face read, in one call: what the contract check and the render use. */
export function measureFaces(shape, mesh, opts = {}) {
  const cylinders = cylinderFaces(shape);
  const planes = planeFaces(shape, Number(opts.plane_min_area || 0));
  const patterns = holePatterns(cylinders);
  return {
    cylinders,
    planes: planes.planes,
    angles: planes.angles,
    hole_counts: patterns.counts,
    bolt_circles: patterns.circles,
    // A turned part's stock is a cylinder, so the bbox complement's corner slabs are not cuts at all: when the
    // stock can be read, its leftover is the only removed material reported.
    removed: (() => {
      const stock = stockRemoved(shape, cylinders, shape.boundingBox.bounds, opts.removed || {});
      return stock.length ? stock : removedBlocks(mesh, shape.boundingBox.bounds, opts.removed || {});
    })(),
    // Bagian 3.2: a gear's tooth count and tip diameter, read from the outline at the middle of its thickness
    gear: gearProfile(mesh, shape.boundingBox.bounds),
    source: "kernel faces (replicad/OpenCascade) in IDRIS's CAD worker",
  };
}
