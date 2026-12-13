/* The recipe builder: the feature vocabulary of the Studio's feature tree, built with the same kernel.
 *
 * A recipe is `{steps: [{id, type, p}]}`. The builder keeps one body, runs each step against it, and records what
 * the step was and what it really built, so a measurement can be explained (which feature set the wall, where the
 * holes are) and the recipe writer can be told what its recipe did instead of guessing.
 *
 * A step the builder does not know is reported by name, never skipped silently: a partly built part that looks
 * finished is the one failure this must not have. Since 7 Dec 2026 that holds for a step's parameters too: a key the
 * step does not take is an error with a hint, because `hole {d: 6.6, count: 8, radius: 47.5}` used to build one
 * hole at the centre and look like a part ("builder.mjs quietly ignored count and radius").
 *
 * The words a recipe can say (Part 2a of 5 Dec 2026, extended 7 Dec 2026):
 *
 *   sketch   a profile on XY / XZ / YZ, with `origin` as the plane's offset along its normal and the shift in it
 *   push     an extrude that adds, or with `op: "cut"` removes; `z: "top"` starts at the top face
 *   cut      the sketch before it, removed to `depth`, optionally `from: "top"` (a pocket in from the top face)
 *   hole     a cylinder cut on `axis` x / y / z at `at` (in the plane across the axis) or at a 3D `origin`
 *   pattern  the same hole repeated on a circle, a line or the body's corners, on any axis
 *   fillet   R on the edges `edges` names (vertical / top / bottom / all) or the one `near` a point
 *   chamfer  the same selection, sized `d`
 *   wall     a shell with one face open
 *   revolve  a closed profile revolved about an axis
 */
import * as R from "replicad";
import { WELD_PROFILES, weldWidth, weldArea, weldCutList, weldSectionSummary, weldMemberSolid, weldBeadSolid,
  weldGussetSolid, weldCorner } from "./weldments.mjs";

export const STEP_TYPES = [
  "sketch", "push", "extrude", "revolve", "hole", "pattern", "wall", "fillet", "chamfer", "cut", "fuse",
  "translate", "mirror", "member", "endcap", "gusset", "weld", "weldtrim", "refplane", "refaxis", "form",
  "draft", "rib", "vfillet", "dome", "split",
];

/* THE LIST OF WHAT EACH STEP TAKES. `/capabilities` serves this object, the recipe prompt is written from it, and
 * `build()` refuses a parameter that is not in it - so a word a recipe can say and a word the kernel reads are the
 * same list, from one place. `aliases` are spellings the pipeline already sends (`diameter`, `through`, `_mm`); they
 * are renamed to the key in `takes` before anything is checked. */
export const STEP_SCHEMA = {
  sketch: {
    takes: {
      plane: "XY | XZ | YZ (default XY)",
      points: "[[x, y], ...]: one closed profile",
      shape: "\"circle\" (with d) or \"rect\" (with w and h)",
      d: "circle diameter, mm",
      w: "rect width, mm",
      h: "rect height, mm",
      at: "[u, v]: where the circle/rect sits in the plane (default [0, 0])",
      origin: "number = the plane's offset along its normal; [x, y, z] = that offset plus a shift in the plane",
      closed: "true (default) closes the profile back to its first point",
      refplane: "the name of a refplane step to sit on (it sets the plane and the offset; do not also give plane or origin)",
    },
    aliases: { pts: "points", diameter: "d", center: "at", centre: "at", kind: "shape", offset: "origin" },
  },
  push: {
    takes: {
      depth: "how far the sketch is extruded, mm",
      op: "\"add\" (default) or \"cut\"",
      z: "the height the extrude starts at; \"top\" starts at the top face (a cut goes down from it)",
      sketch: "optional: the id of the sketch step (the step before is what is extruded)",
    },
    aliases: { d: "depth", dist: "depth", distance: "depth", length: "depth", operation: "op", at_z: "z" },
  },
  extrude: {
    takes: {
      depth: "how far the sketch is extruded, mm",
      op: "\"add\" (default) or \"cut\"",
      z: "the height the extrude starts at; \"top\" starts at the top face",
      sketch: "optional: the id of the sketch step",
    },
    aliases: { d: "depth", dist: "depth", distance: "depth", length: "depth", operation: "op", at_z: "z" },
  },
  revolve: {
    takes: {
      axis: "[x, y, z] the profile is revolved about (default [0, 0, 1])",
      angle: "degrees of revolution (default 360)",
      op: "\"add\" (default) or \"cut\": what the revolved solid does to the body already built",
      config: "replicad's own revolve options (advanced)",
      sketch: "optional: the id of the sketch step",
    },
    aliases: { operation: "op" },
  },
  hole: {
    takes: {
      d: "hole diameter, mm",
      at: "[u, v] in the plane across the axis: x,y for axis z, y,z for axis x, x,z for axis y",
      x: "axis z only: the hole's x (same as at[0])",
      y: "axis z only: the hole's y (same as at[1])",
      origin: "[x, y, z] the hole's start point (overrides at, and gives the blind depth's start)",
      axis: "\"z\" (default), \"x\" or \"y\": which way the hole is drilled",
      thru: "true (default) cuts through the whole body; false makes a blind hole of depth mm",
      depthmode: "\"thru\" (default) or \"blind\" - the word the Studio sends instead of `thru`",
      depth: "blind hole depth, mm",
      z: "the z a blind hole starts at (axis z only)",
      sketch: "optional: the id of the sketch step",
    },
    /* canonicalParams lower-cases a key, so the step's own name is `depthmode`: the page's `depthMode` and a
     * recipe's `depth_mode` both land on it */
    aliases: { diameter: "d", dia: "d", through: "thru", through_hole: "thru", depth_mode: "depthmode", mode: "depthmode" },
  },
  pattern: {
    takes: {
      feature: "'last' repeats the preceding solid feature instead of cutting holes",
      kind: "\"circle\" (default), \"linear\" or \"corner\"",
      count: "how many holes",
      d: "hole diameter, mm",
      pcd: "circle: the pitch circle diameter the holes sit on",
      at: "circle: [u, v] the pitch circle's centre; linear: [u, v] the first hole",
      center: "circle: the pitch circle's centre",
      start_deg: "circle: the angle of the first hole, degrees",
      dx: "linear: spacing along u (or feature pattern X offset), mm",
      dy: "linear: spacing along v (or feature pattern Y offset), mm",
      dz: "feature pattern Z offset, mm",
      center: "circle feature pattern: [x, y, z] the axis the copies turn about; default [0, 0, 0]",
      refaxis: "circle feature pattern: the name of a refaxis to turn about (its point and direction win)",
      inset: "corner: how far in from the body's corner the holes sit",
      axis: "\"z\" (default), \"x\" or \"y\": which way the holes are drilled",
      origin: "[x, y, z] the pattern's start point (overrides at, and gives a blind depth's start)",
      thru: "true (default) cuts through; false makes blind holes of depth mm",
      depthmode: "\"thru\" (default) or \"blind\" - the word the Studio sends instead of `thru`",
      depth: "blind hole depth, mm",
      z: "the z blind holes start at (axis z only)",
    },
    aliases: { n: "count", pattern: "kind", pcd_mm: "pcd", bolt_circle_d: "pcd", diameter: "d",
      spacing: "dx", spacing_mm: "dx", pitch: "dx", margin: "inset", angle_deg: "start_deg",
      through: "thru", depth_mode: "depthmode", mode: "depthmode" },
  },
  /* Tier 1a (13 Dec 2026): a reference plane or axis a later step can name. A sketch says `refplane: "p1"` and
   * sits on that plane at that offset, so a recipe does not have to repeat a number. The plane is construction:
   * it makes no geometry, and a redefinition is an error, not a silent move of the steps that used the old one. */
  refplane: {
    takes: {
      plane: "XY | XZ | YZ (default XY): the plane's orientation",
      offset: "how far the plane sits along its own normal, mm; default 0",
      name: "the name a later sketch uses (`refplane: \"<name>\"`)",
    },
    aliases: { origin: "offset", at: "offset", z: "offset", id: "name" },
  },
  refaxis: {
    takes: {
      dir: "[x, y, z] the axis direction; default [0, 0, 1]",
      point: "[x, y, z] a point on the axis; default [0, 0, 0]",
      name: "the name a later step uses",
    },
    aliases: { origin: "point", at: "point", direction: "dir", id: "name" },
  },
  /* Sheet metal tier 2 (13 Dec 2026): the forming tool, ported from the Studio's `form` step. An emboss is the
   * spherical cap of a punch pressed into the sheet's top face; a lance is the same cap with one half cut away. The
   * punch radius follows from the diameter and the depth (Ø²/4 + depth² over 2·depth), so there is no free radius. */
  form: {
    takes: {
      kind: "\"emboss\" (default) or \"lance\"",
      d: "punch diameter, mm (must be greater than 0)",
      depth: "forming depth, mm (must be less than d/2)",
      at: "[x, y] where the punch sits, mm; default [0, 0]",
      z: "the face the form stands on, mm; default the body's top face",
    },
    aliases: { diameter: "d", dia: "d", h: "depth", x: "at", y: "at" },
  },
  /* P1c (13 Dec 2026): the weldment steps, ported from the Studio. A frame is drawn as straight lines on XY and
   * every step reads those lines; the profile comes from the sourced table in weldments.mjs, and the cut list is a
   * result of the build, not a separate step. */
  member: {
    takes: {
      profile: `a profile from the table: ${Object.keys(WELD_PROFILES).join(", ")}`,
      lines: "[[[x0, y0], [x1, y1]], ...] straight lines on XY; one member per line, in mm",
      origin: "z of the frame (the sketch plane's height), mm; default 0",
      trim: "\"none\" (default) or \"miter\": at a corner two lines share, cut half the profile back from each end",
      op: "\"add\" (default) or \"cut\"",
    },
    aliases: { at: "origin", z: "origin", trim_ends: "trim" },
  },
  endcap: {
    takes: {
      profile: `a profile from the table: ${Object.keys(WELD_PROFILES).join(", ")}`,
      lines: "[[[x0, y0], [x1, y1]], ...] the members' lines on XY, in mm",
      t: "plate thickness, mm (0.5 to 20)",
      origin: "z of the frame, mm; default 0",
      op: "\"add\" (default) or \"cut\"",
    },
    aliases: { at: "origin", z: "origin", thickness: "t" },
  },
  gusset: {
    takes: {
      profile: "the profile the gusset sits on (a flat face: SHS, angle, UPN or IPE; not CHS)",
      lines: "[[[x0, y0], [x1, y1]], ...] the members' lines on XY, in mm",
      corner: "[x, y] the corner two lines share, mm; default [0, 0]",
      lg: "leg along the first line, mm",
      lh: "leg along the second line, mm",
      t: "plate thickness, mm",
      origin: "z of the frame, mm; default 0",
      op: "\"add\" (default) or \"cut\"",
    },
    aliases: { at: "origin", z: "origin", thickness: "t", cx: "corner", cy: "corner" },
  },
  weld: {
    takes: {
      profile: "the profile the bead welds (SHS only: a fillet bead needs two flat faces at a right angle)",
      lines: "[[[x0, y0], [x1, y1]], ...] the members' lines on XY, in mm",
      corner: "[x, y] the corner two lines share, mm; default [0, 0]",
      leg: "weld leg on both faces, mm",
      origin: "z of the frame, mm; default 0",
      op: "\"add\" (default) or \"cut\"",
    },
    aliases: { at: "origin", z: "origin", a: "leg", cx: "corner", cy: "corner" },
  },
  weldtrim: {
    takes: {
      profile: "the cutter's profile from the table",
      lines: "[[[x0, y0], [x1, y1]], ...] the lines the cutters run along, in mm",
      extend: "how far the cutter runs past each line end, mm; default 0",
      origin: "z of the cutter, mm; default 0",
    },
    aliases: { at: "origin", z: "origin" },
  },
  /* Tier 1b (13 Dec 2026): the draft angle, ported from the Studio's `draft` step. The body is moved so the neutral
   * plane sits at the origin, each named side face is opened by the angle in the kernel's own drafter, and the body is
   * moved back. A side with no flat face there is an error, not a silent no-op: a draft that changes nothing looks
   * exactly like a draft that worked. */
  draft: {
    takes: {
      angle: "draft angle in degrees, above 0 and at most 45",
      sides: "\"X\" (the two X faces), \"Y\" (the two Y faces) or \"all\" (default: both pairs)",
      neutral: "\"bottom\" (default) keeps the bottom face as it is and opens the sides upward; \"top\" does the reverse",
    },
    aliases: { deg: "angle", which: "sides", side: "sides" },
  },
  /* Tier 1f (13 Dec 2026): split, ported from the Studio's `split` step. The kernel's own boolean cuts the body with
   * a big box on each side of the plane, so the plane really cuts: a plane that misses the part is refused, never a
   * body that comes back whole. The builder returns one solid, so `keep` says which half it is, and the record keeps
   * both volumes - the half that is not returned is still measured and named. */
  split: {
    takes: {
      plane: "XY | XZ | YZ (default XY): the plane's orientation",
      at: "where the plane sits along its normal, mm",
      keep: "\"positive\" (default: the side the plane's normal points to) or \"negative\"",
    },
    aliases: { z: "at", offset: "at", side: "keep" },
  },
  /* Tier 1e (13 Dec 2026): the dome, ported from the Studio's `dome` step. A spherical cap stands on the flat face
   * that points +Z, clipped to that face's own outline by the kernel, so a round top gives the cap the sphere really
   * has and a square top gives the cap cut to the square. The sphere's radius follows from the height and the face
   * area: a circle of that area is the circle the cap is cut from. */
  dome: {
    takes: {
      h: "how far the dome rises above the top face, mm (above 0)",
      op: "\"add\" (default) or \"cut\"",
    },
    aliases: { height: "h", rise: "h" },
  },
  /* Tier 1d (13 Dec 2026): the variable fillet, ported from the Studio's `vfillet` step (s21lVariableFillet). The
   * kernel's own fillet builder takes one radius at each end of one edge, so the blend is the kernel's blend. With
   * r1 = r2 it is the constant fillet, which is what the test compares against the hand formula. */
  vfillet: {
    takes: {
      edge: "the edge number on this body, counted from 0 in the order `body.edges` lists them",
      r1: "radius at one end of the edge, mm",
      r2: "radius at the other end, mm (equal to r1 for a constant fillet)",
    },
    aliases: { index: "edge", radius1: "r1", radius2: "r2", r: "r1" },
  },
  /* Tier 1c (13 Dec 2026): the rib, ported from the Studio's `rib` step. One straight line in a sketch becomes a
   * flat wall across it: the wall is as long as the line, `t` thick across it and `h` high off the sketch plane. The
   * Studio builds it on XY only; this port builds it on the sketch's own plane, because the line already says where. */
  rib: {
    takes: {
      t: "wall thickness across the line, mm",
      h: "how high the wall stands off the sketch plane, mm",
      op: "\"add\" (default) or \"cut\"",
      sketch: "the id of the sketch step that holds one straight line (the step before it if not named)",
    },
    aliases: { thickness: "t", height: "h", wall: "t", rise: "h" },
  },
  wall: {
    takes: {
      t: "wall thickness, mm",
      open: "which face is open: \"top\" (default), \"bottom\", \"left\", \"right\", \"front\" or \"back\"",
    },
    aliases: { thickness: "t", wall_t: "t" },
  },
  fillet: {
    takes: {
      r: "fillet radius, mm",
      edges: "\"vertical\" (a prism's corners, default), \"top\", \"bottom\" or \"all\"",
      near: "[x, y, z]: fillet the edge nearest this point instead of a class of edges",
      near_tol: "how near a point counts as \"near\", mm (default 1)",
    },
    aliases: { radius: "r", which: "edges" },
  },
  chamfer: {
    takes: {
      d: "chamfer size, mm",
      edges: "\"vertical\" (default), \"top\", \"bottom\" or \"all\"",
      near: "[x, y, z]: chamfer the edge nearest this point",
      near_tol: "how near a point counts as \"near\", mm (default 1)",
    },
    aliases: { size: "d", distance: "d", which: "edges", radius: "d" },
  },
  cut: {
    takes: {
      depth: "how deep the sketch is cut, mm",
      op: "\"cut\" (default): a cut step always removes material; any other op is an error",
      from: "\"top\" cuts down from the top face (a pocket); without it the sketch's own plane is the start",
      z: "the height the cut starts at",
      other: "a shape to subtract, when the cut is not from a sketch",
      sketch: "optional: the id of the sketch step",
    },
    aliases: { d: "depth", dist: "depth", distance: "depth", operation: "op" },
  },
  fuse: {
    takes: {
      depth: "how far the sketch is added, mm",
      op: "\"add\" (default): a fuse step always adds material; any other op is an error",
      from: "\"top\" starts at the top face",
      z: "the height the fuse starts at",
      other: "a shape to add",
      sketch: "optional: the id of the sketch step",
    },
    aliases: { d: "depth", dist: "depth", distance: "depth", operation: "op" },
  },
  translate: {
    takes: { by: "[x, y, z] how far to move the body and the preceding solid feature, so a later pattern {feature: 'last'} or mirror copies the moved feature, not the one where it was first built" },
    aliases: { d: "by", to: "by" },
  },
  mirror: {
    takes: { plane: "YZ | XZ | XY (default YZ): mirror the preceding solid feature across the coordinate plane through the origin; adds or cuts like the original feature" },
    aliases: {},
  },
};

