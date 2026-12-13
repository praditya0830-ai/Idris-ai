/* Weldments for the recipe builder (P1c, 13 Dec 2026).
 *
 * Ported from the Studio's own weldment code (`index.html`: WELD_PROFILES, weldArea, weldMemberSolid, weldBeadSolid,
 * weldGussetSolid, weldCorner, weldFaceCorner, weldCutList). The geometry is the Studio's, so a frame built here and
 * the same frame built by hand in the Studio have the same volume, and the cut list comes from the same table.
 *
 * Two numbers on every profile row come from its standard's table: A (mm²) and the mass per metre (kg/m). The kernel
 * builds a SIMPLIFIED section (sharp corners, no root or corner radius), so its area and the table area differ; the
 * difference is reported, never hidden. A size whose A is not in a table that could be read is left out of the list.
 */

export const WELD_PROFILES = {
  'SHS 40x40x3': { kind: 'shs', w: 40, t: 3, src: 'EN 10219-2 SHS 40×40×3', A: 421, mpm: 3.30, tbl: 'EN 10219-2:2019, A 4.21 cm², 3.30 kg/m' },
  'SHS 50x50x3': { kind: 'shs', w: 50, t: 3, src: 'EN 10219-2 SHS 50×50×3', A: 541, mpm: 4.25, tbl: 'EN 10219-2:2019, A 5.41 cm², 4.25 kg/m' },
  'CHS 42.4x3.2': { kind: 'chs', d: 42.4, t: 3.2, src: 'EN 10219-2 CHS 42,4×3,2', A: 394, mpm: 3.09, tbl: 'EN 10219-2:2019, A 3.94 cm², 3.09 kg/m' },
  'L 40x40x4': { kind: 'angle', w: 40, t: 4, src: 'EN 10056-1 L 40×40×4', A: 308, mpm: 2.42, tbl: 'EN 10056-1:2017, A 3.08 cm², 2.42 kg/m' },
  'UPN 80': { kind: 'upn', h: 80, b: 45, tw: 6, tf: 8, src: 'EN 10365 UPN 80', A: 1100, mpm: 8.64, tbl: 'EN 10365:2017, A 11.0 cm², 8.64 kg/m' },
  'IPE 100': { kind: 'ipe', h: 100, b: 55, tw: 4.1, tf: 5.7, src: 'EN 10365 IPE 100', A: 1032, mpm: 8.1, tbl: 'EN 10365:2017, A 10.3 cm², 8.1 kg/m' },
};

export const weldWidth = (p) => p.w || p.d;

/* SIMPLIFIED section area in mm² of the solid the kernel builds (sharp corners; UPN/IPE: web + two flanges, no root
 * radius). This is the kernel's area, not the table's; the cut list and the part mass use pr.A. */
export const weldArea = (p) => p.kind === 'shs' ? p.w ** 2 - (p.w - 2 * p.t) ** 2
  : p.kind === 'chs' ? Math.PI / 4 * (p.d ** 2 - (p.d - 2 * p.t) ** 2)
    : p.kind === 'angle' ? 2 * p.w * p.t - p.t ** 2
      : p.h * p.tw + 2 * p.b * p.tf - 2 * p.tw * p.tf;

/** The member solid in its own frame: x from 0 to len, the section centred on the line. Kernel, not a formula. */
export function weldMemberSolid(R, p, len) {
  if (p.kind === 'chs') return R.makeCylinder(p.d / 2, len, [0, 0, 0], [1, 0, 0]).cut(R.makeCylinder(p.d / 2 - p.t, len + 2, [-1, 0, 0], [1, 0, 0]));
  const box = (y0, y1, z0, z1) => R.makeBox([0, y0, z0], [len, y1, z1]);
  const secs = p.kind === 'shs' ? [[-p.w / 2, p.w / 2, -p.w / 2, p.w / 2]]
    : p.kind === 'angle' ? [[-p.w / 2, p.w / 2, -p.w / 2, -p.w / 2 + p.t], [-p.w / 2, -p.w / 2 + p.t, -p.w / 2, p.w / 2]]
      : [[-p.tw / 2, p.tw / 2, -p.h / 2, p.h / 2], [-p.b / 2, p.b / 2, p.h / 2 - p.tf, p.h / 2], [-p.b / 2, p.b / 2, -p.h / 2, -p.h / 2 + p.tf]];
  let s = null;
  for (const [y0, y1, z0, z1] of secs) { const b = box(y0, y1, z0, z1); s = s ? s.fuse(b) : b; }
  if (p.kind === 'shs') s = s.cut(box(-(p.w / 2 - p.t), p.w / 2 - p.t, -(p.w / 2 - p.t), p.w / 2 - p.t));
  return s;
}