const PATTERN_KINDS = ["circle", "linear", "corner"];
const AXES = { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] };
const AXIS_INDEX = { x: 0, y: 1, z: 2 };
// A pattern's holes are cut at the numbers the recipe states, so its centres come back exactly: no accumulated
// floating point, which would make "8 holes 45 degrees apart" fail its own test.
const round6 = (v) => Math.round(v * 1e6) / 1e6;
const num = (v) => (typeof v === "number" ? v : Number(v));
const pts = (list) => (Array.isArray(list) ? list.map((p) => [num(p[0]), num(p[1])]) : []);
const PLANES = { XY: "XY", XZ: "XZ", YZ: "YZ" };
/* The direction each sketch plane's extrusion follows. XZ faces -Y in replicad, so its normal is negative. */
const NORMALS = { XY: [0, 0, 1], XZ: [0, -1, 0], YZ: [1, 0, 0] };

/** How far the body reaches along the sketch plane's own normal: `hi` is its far face, `lo` the near one. */
function alongNormal(shape, plane) {
  const n = NORMALS[plane] || NORMALS.XY;
  let hi = -Infinity, lo = Infinity;
  try {
    const bb = shape.boundingBox.bounds;
    for (const x of [bb[0][0], bb[1][0]]) {
      for (const y of [bb[0][1], bb[1][1]]) {
        for (const z of [bb[0][2], bb[1][2]]) {
          const d = x * n[0] + y * n[1] + z * n[2];
          if (d > hi) hi = d;
          if (d < lo) lo = d;
        }
      }
    }
  } catch (e) { return { hi: 0, lo: 0, n }; }
  return { hi, lo, n };
}

/** A step can name its sketch (`sketch: "s1"`). Without a name the step before is the one, as it always was. */
function sketchFor(p, pending, sketches, type) {
  const want = p && p.sketch != null ? String(p.sketch) : "";
  if (want) {
    const got = sketches.get(want);
    if (!got) {
      throw new Error(`${type} names sketch '${want}', and there is no sketch step with that id`
        + (sketches.size ? ` (sketches: ${[...sketches.keys()].join(", ")})` : " (no sketch step yet)"));
    }
    return { ...got, named: true };
  }
  if (!pending) throw new Error(`no sketch to ${type === "push" || type === "extrude" ? "extrude" : type}`);
  return pending;
}

function pt3(v) {
  if (!v) return null;
  if (Array.isArray(v)) return [num(v[0]), num(v[1]), num(v[2] ?? 0)];
  return null;
}

/* ---------------------------------------------------------------- the parameters a step may say
 *
 * One list, used three ways: `/capabilities` serves it, `build()` checks against it, and a wrong key gets a hint
 * that names the step that does take it. Nothing is quietly dropped: the recipe writer is told what it wrote wrong
 * instead of getting a part that is missing a feature.
 */
const EXAMPLE_OF_WRONG_HOME = {
  hole: {
    count: "for N holes use {type:\"pattern\", p:{kind:\"circle\", pcd:<pitch circle diameter>, count:N, d:<diameter>}}",
    radius: "for N holes on a circle use {type:\"pattern\", p:{kind:\"circle\", pcd:2*radius, count:N, d:<diameter>}}",
    pcd: "for N holes on a circle use {type:\"pattern\", p:{kind:\"circle\", pcd:<pcd>, count:N, d:<diameter>}}",
    inset: "for holes at the corners use {type:\"pattern\", p:{kind:\"corner\", count:4, d:<diameter>, inset:<inset>}}",
    start_deg: "put start_deg on a {type:\"pattern\", p:{kind:\"circle\", ...}} step",
    dx: "put dx/dy on a {type:\"pattern\", p:{kind:\"linear\", ...}} step",
    dy: "put dx/dy on a {type:\"pattern\", p:{kind:\"linear\", ...}} step",
    spacing: "put the spacing on a {type:\"pattern\", p:{kind:\"linear\", ...}} step",
  },
  pattern: {
    r: "a pattern takes the hole diameter d; the ring it sits on is the pitch circle diameter pcd",
    radius: "a pattern's ring is its pitch circle diameter pcd (a radius of R means pcd = 2R)",
    w: "a pattern has no width: its holes come from count, pcd/dx/dy or inset",
    h: "a pattern has no height: its holes come from count, pcd/dx/dy or inset",
  },
  sketch: {
    count: "a sketch draws one profile: a second outline is another sketch step",
    points_3d: "a sketch's points are 2D in its plane; the plane's place is `origin`",
    depth: "a sketch has no depth: the push/extrude after it sets the depth",
  },
  push: {
    holes: "an extrude adds one solid: cut holes with a hole/pattern step after it",
    count: "an extrude adds one solid: cut holes with a hole/pattern step after it",
  },
  fillet: { d: "a fillet is sized by its radius r", size: "a fillet is sized by its radius r" },
  chamfer: { r: "a chamfer is sized by its distance d" },
};

/** A hole written as if it were a pattern is the one mistake this must catch with the right words. */
function patternFromHole(p) {
  const count = num(p.count ?? p.n);
  const radius = num(p.radius);
  const pcd = num(p.pcd ?? p.pcd_mm ?? p.bolt_circle_d) || (Number.isFinite(radius) ? 2 * radius : null);
  const d = num(p.d ?? p.diameter);
  const bits = ["kind:\"circle\"", pcd != null ? `pcd:${round6(pcd)}` : null,
    Number.isFinite(count) ? `count:${Math.round(count)}` : null, Number.isFinite(d) ? `d:${d}` : null];
  return `{type:"pattern", p:{${bits.filter(Boolean).join(", ")}}}`;
}

function hintFor(type, unknown, p) {
  const hints = [];
  if (type === "hole" && unknown.some((k) => ["count", "radius", "pcd", "n", "start_deg"].includes(k))) {
    // the whole hint, once: "for 8 holes on a circle use {type:\"pattern\", ...}" is what the writer has to read
    return `for the holes you meant, write ${patternFromHole(p)}`;
  }
  for (const key of unknown) {
    const own = (EXAMPLE_OF_WRONG_HOME[type] || {})[key];
    if (own) hints.push(own);
  }
  if (!hints.length) {
    hints.push(`${type} takes: ${Object.keys((STEP_SCHEMA[type] || { takes: {} }).takes).join(", ")}`);
  }
  return hints;
}

/** The step's `p`, in the spelling the builder reads: aliases renamed, `_mm` dropped, nothing invented. */
export function canonicalParams(type, p) {
  const schema = STEP_SCHEMA[type] || { takes: {}, aliases: {} };
  const out = {};
  for (const [k, v] of Object.entries(p || {})) {
    const lower = String(k).toLowerCase();
    const base = lower.length > 3 && lower.endsWith("_mm") ? lower.slice(0, -3) : lower;
    const key = schema.aliases[lower] || schema.aliases[base] || base;
    if (!(key in out)) out[key] = v;
  }
  return out;
}

/** The keys in `p` this step does not take. Never a silent drop: `build()` throws with the hint. */
export function unknownParams(type, p) {
  const takes = (STEP_SCHEMA[type] || { takes: {} }).takes;
  const seen = canonicalParams(type, p);
  return Object.keys(seen).filter((k) => !(k in takes)).map((k) => [k, seen[k]]);
}

function checkParams(type, p, id) {
  const bad = unknownParams(type, p);
  if (!bad.length) return;
  const unknown = bad.map(([k]) => k);
  const why = hintFor(type, unknown, { ...canonicalParams(type, p), ...p });
  throw new Error(`${type} has no '${unknown.join("'/'")}'; ${why}`);
}

/* ---------------------------------------------------------------- sketches */

function planeShift(plane, origin) {
  if (origin == null || origin === "") return { offset: 0, shift: [0, 0] };
  if (typeof origin === "number" || (typeof origin === "string" && Number.isFinite(num(origin)))) {
    return { offset: num(origin), shift: [0, 0] };
  }
  const v = pt3(origin);
  if (!v) throw new Error("the sketch's origin must be a number (plane offset) or [x, y, z]");
  // A 3D origin is the point the plane passes through, and replicad's XZ plane faces -Y (its normal is -Y), so a
  // sketch at y = 40 is an offset of -40 along that plane's own normal. Getting this backwards put a whole L
  // bracket at y = -80..-40 with its holes in the air.
  if (plane === "XZ") return { offset: -v[1], shift: [v[0], v[2]] };
  if (plane === "YZ") return { offset: v[0], shift: [v[1], v[2]] };
  return { offset: v[2], shift: [v[0], v[1]] };
}

function sketchOf(p) {
  const plane = PLANES[String(p.plane || "XY").toUpperCase()];
  if (!plane) throw new Error(`plane '${p.plane}' is not one this worker draws on (XY, XZ, YZ)`);
  const { offset, shift } = planeShift(plane, p.origin);
  const shape = String(p.shape || p.kind || "").toLowerCase();
  const at0 = pts([p.at || [0, 0]])[0] || [0, 0];
  const at = [round6(at0[0] + shift[0]), round6(at0[1] + shift[1])];
  const points = pts(p.points || p.pts);
  let made;
  if (!points.length) {
    // a rectangle/circle sketch can also be given as parameters
    if (shape === "circle") {
      const d = num(p.d ?? p.diameter);
      if (!Number.isFinite(d) || d <= 0) throw new Error("a circle sketch needs its diameter d");
      // drawCircle's second argument is not its centre; a drawing is moved to the hole's place, then put on the
      // plane. (A circle drawn at the origin and cut at (40, 25) once removed a quarter of its volume.)
      made = R.drawCircle(d / 2).translate(at).sketchOnPlane(plane, offset);
      return { made, circle: d, at, plane, offset, shift, points: [] };
    }
    if (shape === "rect" || p.w != null) {
      const w = num(p.w), h = num(p.h);
      if (!Number.isFinite(w) || !Number.isFinite(h) || w <= 0 || h <= 0) {
        throw new Error("a rect sketch needs its width w and height h");
      }
      let s = new R.Sketcher(plane, offset).movePointerTo(at).hLineTo(at[0] + w).vLineTo(at[1] + h)
        .hLineTo(at[0]).close();
      made = s;
      return { made, rect: [w, h], at, plane, offset, shift, points: [] };
    }
    if (shape && shape !== "polygon") throw new Error(`sketch shape '${p.shape}' is not one this worker draws (circle, rect, polygon)`);
    throw new Error("sketch has no points, and no shape (circle with d, or rect with w and h)");
  }
  // `new Sketcher(plane, offset)` puts the profile on a plane moved along its normal: the top face of a 30 mm
  // plate, or a keyway's own floor.
  let s = new R.Sketcher(plane, offset).movePointerTo([points[0][0] + shift[0], points[0][1] + shift[1]]);
  for (const q of points.slice(1)) s = s.lineTo([q[0] + shift[0], q[1] + shift[1]]);
  if (p.closed !== false) s = s.close();
  return { made: s, sketch: s, at, plane, offset, shift, points };
}

/* ---------------------------------------------------------------- hole patterns and axis holes */

/** The centres of a hole pattern, at the numbers the recipe states. Throws for a kind this worker cannot cut. */
function patternCentres(p, body) {
  const count = Math.max(1, Math.round(num(p.count ?? p.n ?? 1) || 1));
  const kind = String(p.kind || p.pattern || "circle").toLowerCase();
  const out = [];
  if (["circle", "circular", "pcd", "bolt_circle", "lingkaran"].includes(kind)) {
    const pcd = num(p.pcd ?? p.pcd_mm ?? p.bolt_circle_d);
    if (!Number.isFinite(pcd) || pcd <= 0) throw new Error("a circular pattern needs its PCD");
    const c = pts([p.center || p.at || [0, 0]])[0];
    const start = ((num(p.start_deg ?? p.angle_deg) || 0) * Math.PI) / 180;
    for (let i = 0; i < count; i++) {
      const a = start + (2 * Math.PI * i) / count;
      out.push([round6(c[0] + (pcd / 2) * Math.cos(a)), round6(c[1] + (pcd / 2) * Math.sin(a))]);
    }
    return { kind, centres: out, pcd };
  }
  if (["linear", "row", "line", "baris"].includes(kind)) {
    const at = pts([p.at || p.start || [0, 0]])[0];
    const dx = num(p.dx ?? p.spacing ?? p.spacing_mm ?? p.pitch) || 0;
    const dy = num(p.dy) || 0;
    for (let i = 0; i < count; i++) out.push([round6(at[0] + i * dx), round6(at[1] + i * dy)]);
    return { kind, centres: out };
  }
  if (["corner", "corners", "rect", "rectangle", "sudut"].includes(kind)) {
    const bb = body.boundingBox.bounds;
    const inset = num(p.inset ?? p.margin) || 0;
    const xs = [bb[0][0] + inset, bb[1][0] - inset];
    const ys = [bb[0][1] + inset, bb[1][1] - inset];
    for (const x of xs) for (const y of ys) out.push([round6(x), round6(y)]);
    return { kind: "corner", centres: out };
  }
  throw new Error(`pattern '${kind}' is not one this worker builds (${PATTERN_KINDS.join(", ")})`);
}