/** The cut list: one row per profile and length, quantities counted from the members this build made. */
export function weldCutList(cut) {
  const rows = new Map();
  for (const c of cut || []) {
    const pr = WELD_PROFILES[c.profile];
    if (!pr) continue;
    const len = Math.round(c.len * 10) / 10, key = c.profile + '|' + len;
    const r = rows.get(key) || { profile: c.profile, len, qty: 0, src: pr.src, tbl: pr.tbl, A: pr.A, kernel: weldArea(pr), mpm: pr.mpm };
    r.qty++;
    rows.set(key, r);
  }
  /* mass each = the standard's table A x length x 7.85 kg/dm3, in grams, not the simplified kernel area */
  return [...rows.values()].map((r) => ({ ...r, mass_g: r.A * r.len * 7.85e-3 }))
    .sort((a, b) => a.profile.localeCompare(b.profile) || b.len - a.len);
}

/** The corner two straight lines share at (x, y): their unit directions and the angle between them. */
export function weldCorner(ents, x, y) {
  const near = (p) => Math.hypot(p[0] - x, p[1] - y) <= 1e-6;
  const use = [];
  for (const e of ents || []) {
    if (!e || e.t !== 'line') continue;
    if (!(Math.hypot(e.b[0] - e.a[0], e.b[1] - e.a[1]) > 1e-9)) continue;
    if (near(e.a)) use.push({ from: e.a, to: e.b }); else if (near(e.b)) use.push({ from: e.b, to: e.a });
    if (use.length === 2) break;
  }
  if (use.length < 2) return null;
  const dir = (z) => { const dx = z.to[0] - z.from[0], dy = z.to[1] - z.from[1], l = Math.hypot(dx, dy); return [dx / l, dy / l]; };
  const u = dir(use[0]), v = dir(use[1]), cross = u[0] * v[1] - u[1] * v[0];
  if (Math.abs(cross) < 1e-9) return null;
  return { c: [x, y], u, v, angle: Math.abs(Math.atan2(cross, u[0] * v[0] + u[1] * v[1])) };
}

/** Where the two faces of the profile meet, given the corner and the profile's own width. */
export function weldFaceCorner(k, w) {
  const perp = (d) => [-d[1], d[0]], pick = (n, o) => (n[0] * o[0] + n[1] * o[1] >= 0 ? n : [-n[0], -n[1]]);
  const nu = pick(perp(k.u), k.v), nv = pick(perp(k.v), k.u);
  const a = (w / 2) / (1 + nu[0] * nv[0] + nu[1] * nv[1]);
  return { p: [k.c[0] + a * (nu[0] + nv[0]), k.c[1] + a * (nu[1] + nv[1])], nu, nv };
}

/** A closed triangle, extruded by the kernel along +Z: the corners are the face corner and one leg along each face. */
export function weldTriSolid(R, pts, z0, h) {
  return R.draw().movePointerTo(pts[0]).lineTo(pts[1]).lineTo(pts[2]).close().sketchOnPlane('XY', z0).extrude(h, [0, 0, 1]);
}

/** A fillet bead: legs a along both faces, section ½·a²·sinφ, standing the profile's own section height w at the joint. */
export function weldBeadSolid(R, k, prof, leg, at) {
  const w = weldWidth(prof), f = weldFaceCorner(k, w);
  return weldTriSolid(R, [f.p, [f.p[0] + k.u[0] * leg, f.p[1] + k.u[1] * leg], [f.p[0] + k.v[0] * leg, f.p[1] + k.v[1] * leg]], at - w / 2, w);
}

/** A gusset plate: a triangle of legs lg and lh on the top face of the members, t thick, upward from that face. */
export function weldGussetSolid(R, k, prof, lg, lh, t, at) {
  const w = weldWidth(prof), f = weldFaceCorner(k, w);
  return weldTriSolid(R, [f.p, [f.p[0] + k.u[0] * lg, f.p[1] + k.u[1] * lg], [f.p[0] + k.v[0] * lh, f.p[1] + k.v[1] * lh]], at + w / 2, t);
}

/** The section summary behind the steel in a part: what the kernel built and what the tables say. */
export function weldSectionSummary(cut) {
  let kernel = 0, table = 0, members = 0;
  for (const c of cut || []) {
    const pr = WELD_PROFILES[c.profile];
    if (!pr) continue;
    kernel += weldArea(pr) * c.len; table += pr.A * c.len; members++;
  }
  if (!members) return null;
  return { members, kernel_mm3: kernel, table_mm3: table, delta_pct: (kernel - table) / table * 100 };
}