/** Whether a hole goes through the body, from `depthMode` (the Studio's word) or from `thru`. */
function thruOf(p) {
  const said = p.depthmode ?? p.depthMode;
  const mode = String(said || "").toLowerCase();
  if (["blind", "buta", "buntu"].includes(mode)) return false;
  if (["thru", "through", "tembus"].includes(mode)) return true;
  if (mode) throw new Error(`depthMode '${said}' is not one this worker cuts (thru, blind)`);
  return p.thru !== false;
}

function axisOf(p) {
  const axis = String(p.axis || "z").toLowerCase();
  if (!(axis in AXES)) throw new Error(`axis '${p.axis}' is not one this worker drills (x, y, z)`);
  return axis;
}

/** A cylinder of diameter `d` cut along `axis` at the 2D place (u, v), through the body or `depth` deep. */
function axisCylinder(body, d, axis, uv, { thru, depth, along }) {
  const i = AXIS_INDEX[axis];
  const across = [0, 1, 2].filter((k) => k !== i);
  const bb = body.boundingBox.bounds;
  const lo = bb[0][i], hi = bb[1][i];
  const start = [0, 0, 0];
  start[across[0]] = uv[0];
  start[across[1]] = uv[1];
  let length;
  if (thru) {
    start[i] = lo - 1;
    length = (hi - lo) + 2;
  } else {
    if (!Number.isFinite(depth) || depth <= 0) throw new Error("a blind hole needs its depth");
    start[i] = Number.isFinite(along) ? along : hi - depth;
    length = depth;
  }
  return { solid: R.makeCylinder(d / 2, length, start, AXES[axis]), start, length };
}

const vec = (v) => (Array.isArray(v) ? `(${v.map((n) => round6(n)).join(", ")})` : String(v));

/* ---------------------------------------------------------------- weldment helpers (P1c) */

/** The straight lines a weldment step runs along: [[[x0, y0], [x1, y1]], ...] or [{a: [..], b: [..]}], on XY. */
function weldLines(raw) {
  const list = Array.isArray(raw) ? raw : [];
  const out = [];
  for (const item of list) {
    const pair = Array.isArray(item) && item.length === 2 && Array.isArray(item[0]) ? item
      : item && Array.isArray(item.a) && Array.isArray(item.b) ? [item.a, item.b] : null;
    if (!pair) continue;
    const a = [num(pair[0][0]), num(pair[0][1])], b = [num(pair[1][0]), num(pair[1][1])];
    if (![a[0], a[1], b[0], b[1]].every(Number.isFinite)) continue;
    out.push([a, b]);
  }
  if (!out.length) throw new Error("a weldment step needs `lines`: [[[x0, y0], [x1, y1]], ...]");
  return out;
}

function memberEnds(lines) {
  const all = lines.flatMap(([a, b]) => [a, b]);
  return { shared: (pt) => all.filter((o) => Math.hypot(o[0] - pt[0], o[1] - pt[1]) < 1e-6).length > 1 };
}

function weldAt(raw) {
  const a = Array.isArray(raw) ? num(raw[0]) : NaN, b = Array.isArray(raw) ? num(raw[1]) : NaN;
  return [Number.isFinite(a) ? a : 0, Number.isFinite(b) ? b : 0];
}

function weldVolume(shape) {
  try { return R.measureVolume(shape); } catch (e) { return 0; }
}

/* ---------------------------------------------------------------- the build */

/** Build a recipe -> {body, record, built, summary, warnings}. Throws with the step id and type when the kernel refuses. */
export function build(steps) {
  if (!Array.isArray(steps) || !steps.length) throw new Error("the recipe has no steps");
  let body = null;
  let lastTool = null;                       // the last solid feature, for Studio-style Repeat / Mirror
  let lastOp = "add";                        // whether that feature adds or cuts when copied
  let pending = null;                      // the sketch waiting for push / revolve / cut
  const sketches = new Map();              // every sketch step by id, so a later step can name one
  const record = { steps: [], holes: [], cuts: [], profile: null, plane: null, wall: null, depth: null,
    outer_d: null, built: [], members: [], welds: [], cutlist: [], section: null, refplanes: [], refaxes: [],
    forms: [], drafts: [], ribs: [], vfillets: [], domes: [], splits: [] };
  const warnings = [];
  const OPS = { add: "add", new: "add", join: "add", fuse: "add", union: "add", none: "add", "": "add",
    cut: "cut", subtract: "cut" };

  for (const raw of steps) {
    const step = raw && typeof raw === "object" ? raw : {};
    const type = String(step.type || step.name || "").toLowerCase();
    const id = String(step.id != null ? step.id : record.steps.length + 1);
    if (!STEP_TYPES.includes(type)) {
      throw new Error(`step ${id}: operation '${type}' not supported by the server kernel `
        + `(it builds ${STEP_TYPES.join(", ")})`);
    }
    const rawP = step.p || step.params || step.args || {};
    checkParams(type, rawP, id);
    const p = canonicalParams(type, rawP);
    let built = "";
    try {
      if (type === "refplane" || type === "refaxis") {
        // Tier 1a: construction geometry. It makes no solid; it gives a later step a name to sit on.
        const name = String(p.name || `${type}${id}`);
        if (record.refplanes.some((r) => r.name === name) || record.refaxes.some((r) => r.name === name)) {
          throw new Error(`a reference named '${name}' already exists: give this one another name`);
        }
        if (type === "refplane") {
          const plane = String(p.plane || "XY").toUpperCase();
          if (!["XY", "XZ", "YZ"].includes(plane)) throw new Error(`reference plane '${p.plane}' is not XY, XZ or YZ`);
          const offset = Number.isFinite(num(p.offset)) ? num(p.offset) : 0;
          record.refplanes.push({ id, name, plane, offset });
          built = `reference plane ${name}: ${plane} at ${round6(offset)} mm`;
        } else {
          const dir = pt3(p.dir) || [0, 0, 1];
          const point = pt3(p.point) || [0, 0, 0];
          if (Math.hypot(...dir) < 1e-9) throw new Error("a reference axis needs a direction");
          record.refaxes.push({ id, name, dir, point });
          built = `reference axis ${name}: through ${vec(point)} along ${vec(dir)}`;
        }
      } else if (type === "sketch") {
        let pp = p;
        if (p.refplane != null) {
          const rp = record.refplanes.find((r) => r.name === String(p.refplane) || r.id === String(p.refplane));
          if (!rp) throw new Error(`no reference plane named '${p.refplane}' before this sketch`);
          if (p.plane != null || p.origin != null) {
            throw new Error(`the sketch names reference plane '${p.refplane}', so it cannot also give its own plane `
              + `or origin: the reference plane sets both`);
          }
          pp = { ...p, plane: rp.plane, origin: rp.offset };
        }
        const got = sketchOf(pp);
        pending = { shape: got.made, plane: got.plane, id, points: got.points, offset: got.offset };
        sketches.set(id, pending);
        record.plane = got.plane;
        const where = got.offset ? ` on ${got.plane} offset ${round6(got.offset)}` : ` on ${got.plane}`;
        record.profile = { points: got.points, plane: got.plane, closed: p.closed !== false, offset: got.offset };
        built = got.circle != null ? `sketch Ø${round6(got.circle)} at ${vec(got.at)}${where}`
          : got.rect ? `sketch ${round6(got.rect[0])} x ${round6(got.rect[1])} at ${vec(got.at)}${where}`
            : `sketch ${got.points.length} points${where}`;
      } else if (type === "push" || type === "extrude") {
        const prof = sketchFor(p, pending, sketches, type);
        const depth = Math.abs(num(p.depth) || 0);
        if (!depth) throw new Error("an extrude needs a depth");
        const op = String(p.op || "add").toLowerCase();
        const how = OPS[op];
        if (!how) throw new Error(`operation '${op}' not supported by the server kernel (a push adds or cuts)`);
        let tool = prof.shape.extrude(depth);
        // `z: "top"` starts the cut at the top face, the way a Studio pocket goes in from the top; a number is an
        // absolute height, so a cut can also stop short of a floor the recipe states. "Top" is measured along the
        // sketch plane's own normal: a pocket drawn on XZ goes in from that plane's far face, not from z.
        const zRaw = p.z;
        let start = null;
        if (zRaw === "top") {
          const span = body ? alongNormal(body, prof.plane) : { hi: 0, n: NORMALS[prof.plane] || NORMALS.XY };
          const far = span.hi - depth;
          tool = tool.translate([span.n[0] * far, span.n[1] * far, span.n[2] * far]);
          start = { plane: prof.plane, along: far };
        } else if (Number.isFinite(num(zRaw)) && num(zRaw) !== 0) {
          if ((prof.plane || "XY") !== "XY") {
            throw new Error(`a z height is a height on XY; this sketch is on ${prof.plane}, so give the cut's place `
              + `with the sketch's origin or say z: "top"`);
          }
          tool = tool.translate([0, 0, num(zRaw)]);
          start = { plane: "XY", along: num(zRaw) };
        }
        body = body ? (how === "cut" ? body.cut(tool) : body.fuse(tool)) : tool;
        lastTool = tool;
        lastOp = how;
        record.depth = depth;
        record.cuts.push({ depth, op: how, z: start ? start.along : 0, plane: prof.plane });
        if (!prof.named) pending = null;
        built = `${how === "cut" ? "cut" : "add"} extrude ${round6(depth)} mm`
          + (start && start.along ? ` from ${prof.plane === "XY" ? "z" : "origin"}=${round6(start.along)}` : "")
          + (prof.named ? ` (sketch ${prof.id})` : "");
      } else if (type === "revolve") {
        const prof = sketchFor(p, pending, sketches, "revolve");
        const angle = num(p.angle);
        const config = { ...(p.config || {}) };
        if (Number.isFinite(angle) && angle > 0 && angle < 360) config.angle = angle;
        const axis = pt3(p.axis) || [0, 0, 1];
        /* A revolve is a solid like an extrude: it adds to the body or cuts it, and it never quietly replaces the
         * body a recipe already built (a plate then a revolved hub came back as the hub alone). */
        const op = String(p.op || "add").toLowerCase();
        const how = OPS[op];
        if (!how) throw new Error(`operation '${op}' not supported by the server kernel (a revolve adds or cuts)`);
        const solid = prof.shape.revolve(axis, config);
        let vol = 0;
        try { vol = R.measureVolume(solid); } catch (e) { vol = 0; }
        if (!(vol > 0)) {
          throw new Error("the revolved profile has no volume: it must be a closed profile that does not sit on "
            + `the axis ${vec(axis)}`);
        }
        body = body ? (how === "cut" ? body.cut(solid) : body.fuse(solid)) : solid;
        lastTool = solid;
        lastOp = how;
        record.profile = { ...(record.profile || {}), revolved: true };
        if (!prof.named) pending = null;
        built = `${how === "cut" ? "cut" : "add"} revolve of the ${prof.plane || "XY"} profile about ${vec(axis)}`
          + (prof.named ? ` (sketch ${prof.id})` : "");
      } else if (type === "hole") {
        if (!body) throw new Error("no body to cut the hole in");
        const d = num(p.d);
        if (!Number.isFinite(d) || d <= 0) throw new Error("a hole needs its diameter d");
        const axis = axisOf(p);
        const origin = pt3(p.origin);
        const across = [0, 1, 2].filter((k) => k !== AXIS_INDEX[axis]);
        const at = pts([p.at || [p.x ?? 0, p.y ?? 0]])[0];
        const uv = origin ? [origin[across[0]], origin[across[1]]] : (at || [0, 0]);
        const thru = thruOf(p);
        const depth = num(p.depth);
        const along = origin ? origin[AXIS_INDEX[axis]] : num(p.z);
        const cut = axisCylinder(body, d, axis, uv, { thru, depth, along });
        body = body.cut(cut.solid);
        lastTool = cut.solid;
        lastOp = "cut";
        record.holes.push({ d, at: uv, axis, thru, depth: cut.length });
        built = `hole Ø${round6(d)} at ${vec(uv)} axis ${axis}, 1 hole`
          + (thru ? " through" : ` ${round6(depth)} mm deep`);
      } else if (type === "pattern") {
        if (!body) throw new Error("no body to cut the pattern in");
        if (p.feature != null) {
          if (String(p.feature).toLowerCase() !== "last") throw new Error("pattern feature must be 'last'");
          if (!lastTool) throw new Error("a feature pattern needs a preceding solid feature");
          const count = Math.round(num(p.count));
          if (!Number.isFinite(count) || count < 2 || count > 100) throw new Error("a feature pattern count must be 2..100");
          const kind = String(p.kind || "linear").toLowerCase();
          const seed = lastTool;
          let by; // what the record carries: the centre of a circular pattern, the step of a linear one
          if (kind === "circle" || kind === "circular" || kind === "polar") {
            // Tier 1a: the same solid feature turned about an axis through `center` (Z unless a refaxis is named).
            const center = pt3(p.center) || pt3(p.at) || [0, 0, 0];
            let axis = [0, 0, 1];
            if (p.refaxis != null) {
              const ra = record.refaxes.find((r) => r.name === String(p.refaxis) || r.id === String(p.refaxis));
              if (!ra) throw new Error(`no reference axis named '${p.refaxis}' before this pattern`);
              axis = ra.dir;
              if (pt3(p.center) == null) center.splice(0, 3, ...ra.point);
            }
            const step = 360 / count;
            for (let i = 1; i < count; i++) {
              const copy = seed.clone().rotate(step * i, center, axis);
              body = lastOp === "cut" ? body.cut(copy) : body.fuse(copy);
            }
            by = center;
            built = `pattern last feature: ${count} instances around ${vec(center)} along ${vec(axis)}, `
              + `${round6(step)} deg apart, ${lastOp}`;
          } else {
            const delta = [num(p.dx ?? 0), num(p.dy ?? 0), num(p.dz ?? 0)];
            if (!delta.every(Number.isFinite) || Math.hypot(...delta) === 0) throw new Error("a feature pattern needs a non-zero dx, dy or dz");
            for (let i = 1; i < count; i++) {
              const copy = seed.clone().translate(delta.map((v) => v * i));
              body = lastOp === "cut" ? body.cut(copy) : body.fuse(copy);
            }
            by = delta;
            built = `pattern last feature: ${count} instances along ${vec(delta)}, ${lastOp}`;
          }
          // `delta` lives only in the linear branch: reading it here threw "delta is not defined" for every linear
          // feature pattern, and keying on p.kind === "circle" missed "circular" and "polar".
          record.cuts.push({ op: "feature-pattern", count, kind: p.kind || "linear", by, source: lastOp });
          record.steps.push({ id, type, p });
          record.built.push({ id, type, summary: built });
          continue;
        }
        const d = num(p.d);
        if (!Number.isFinite(d) || d <= 0) throw new Error("a pattern needs the hole diameter d");
        const axis = axisOf(p);
        const got = patternCentres(p, body);
        if (got.kind === "corner" && axis !== "z") {
          throw new Error("a corner pattern reads the body's x/y corners, so it is cut along z only");
        }
        const origin = pt3(p.origin);
        const across = [0, 1, 2].filter((k) => k !== AXIS_INDEX[axis]);
        const shift = origin ? [origin[across[0]], origin[across[1]]] : [0, 0];
        const centres = got.centres.map(([u, v]) => [round6(u + shift[0]), round6(v + shift[1])]);
        if (!centres.length) throw new Error("the pattern has no hole");
        const thru = thruOf(p);
        const depth = num(p.depth);
        const along = origin ? origin[AXIS_INDEX[axis]] : num(p.z);
        let tool = null;
        for (const uv of centres) {
          const cut = axisCylinder(body, d, axis, uv, { thru, depth, along });
          tool = tool ? tool.fuse(cut.solid) : cut.solid;
        }
        body = body.cut(tool);
        lastTool = tool;
        lastOp = "cut";
        for (const uv of centres) record.holes.push({ d, at: uv, axis, thru, depth: thru ? null : depth });
        record.cuts.push({ depth: thru ? null : depth, op: "pattern", count: centres.length, kind: got.kind });
        const on = got.kind === "circle" ? ` on PCD ${round6(got.pcd)}` : got.kind === "corner" ? " at the corners" : "";
        built = `pattern ${got.kind}: ${centres.length} × Ø${round6(d)}${on} axis ${axis}, ${centres.length} holes`
          + (thru ? " through" : ` ${round6(depth)} mm deep`);
      } else if (type === "wall") {
        if (!body) throw new Error("no body to shell");
        const t = num(p.t);
        if (!Number.isFinite(t) || t <= 0) throw new Error("a wall needs its thickness t");
        /* A wall is a shell with one face removed: the top of an enclosure, the bottom of a tray, or a side of a
         * cover. The recipe says which face; a side face is as open as the top (Bagian 4 of 10 Dec 2026). */
        const FACE = { top: ["XY", 1], bottom: ["XY", 0], left: ["YZ", 0], right: ["YZ", 1],
          front: ["XZ", 0], back: ["XZ", 1] };
        const WORD = { atas: "top", bawah: "bottom", kiri: "left", kanan: "right", depan: "front", belakang: "back",
          "z+": "top", "z-": "bottom", "x-": "left", "x+": "right", "y-": "front", "y+": "back" };
        const said = String(p.open ?? "top").toLowerCase();
        if (said === "none" || said === "closed") {
          throw new Error("a closed shell has no open face, so there is no cavity to make (say which face is open: "
            + "top, bottom, left, right, front, back)");
        }
        const open = WORD[said] || said;
        if (!FACE[open]) {
          throw new Error(`open face '${p.open}' is not one this worker shells (top, bottom, left, right, front, back)`);
        }
        const [fplane, end] = FACE[open];
        const bb = body.boundingBox.bounds;
        const axisIndex = fplane === "XY" ? 2 : fplane === "YZ" ? 0 : 1;
        const at = bb[end][axisIndex];
        body = body.shell(t, (finder) => finder.inPlane(fplane, at));
        record.wall = t;
        record.cuts.push({ depth: null, op: "shell", t, open, plane: fplane });
        built = `shell ${round6(t)} mm, ${open} open`;
      } else if (type === "fillet" || type === "chamfer") {
        if (!body) throw new Error(`no body to ${type}`);
        const r = type === "fillet" ? num(p.r) : num(p.d);
        if (!Number.isFinite(r) || r <= 0) throw new Error(`a ${type} needs its ${type === "fillet" ? "radius r" : "size d"}`);
        const sel = edgeSelection(body, p, type);
        if (!sel.count) {
          throw new Error(`no edge matches ${sel.describe}; the body's edges are ${sel.available === 0 ? "none" : "elsewhere"}`);
        }
        body = type === "fillet" ? body.fillet(r, sel.finder) : body.chamfer(r, sel.finder);
        built = `${type} ${type === "fillet" ? "R" : ""}${round6(r)} on ${sel.count} edge(s) (${sel.describe})`;
      } else if (type === "draft") {
        // Tier 1b: the Studio's draft, ported. The pull direction is the neutral plane's normal; every side face named
        // by `sides` is opened by `angle`, and a face that is not flat there is refused by name.
        if (!body) throw new Error("a draft needs a body: build one first (a primitive or an extrude)");
        const ang = num(p.angle);
        if (!(ang > 0 && ang <= 45)) throw new Error("the draft angle must be above 0 and at most 45 degrees");
        const sides = String(p.sides ?? "all").toUpperCase();
        if (!["X", "Y", "XY", "ALL", "BOTH"].includes(sides)) {
          throw new Error(`draft sides '${p.sides}' is not one this worker drafts (X, Y or all)`);
        }
        const neutral = String(p.neutral || "bottom").toLowerCase();
        if (!["bottom", "top"].includes(neutral)) {
          throw new Error(`draft neutral '${p.neutral}' is not one this worker knows (bottom or top)`);
        }
        const bb = body.boundingBox.bounds;
        // measured first: the drafter frees the shapes it was given, and this body is what `before` describes
        const before = R.measureVolume(body);
        const shift = neutral === "top" ? -bb[1][2] : -bb[0][2];
        const pull = neutral === "top" ? -1 : 1;
        let sh = body.translate([0, 0, shift]);
        /* The XZ plane faces -Y (NORMALS.XZ), so its own offset for a face at y is -y. The Studio passes +y here and
         * its call matches no face at all, which is why its four-sided draft stops at the second pair: the probe of
         * 13 Dec 2026 measured XZ at +20 unchanged and XZ at -20 removing 87.49 mm3, the wedge of one 5 deg face. */
        const pair = sides === "X" ? [["YZ", bb[1][0]], ["YZ", bb[0][0]]]
          : sides === "Y" ? [["XZ", -bb[1][1]], ["XZ", -bb[0][1]]]
            : [["YZ", bb[1][0]], ["YZ", bb[0][0]], ["XZ", -bb[1][1]], ["XZ", -bb[0][1]]];
        let done = 0;
        for (const [pl, c] of pair) {
          const was = R.measureVolume(sh);
          let next = null;
          try {
            // the drafter frees the shape it was given, so it gets a clone and the body goes on with its answer
            next = (sh.clone ? sh.clone() : sh).draft(pull * ang, (ff) => ff.inPlane(pl, c), "XY");
          } catch (e) {
            throw new Error(`the kernel could not draft the ${pl === "YZ" ? "X" : "Y"} face at `
              + `${round6(Math.abs(c))} mm by ${round6(ang)} deg: use a smaller angle, or a part whose side is flat `
              + "there");
          }
          if (!next || Math.abs(R.measureVolume(next) - was) < 1e-6) {
            throw new Error(`there is no flat ${pl === "YZ" ? "X" : "Y"} face at ${round6(Math.abs(c))} mm, so `
              + "nothing was drafted: draft works on the flat side faces of a prismatic body");
          }
          sh = next;
          done++;
        }
        body = sh.translate([0, 0, -shift]);
        const after = R.measureVolume(body), removed = before - after;
        record.drafts.push({ angle: ang, sides, neutral, faces: done, before, after, removed });
        built = `draft ${round6(ang)} deg on ${done} side face(s), ${neutral} neutral: ${round6(before)} mm3 to `
          + `${round6(after)} mm3 (${round6(removed)} mm3 removed)`;
      } else if (type === "split") {
        // Tier 1f: the Studio's split, ported. One big box each side of the plane, intersected and subtracted by the
        // kernel; both halves are measured, and the step refuses a plane that only touches the part.
        if (!body) throw new Error("split needs a body: build one first");
        const at = num(p.at);
        if (!Number.isFinite(at)) throw new Error("the split plane needs its position at, in mm");
        const plane = String(p.plane || "XY").toUpperCase();
        if (!["XY", "XZ", "YZ"].includes(plane)) throw new Error(`split plane '${p.plane}' is not XY, XZ or YZ`);
        const keep = String(p.keep || "positive").toLowerCase();
        if (!["positive", "negative"].includes(keep)) {
          throw new Error(`split keep '${p.keep}' is not one this worker knows (positive or negative)`);
        }
        const BIG = 1e5, lo = [-BIG, -BIG, -BIG], hi = [BIG, BIG, BIG];
        const cut = plane === "XZ" ? R.makeBox([lo[0], at, lo[2]], [hi[0], hi[1], hi[2]])
          : plane === "YZ" ? R.makeBox([at, lo[1], lo[2]], [hi[0], hi[1], hi[2]])
            : R.makeBox([lo[0], lo[1], at], [hi[0], hi[1], hi[2]]);
        const pos = body.intersect(cut), neg = body.cut(cut);
        const vp = weldVolume(pos), vn = weldVolume(neg);
        if (!(vp > 0 && vn > 0)) {
          throw new Error(`the plane at ${round6(at)} mm does not cut the part in two: move it inside the body`);
        }
        record.splits.push({ plane, at, positive: vp, negative: vn, keep });
        body = keep === "positive" ? pos : neg;
        lastTool = body;
        lastOp = "add";
        built = `split by ${plane} at ${round6(at)} mm: ${round6(vp)} mm3 on the positive side, ${round6(vn)} mm3 `
          + `on the negative side, this build keeps the ${keep} one`;
      } else if (type === "dome") {
        // Tier 1e: the Studio's dome, ported. The cap is a sphere of radius (a^2 + h^2) / 2h over the top face's own
        // equivalent circle, intersected with a prism of that face: what is added is the kernel's own intersection.
        if (!body) throw new Error("a dome stands on a body: build one first");
        const h = num(p.h);
        if (!(h > 0)) throw new Error("the dome height must be above 0 mm");
        const face = topFace(body);
        if (!face) throw new Error("a dome sits on the flat face that points +Z (the top of the part): this body has none");
        const area = R.measureArea(face);
        if (!(area > 0)) throw new Error("the top face has no area, so there is nothing to dome");
        const a = Math.sqrt(area / Math.PI), Rs = (a * a + h * h) / (2 * h);
        const c = face.boundingBox.center, z0 = Number(c[2]);
        const cap = R.makeSphere(Rs).translate([Number(c[0]), Number(c[1]), z0 - (Rs - h)]);
        // a prism from the face's own wire is a shell with negative volume, so the wire is turned into a face first
        const oc = R.getOC();
        const mf = new oc.BRepBuilderAPI_MakeFace(face.outerWire().wrapped, true); mf.Build();
        const pm = new oc.BRepPrimAPI_MakePrism(R.cast(mf.Face()).wrapped, new oc.gp_Vec(0, 0, h + 1)); pm.Build();
        const piece = cap.intersect(R.cast(pm.Shape()));
        const before = R.measureVolume(body), added = R.measureVolume(piece);
        if (!(added > 0)) throw new Error("the cap came out empty: the height is too small for the kernel tolerance");
        const op = OPS[String(p.op || "add").toLowerCase()];
        if (!op) throw new Error(`operation '${p.op}' not supported by the server kernel (a dome adds or cuts)`);
        body = op === "cut" ? body.cut(piece) : body.fuse(piece);
        lastTool = piece;
        lastOp = op;
        const after = R.measureVolume(body);
        record.domes.push({ h, area, radius: Rs, added, before, after, op });
        built = `dome ${round6(h)} mm on the +Z face (${round6(area)} mm2, sphere R${round6(Rs)} mm): `
          + `${round6(added)} mm3 ${op === "cut" ? "removed" : "added"}, body ${round6(before)} to ${round6(after)} mm3`;
      } else if (type === "vfillet") {
        // Tier 1d: one edge, a radius at each end. Ported line for line from the Studio's s21lVariableFillet, with the
        // builder's own refusal: a fillet that changed nothing, or that the kernel marks faulty, is an error.
        if (!body) throw new Error("a variable fillet rounds an edge of a body: build one first");
        const oc = R.getOC ? R.getOC() : null;
        if (!oc || !oc.BRepFilletAPI_MakeFillet) {
          throw new Error("this kernel has no fillet builder, so a variable fillet cannot be built here");
        }
        const edges = (body.edges || []).filter(Boolean);
        const k = Math.round(num(p.edge));
        if (!(Number.isFinite(k) && k >= 0 && k < edges.length)) {
          throw new Error(`edge ${Number.isFinite(k) ? k : p.edge} is not on this body: it has ${edges.length} `
            + `edge(s), numbered 0 to ${edges.length - 1}`);
        }
        const r1 = num(p.r1), r2 = p.r2 == null ? r1 : num(p.r2);
        if (!(r1 > 0) || !(r2 > 0)) throw new Error(`both radii must be above 0 mm; these are ${r1} and ${r2}`);
        const volBefore = R.measureVolume(body);
        const mk = new oc.BRepFilletAPI_MakeFillet(body.wrapped, oc.ChFi3d_FilletShape.ChFi3d_Rational);
        let done = false;
        try { mk.Add(r1, r2, edges[k].wrapped); mk.Build(); done = mk.IsDone ? !!mk.IsDone() : !!mk.HasResult(); }
        catch (e) { done = false; }
        const faulty = mk.NbFaultyContours ? mk.NbFaultyContours() : 0;
        if (!done || faulty > 0) {
          throw new Error(`the kernel cannot round edge ${k} from ${round6(r1)} to ${round6(r2)} mm: those radii do `
            + "not fit that edge, use smaller ones");
        }
        const shape = R.cast(mk.Shape());
        if (!shape) throw new Error(`the fillet on edge ${k} came back empty, so nothing was changed`);
        const volAfter = R.measureVolume(shape), removed = volBefore - volAfter;
        if (!(removed > 1e-9)) {
          throw new Error(`rounding edge ${k} from ${round6(r1)} to ${round6(r2)} mm removed no material, so nothing `
            + "was changed");
        }
        const constant = mk.IsConstant ? !!mk.IsConstant(1) : Math.abs(r1 - r2) < 1e-9;
        body = shape;
        lastTool = shape;
        lastOp = "add";
        record.vfillets.push({ edge: k, r1, r2, constant, faces: shape.faces.length, volBefore, volAfter, removed });
        built = `variable fillet on edge ${k}: ${round6(r1)} to ${round6(r2)} mm`
          + `${constant ? " (a constant fillet)" : ""}, ${shape.faces.length} faces, ${round6(removed)} mm3 removed`;
      } else if (type === "rib") {
        // Tier 1c: one straight line in a sketch, a flat wall across it. The corner points are the line's two ends
        // moved half the thickness to each side, so the wall is exactly as long as the line and centred on it.
        const prof = sketchFor(p, pending, sketches, "rib");
        const line = prof.points || [];
        if (line.length !== 2) {
          throw new Error(`a rib takes a sketch with exactly one straight line; this sketch has ${line.length} `
            + `point(s): draw one open line, then rib`);
        }
        const t = num(p.t), h = num(p.h);
        if (!(t > 0)) throw new Error("a rib needs its thickness t");
        if (!(h > 0)) throw new Error("a rib needs its height h");
        const [a, b] = line, len = Math.hypot(b[0] - a[0], b[1] - a[1]);
        if (!(len > 0)) throw new Error("the rib line has no length: its two ends are the same point");
        const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
        const nx = -Math.sin(ang), ny = Math.cos(ang);
        const corners = [[a[0] + nx * t / 2, a[1] + ny * t / 2], [b[0] + nx * t / 2, b[1] + ny * t / 2],
          [b[0] - nx * t / 2, b[1] - ny * t / 2], [a[0] - nx * t / 2, a[1] - ny * t / 2]];
        const tool = new R.Sketcher(prof.plane, prof.offset || 0).movePointerTo(corners[0])
          .lineTo(corners[1]).lineTo(corners[2]).lineTo(corners[3]).close().extrude(h);
        const op = OPS[String(p.op || "add").toLowerCase()];
        if (!op) throw new Error(`operation '${p.op}' not supported by the server kernel (a rib adds or cuts)`);
        const vol = weldVolume(tool);
        if (!(vol > 0)) throw new Error("the rib left no solid: check its length, thickness and height");
        body = body ? (op === "cut" ? body.cut(tool) : body.fuse(tool)) : tool;
        lastTool = tool;
        lastOp = op;
        record.ribs.push({ len: round6(len), t, h, at: [a, b], plane: prof.plane, volume: vol, op });
        if (!prof.named) pending = null;
        built = `rib ${round6(len)} x ${round6(t)} x ${round6(h)} mm on ${prof.plane}`
          + ` (${round6(vol)} mm3)${prof.named ? ` from sketch ${prof.id}` : ""}`;
      } else if (type === "cut" || type === "fuse") {
        if (!body) throw new Error(`no body to ${type}`);
        // A recipe that says `op: "cut"` on a cut step is saying the same thing twice, and real recipes did exactly
        // that (the seven-brief recording of 7 Dec 2026). The word is accepted, but it must agree with the step: the
        // step already fixes whether material is removed or added.
        const opWord = String(p.op ?? "").toLowerCase();
        const agrees = type === "cut"
          ? ["", "cut", "subtract", "remove"].includes(opWord)
          : ["", "add", "join", "fuse", "union"].includes(opWord);
        if (!agrees) {
          throw new Error(`a ${type} step ${type === "cut" ? "removes" : "adds"} material; op '${opWord}' is not `
            + `what this step does (use a push/extrude with op '${opWord}' if that is what you meant)`);
        }
        const other = step.other && typeof step.other.mesh === "function" ? step.other : null;
        let tool = other;
        let from = String(p.from || "").toLowerCase();
        if (!tool) {
          if (!pending && p.sketch == null) {
            throw new Error(`${type} needs a sketch: send a sketch step before it (or a shape)`);
          }
          const prof = sketchFor(p, pending, sketches, type);
          const depth = Math.abs(num(p.depth) || 0);
          if (!depth) throw new Error(`${type} needs its depth`);
          tool = prof.shape.extrude(depth);
          /* a pocket in from the top face: "top" is along the sketch plane's own normal, not always z */
          let start = null;
          if (from === "top") {
            const span = body ? alongNormal(body, prof.plane) : { hi: 0, n: NORMALS[prof.plane] || NORMALS.XY };
            const far = span.hi - depth;
            tool = tool.translate([span.n[0] * far, span.n[1] * far, span.n[2] * far]);
            start = { plane: prof.plane, along: far };
          } else if (Number.isFinite(num(p.z)) && num(p.z) !== 0) {
            if ((prof.plane || "XY") !== "XY") {
              throw new Error(`a z height is a height on XY; this sketch is on ${prof.plane}, so say from: "top"`);
            }
            tool = tool.translate([0, 0, num(p.z)]);
            start = { plane: "XY", along: num(p.z) };
          }
          record.cuts.push({ depth, op: type, z: start ? start.along : 0, from: from || null, plane: prof.plane });
          if (!prof.named) pending = null;
          built = `${type} ${round6(depth)} mm${from === "top" ? " from the top face" : ""}`
            + (prof.named ? ` (sketch ${prof.id})` : "");
        } else {
          built = `${type} a shape (${round6(depthTerm(tool))} mm3)`;
        }
        body = type === "cut" ? body.cut(tool) : body.fuse(tool);
        lastTool = tool;
        lastOp = type === "cut" ? "cut" : "add";
      } else if (type === "translate") {
        if (!body) throw new Error("no body to move");
        const by = pt3(p.by) || [0, 0, 0];
        // A later `pattern {feature: "last"}` or `mirror` copies the solid feature, not the body: unless it moves
        // with the body it would be copied where it was first built, and the part would be silently wrong. The
        // clone is taken first: translating frees the old shape, and on an additive first feature the tool IS the
        // body, so cloning it afterwards would copy a deleted object.
        const moved = lastTool ? lastTool.clone().translate(by) : null;
        body = body.translate(by);
        lastTool = moved;
        built = `move the body and the preceding ${lastOp} feature by ${vec(by)}`;
      } else if (type === "mirror") {
        if (!body || !lastTool) throw new Error("mirror needs a preceding solid feature to copy");
        const plane = String(p.plane || "YZ").toUpperCase();
        if (!["YZ", "XZ", "XY"].includes(plane)) throw new Error(`mirror plane '${p.plane}' is not YZ, XZ or XY`);
        // Port Studio Repeat(kind=mirror): mirror the preceding feature tool, then apply it to the current body.
        // Preserve the original body; an add-feature mirror joins the copy and a cut-feature mirror removes it.
        const copy = lastTool.clone().mirror(plane, [0, 0, 0]);
        body = lastOp === "cut" ? body.cut(copy) : body.fuse(copy);
        built = `mirror the preceding ${lastOp} feature across ${plane} through the origin`;
      } else if (type === "form") {
        // Sheet metal tier 2, the Studio's forming tool: a punch pressed into the sheet's top face.
        if (!body) throw new Error("a forming tool needs a sheet: build the plate first");
        const d = num(p.d), dep = num(p.depth);
        if (!(d > 0) || !(dep > 0)) throw new Error("a form needs its punch diameter d and its depth");
        if (!(dep < d / 2)) {
          throw new Error(`a ${round6(dep)} mm form on Ø${round6(d)} is deeper than its radius: use a depth under `
            + `${round6(d / 2)} mm`);
        }
        const at = pt3(p.at) || [0, 0, 0], bb = body.boundingBox.bounds;
        const zTop = Number.isFinite(num(p.z)) ? num(p.z) : bb[1][2];
        if (!(at[0] - d / 2 > bb[0][0] - 1e-6 && at[0] + d / 2 < bb[1][0] + 1e-6
          && at[1] - d / 2 > bb[0][1] - 1e-6 && at[1] + d / 2 < bb[1][1] + 1e-6)) {
          throw new Error(`the forming tool at ${round6(at[0])}, ${round6(at[1])} is not fully on the sheet `
            + `(X ${round6(bb[0][0])}..${round6(bb[1][0])}, Y ${round6(bb[0][1])}..${round6(bb[1][1])})`);
        }
        const Rs = (d * d / 4 + dep * dep) / (2 * dep);
        let cap = R.makeSphere(Rs).translate([at[0], at[1], zTop + dep - Rs]);
        cap = cap.cut(R.makeBox([at[0] - Rs - 1, at[1] - Rs - 1, zTop - 2 * Rs - 2],
          [at[0] + Rs + 1, at[1] + Rs + 1, zTop]));
        const kind = String(p.kind || "emboss").toLowerCase();
        if (kind === "lance") {
          cap = cap.cut(R.makeBox([at[0], at[1] - Rs - 1, bb[0][2] - 1], [at[0] + Rs + 1, at[1] + Rs + 1, zTop + Rs + 1]));
        } else if (kind !== "emboss") {
          throw new Error(`form kind '${p.kind}' is not one this worker builds (emboss or lance)`);
        }
        const vol = weldVolume(cap);
        if (!(vol > 0)) throw new Error("the forming tool left no material: check the diameter and the depth");
        body = body.fuse(cap);
        lastTool = cap;
        lastOp = "add";
        record.forms.push({ kind, d, depth: dep, radius: Rs, at: [at[0], at[1], zTop], volume: vol });
        built = `${kind} Ø${round6(d)} x ${round6(dep)} mm at ${vec([at[0], at[1]])}, punch radius `
          + `${round6(Rs)} mm (${round6(vol)} mm3)`;
      } else if (["member", "endcap", "gusset", "weld", "weldtrim"].includes(type)) {
        // P1c: the Studio's weldment steps, on the same profile table and the same geometry (weldments.mjs).
        const prof = WELD_PROFILES[String(p.profile || "")];
        if (!prof) {
          throw new Error(`profile '${p.profile}' is not one the weldment table holds `
            + `(${Object.keys(WELD_PROFILES).join(", ")})`);
        }
        const lines = weldLines(p.lines);
        const z = Number.isFinite(num(p.origin)) ? num(p.origin) : 0;
        const op = OPS[String(p.op || "add").toLowerCase()];
        if (!op) throw new Error(`operation '${p.op}' not supported by the server kernel (a weldment adds or cuts)`);
        const add = (t) => { body = body ? (op === "cut" ? body.cut(t) : body.fuse(t)) : t; };
        if (type === "member") {
          const w = weldWidth(prof), ends = memberEnds(lines);
          let made = 0;
          const cut = [];
          for (const [a, b] of lines) {
            const dx = b[0] - a[0], dy = b[1] - a[1], len0 = Math.hypot(dx, dy);
            if (!(len0 > 1e-6)) continue;
            const ux = dx / len0, uy = dy / len0;
            const ca = p.trim === "miter" && ends.shared(a) ? w / 2 : 0;
            const cb = p.trim === "miter" && ends.shared(b) ? w / 2 : 0;
            const len = len0 - ca - cb;
            if (!(len > 0.5)) {
              throw new Error(`a ${round6(len0)} mm member is shorter than its trims (${round6(ca + cb)} mm): `
                + "use a smaller profile or trim: none");
            }
            add(weldMemberSolid(R, prof, len)
              .rotate(Math.atan2(dy, dx) * 180 / Math.PI, [0, 0, 0], [0, 0, 1])
              .translate([a[0] + ux * ca, a[1] + uy * ca, z]));
            record.members.push({ profile: p.profile, len, at: [round6(a[0]), round6(a[1]), z] });
            cut.push({ profile: p.profile, len });
            made++;
          }
          if (!made) throw new Error("no member was built from these lines");
          built = `${made} member(s) ${p.profile}${p.trim === "miter" ? ", trimmed at shared corners" : ""}`;
        } else if (type === "endcap") {
          const w = weldWidth(prof), t = num(p.t);
          if (!(t > 0)) throw new Error("an end cap needs its plate thickness t");
          let n = 0;
          for (const [a, b] of lines) {
            for (const end of [a, b]) {
              const plate = prof.kind === "chs"
                ? R.makeCylinder(prof.d / 2, t, [end[0] - t / 2, end[1], z], [1, 0, 0])
                : R.makeBox([end[0] - t / 2, end[1] - w / 2, z - w / 2], [end[0] + t / 2, end[1] + w / 2, z + w / 2]);
              add(plate);
              n++;
            }
          }
          built = `${n} end cap(s), ${t} mm plate, ${p.profile}`;
        } else if (type === "gusset" || type === "weld") {
          const bead = type === "weld", at = weldAt(p.corner);
          if (bead && prof.kind !== "shs") {
            throw new Error("a fillet bead needs two flat faces that meet at a right angle: pick an SHS profile");
          }
          if (!bead && prof.kind === "chs") {
            throw new Error("a gusset plate sits on a flat face, and a round tube (CHS) has none: pick SHS, L, UPN or IPE");
          }
          const k = weldCorner(lines.map(([a, b]) => ({ t: "line", a, b })), at[0], at[1]);
          if (!k) {
            throw new Error(`no two straight lines meet at (${at[0]}, ${at[1]}): type a corner two lines share`);
          }
          const solid = bead ? weldBeadSolid(R, k, prof, num(p.leg), z)
            : weldGussetSolid(R, k, prof, num(p.lg), num(p.lh), num(p.t), z);
          const vol = weldVolume(solid);
          const before = body ? weldVolume(body) : 0;
          add(solid);
          const grew = body ? weldVolume(body) - before : 0;
          record.welds.push({ kind: bead ? "bead" : "gusset", profile: p.profile, corner: at, volume: vol, grew });
          built = bead ? `fillet bead ${p.profile}, leg ${num(p.leg)} mm at ${vec(at)} (${round6(vol)} mm3)`
            : `gusset ${p.profile} ${num(p.lg)} x ${num(p.lh)} x ${num(p.t)} mm at ${vec(at)} (${round6(vol)} mm3)`;
        } else {
          if (!body) throw new Error("weldtrim cuts a built member: build the frame first");
          const w = weldWidth(prof), ext = Math.max(0, num(p.extend) || 0);
          let cut = 0, cuts = 0;
          for (const [a, b] of lines) {
            const dx = b[0] - a[0], dy = b[1] - a[1], len0 = Math.hypot(dx, dy);
            if (!(len0 > 1e-6)) continue;
            const ux = dx / len0, uy = dy / len0;
            const box = R.makeBox([-ext, -w / 2, -w / 2], [len0 + ext, w / 2, w / 2])
              .rotate(Math.atan2(dy, dx) * 180 / Math.PI, [0, 0, 0], [0, 0, 1])
              .translate([a[0] - ux * ext, a[1] - uy * ext, z]);
            const before = weldVolume(body);
            body = body.cut(box);
            const took = before - weldVolume(body);
            if (took > 1e-6) { cut += took; cuts++; }
          }
          if (!cuts) throw new Error("the cutter did not reach the body: move the cutting line, or extend it further");
          const n = body.solids && body.solids.length != null ? body.solids.length : 1;
          if (n !== 1) {
            throw new Error(`that cut leaves ${n} separate solids: move the cutting line so it cuts an end or an "
              + "edge, not across the whole part`);
          }
          built = `weldtrim ${p.profile}: removed ${round6(cut)} mm3 in ${cuts} place(s)`;
        }
        // A weldment step is not a "last feature": a pattern or a mirror of it would copy the whole frame, so a
        // later `pattern {feature: "last"}` names the step before the frame instead.
        lastTool = null;
        lastOp = "add";
      }
    } catch (e) {
      const msg = String((e && e.message) || e).slice(0, 400);
      throw new Error(`step ${id} (${type}): ${msg}`);
    }
    record.steps.push({ id, type, p });
    record.built.push({ id, type, summary: built });
  }
  if (!body) throw new Error("the recipe built no solid");
  if (typeof body.mesh !== "function") throw new Error("the recipe built no solid");
  // P1c: the cut list is a result of the build. Its mass uses the profile table's own A (the kernel's section is
  // simplified), and the section summary shows the difference instead of hiding it.
  record.cutlist = weldCutList(record.members);
  record.section = weldSectionSummary(record.members);
  let summary = record.built.map((b) => `${b.id} ${b.type}: ${b.summary}`).join("; ");
  if (record.cutlist.length) {
    summary += `; cut list: ${record.cutlist.map((r) => `${r.qty} x ${r.profile} ${r.len} mm = ${round6(r.mass_g)} g`)
      .join(", ")}`;
    if (record.section) {
      summary += ` (section: kernel ${round6(record.section.kernel_mm3)} mm3 vs table A ${round6(record.section.table_mm3)} mm3, `
        + `delta ${record.section.delta_pct.toFixed(1)} %)`;
    }
  }
  if (record.welds.length) {
    summary += `; welds: ${record.welds.map((w) => `${w.kind} ${round6(w.volume)} mm3`).join(", ")}`;
  }
  return { body, record, built: record.built, summary, warnings };
}

/** The flat face that points +Z with the highest centre: the face a dome or an emboss stands on. */
function topFace(body) {
  const faces = (body && body.faces) || [];
  let best = null, bz = -Infinity;
  for (const fc of faces) {
    let n = null;
    try { n = fc.normalAt && fc.normalAt(); } catch (e) { n = null; }
    const nn = n && (Array.isArray(n) ? n : typeof n.toTuple === "function" ? n.toTuple() : [n.x, n.y, n.z]);
    if (!nn || !(Number(nn[2]) > 0.999)) continue;
    const c = fc.boundingBox && fc.boundingBox.center;
    const z = c ? Number(c[2]) : 0;
    if (z > bz) { bz = z; best = fc; }
  }
  return best;
}

function depthTerm(shape) {
  try { return R.measureVolume(shape); } catch (e) { return 0; }
}

/* ---------------------------------------------------------------- edge selection */

/** The edges a dress-up applies to, as replicad wants them: a finder function, not a list of edges.
 *
 * "vertical" is a prism's four corners - the R5 outer corners of an enclosure - and is found by a bounding box that
 * has no extent in x or y; "top"/"bottom" are the edges lying in the body's top/bottom face; "all" is every straight
 * edge. (replicad's `parallelTo` filters by plane, not direction, so asking it for "Z" quietly returned all twelve
 * edges and rounded the top and bottom faces too.) `near` picks the edges nearest one point, so a fillet can go on
 * the one edge that matters instead of every edge of its class.
 */
function edgeSelection(body, p, type) {
  const which = String(p.edges ?? "vertical").toLowerCase();
  const near = pt3(p.near);
  const tol = Number.isFinite(num(p.near_tol)) ? num(p.near_tol) : 1;
  const bb = body.boundingBox.bounds;
  const edges = body.edges || [];
  const mid = (element) => {
    const b = element.boundingBox.bounds;
    return [(b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2, (b[0][2] + b[1][2]) / 2];
  };
  let pred;
  let describe;
  if (near) {
    const d = (element) => {
      const m = mid(element);
      return Math.hypot(m[0] - near[0], m[1] - near[1], m[2] - near[2]);
    };
    // within the tolerance is "near"; without one, the single closest edge - the point a recipe names is a place,
    // and rounding the whole body instead would be the silent wrong feature. The test is geometric, not an identity
    // on the edge objects: the finder hands back its own wrappers.
    const closest = edges.length ? Math.min(...edges.map(d)) : Infinity;
    const limit = closest <= tol ? tol : closest + 1e-6;
    pred = ({ element }) => d(element) <= limit + 1e-9;
    describe = `nearest ${near.map((n) => round6(n)).join(", ")}`;
  } else if (["all", "line", "lines", "any"].includes(which)) {
    // straight edges only: a cylinder's circular rim is not a corner a chamfer is drawn on
    pred = ({ element }) => element.geomType == null || element.geomType === "LINE";
    describe = "all";
  } else if (["top", "atas", "z+"].includes(which)) {
    pred = ({ element }) => {
      const b = element.boundingBox.bounds;
      return Math.abs(b[0][2] - bb[1][2]) < 1e-6 && Math.abs(b[1][2] - bb[1][2]) < 1e-6;
    };
    describe = "top";
  } else if (["bottom", "bawah", "z-"].includes(which)) {
    pred = ({ element }) => {
      const b = element.boundingBox.bounds;
      return Math.abs(b[0][2] - bb[0][2]) < 1e-6 && Math.abs(b[1][2] - bb[0][2]) < 1e-6;
    };
    describe = "bottom";
  } else if (["vertical", "vertikal", "corner", "corners", "sudut", ""].includes(which)) {
    pred = ({ element }) => {
      const b = element.boundingBox.bounds;
      return Math.abs(b[1][0] - b[0][0]) < 1e-6 && Math.abs(b[1][1] - b[0][1]) < 1e-6;
    };
    describe = "vertical";
  } else {
    throw new Error(`edge selection '${p.edges}' is not one this worker knows (vertical, top, bottom, all, or near)`);
  }
  const count = edges.filter((e) => pred({ element: e })).length;
  return {
    count,
    describe,
    available: edges.length,
    finder: (finder) => finder.when(pred),
  };
}

function topOf(shape) {
  try { return shape.boundingBox.bounds[1][2]; } catch (e) { return 100; }
}

export const measure = {
  volume: (s) => R.measureVolume(s),
  area: (s) => R.measureArea(s),
  bounds: (s) => s.boundingBox.bounds,
};

export { R as kernel, patternCentres };
