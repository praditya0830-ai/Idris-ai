/* The recipe builder: the feature vocabulary of the Studio's feature tree, built with the same kernel.
 *
 * A recipe is `{steps: [{id, type, p}]}`. The builder keeps one body, runs each step against it, and records what
 * the step was, so a measurement can be explained (which feature set the wall, where the holes are) instead of
 * only being a number. A step the builder does not know is reported by name, never skipped silently: a partly built
 * part that looks finished is the one failure this must not have.
 *
 * Part 2a of 5 Dec 2026 (kernel cut and hole): a `push`/`extrude` with `op: "cut"` removes material, a `cut` step
 * takes the sketch before it, `hole` cuts through or to a depth, and a `pattern` step repeats holes on a circle
 * ("8 x M6 on a PCD 95") or along a line ("4 holes in a row"), or at the corners of what is built so far. An
 * operation outside the list is refused with its name - "operation X not supported by the server kernel" - so a
 * recipe the server cannot build says so instead of coming back half built.
 */
import * as R from "replicad";

export const STEP_TYPES = [
  "sketch", "push", "extrude", "revolve", "hole", "pattern", "wall", "fillet", "chamfer", "cut", "fuse",
  "translate",
];

const PATTERN_KINDS = ["circle", "linear", "corner"];
// A pattern's holes are cut at the numbers the recipe states, so its centres come back exactly: no accumulated
// floating point, which would make "8 holes 45 degrees apart" fail its own test.
const round6 = (v) => Math.round(v * 1e6) / 1e6;

const num = (v) => (typeof v === "number" ? v : Number(v));
const pts = (list) => (Array.isArray(list) ? list.map((p) => [num(p[0]), num(p[1])]) : []);
const PLANES = { XY: "XY", XZ: "XZ", YZ: "YZ" };

function sketchOf(p) {
  let s = new R.Sketcher(PLANES[String(p.plane || "XY").toUpperCase()] || "XY");
  const points = pts(p.points || p.pts);
  if (!points.length) {
    // a rectangle/circle sketch can also be given as parameters
    if (p.shape === "circle") return { circle: num(p.d ?? p.diameter), at: pts([p.at || [0, 0]])[0] };
    if (p.shape === "rect" || p.w != null) return { rect: [num(p.w), num(p.h)], at: pts([p.at || [0, 0]])[0] };
    throw new Error(`sketch ${p.id || ""} has no points`);
  }
  s = s.movePointerTo(points[0]).lineTo(points[1]);
  for (const q of points.slice(2)) s = s.lineTo(q);
  if (p.closed !== false) s = s.close();
  return { sketch: s };
}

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
    return out;
  }
  if (["linear", "row", "line", "baris"].includes(kind)) {
    const at = pts([p.at || p.start || [0, 0]])[0];
    const dx = num(p.dx ?? p.spacing ?? p.spacing_mm ?? p.pitch) || 0;
    const dy = num(p.dy) || 0;
    for (let i = 0; i < count; i++) out.push([round6(at[0] + i * dx), round6(at[1] + i * dy)]);
    return out;
  }
  if (["corner", "corners", "rect", "rectangle", "sudut"].includes(kind)) {
    const bb = body.boundingBox.bounds;
    const inset = num(p.inset ?? p.margin) || 0;
    const xs = [bb[0][0] + inset, bb[1][0] - inset];
    const ys = [bb[0][1] + inset, bb[1][1] - inset];
    for (const x of xs) for (const y of ys) out.push([round6(x), round6(y)]);
    return out;
  }
  throw new Error(`pattern '${kind}' is not one this worker builds (${PATTERN_KINDS.join(", ")})`);
}

/** Build a recipe -> {body, record, warnings}. Throws with the step id and its type when the kernel refuses. */
export function build(steps) {
  if (!Array.isArray(steps) || !steps.length) throw new Error("the recipe has no steps");
  let body = null;
  let pending = null;                      // the sketch waiting for push / revolve / cut
  const record = { steps: [], holes: [], cuts: [], profile: null, plane: null, wall: null, depth: null,
    outer_d: null };
  const warnings = [];
  const OPS = { add: "add", new: "add", join: "add", fuse: "add", union: "add", none: "add", "": "add",
    cut: "cut", subtract: "cut" };

  for (const raw of steps) {
    const step = raw && typeof raw === "object" ? raw : {};
    const type = String(step.type || step.name || "").toLowerCase();
    const p = step.p || step.params || step.args || {};
    const id = String(step.id != null ? step.id : record.steps.length + 1);
    if (!STEP_TYPES.includes(type)) {
      throw new Error(`step ${id}: operation '${type}' not supported by the server kernel `
        + `(it builds ${STEP_TYPES.join(", ")})`);
    }
    try {
      if (type === "sketch") {
        const got = sketchOf({ ...p, id });
        if (got.circle || got.rect) {
          const at = got.at || [0, 0];
          const plane = String(p.plane || "XY").toUpperCase();
          // A circle is a drawing on its plane (replicad's Sketcher pen has no circle arc here), and a Sketch
          // extrudes and revolves exactly like a Sketcher does.
          // drawCircle's second argument is not its centre; a drawing is moved to the hole's place, then put on the
          // plane. (A circle drawn at the origin and cut at (40, 25) once removed a quarter of its volume.)
          const make = got.circle
            ? R.drawCircle(got.circle / 2).translate([at[0], at[1]]).sketchOnPlane(plane)
            : new R.Sketcher(plane).movePointerTo(at).hLineTo(at[0] + got.rect[0])
              .vLineTo(at[1] + got.rect[1]).hLineTo(at[0]).close();
          pending = make;
        } else {
          pending = got.sketch;
        }
        record.plane = String(p.plane || "XY").toUpperCase();
        record.profile = { points: pts(p.points || p.pts), plane: record.plane, closed: p.closed !== false };
      } else if (type === "push" || type === "extrude") {
        if (!pending) throw new Error("no sketch to extrude");
        const depth = Math.abs(num(p.depth ?? p.d ?? p.dist) || 0);
        if (!depth) throw new Error("an extrude needs a depth");
        const op = String(p.op ?? p.operation ?? "add").toLowerCase();
        const how = OPS[op];
        if (!how) throw new Error(`operation '${op}' not supported by the server kernel `
          + "(a push adds or cuts)");
        let tool = pending.extrude(depth);
        // `z: "top"` starts the cut at the top face, the way a Studio pocket goes in from the top; a number is an
        // absolute height, so a cut can also stop short of a floor the recipe states.
        const zRaw = p.z ?? p.at_z;
        const z = zRaw === "top" ? (body ? topOf(body) - depth : 0) : num(zRaw);
        if (Number.isFinite(z) && z !== 0) tool = tool.translate([0, 0, z]);
        body = body ? (how === "cut" ? body.cut(tool) : body.fuse(tool)) : tool;
        record.depth = depth;
        record.cuts.push({ depth, op: how, z: Number.isFinite(z) ? z : 0 });
        pending = null;
      } else if (type === "revolve") {
        if (!pending) throw new Error("no sketch to revolve");
        body = pending.revolve(pt3(p.axis) || [0, 0, 1], p.config || {});
        record.profile = { ...(record.profile || {}), revolved: true };
        pending = null;
      } else if (type === "hole") {
        if (!body) throw new Error("no body to cut the hole in");
        const d = num(p.d ?? p.diameter);
        if (!Number.isFinite(d) || d <= 0) throw new Error("a hole needs its diameter");
        const at = pts([p.at || [p.x ?? 0, p.y ?? 0]])[0];
        const mode = String(p.depthMode || "").toLowerCase();
        const thru = p.thru !== false && mode !== "blind" && mode !== "buta";
        const top = topOf(body);
        const depth = thru ? top + 2 : num(p.depth);
        if (!thru && (!Number.isFinite(depth) || depth <= 0)) throw new Error("a blind hole needs its depth");
        const z = thru ? -1 : (Number.isFinite(num(p.z)) ? num(p.z) : top - depth);
        body = body.cut(R.makeCylinder(d / 2, depth, [at[0], at[1], z]));
        record.holes.push({ d, at, thru, depth });
      } else if (type === "pattern") {
        if (!body) throw new Error("no body to cut the pattern in");
        const d = num(p.d ?? p.diameter);
        if (!Number.isFinite(d) || d <= 0) throw new Error("a pattern needs the hole diameter");
        const mode = String(p.depthMode || "").toLowerCase();
        const thru = p.thru !== false && mode !== "blind" && mode !== "buta";
        const top = topOf(body);
        const depth = thru ? top + 2 : num(p.depth);
        if (!thru && (!Number.isFinite(depth) || depth <= 0)) throw new Error("a blind pattern needs its depth");
        const z = thru ? -1 : (Number.isFinite(num(p.z)) ? num(p.z) : top - depth);
        const centres = patternCentres(p, body);
        if (!centres.length) throw new Error("the pattern has no hole");
        let tool = null;
        for (const at of centres) {
          const cyl = R.makeCylinder(d / 2, depth, [at[0], at[1], z]);
          tool = tool ? tool.fuse(cyl) : cyl;
        }
        body = body.cut(tool);
        for (const at of centres) record.holes.push({ d, at, thru, depth });
        record.cuts.push({ depth, op: "pattern", count: centres.length,
          kind: String(p.kind || p.pattern || "circle").toLowerCase() });
      } else if (type === "wall") {
        if (!body) throw new Error("no body to shell");
        const t = num(p.t ?? p.thickness ?? p.wall_t);
        if (!Number.isFinite(t) || t <= 0) throw new Error("a wall needs its thickness");
        const open = String(p.open ?? "top").toLowerCase();
        const face = {
          top: "XY", atas: "XY", "z+": "XY", bottom: "XY", bawah: "XY", "z-": "XY",
        }[open];
        if (open === "none" || open === "closed") {
          throw new Error("a closed shell has no open face, so there is no cavity to make (say which face is open: "
            + "top, bottom)");
        }
        if (!face) throw new Error(`open face '${open}' is not one this worker shells (top, bottom)`);
        const at = ["bottom", "bawah", "z-"].includes(open) ? 0 : topOf(body);
        // A wall is a shell with one face removed: the top of an enclosure, or the bottom of a tray.
        body = body.shell(t, (finder) => finder.inPlane("XY", at));
        record.wall = t;
        record.cuts.push({ depth: null, op: "shell", t, open });
      } else if (type === "fillet") {
        if (!body) throw new Error("no body to fillet");
        const r = num(p.r ?? p.radius);
        if (!Number.isFinite(r) || r <= 0) throw new Error("a fillet needs its radius");
        body = body.fillet(r, edgeFilter(p.edges || p.which));
      } else if (type === "chamfer") {
        if (!body) throw new Error("no body to chamfer");
        body = body.chamfer(num(p.d ?? p.size), edgeFilter(p.edges || p.which));
      } else if (type === "cut" || type === "fuse") {
        if (!body) throw new Error(`no body to ${type}`);
        const other = step.other && typeof step.other.mesh === "function" ? step.other : null;
        let tool = other;
        if (!tool) {
          if (!pending) throw new Error(`${type} needs a sketch: send a sketch step before it (or a shape)`);
          const depth = Math.abs(num(p.depth ?? p.dist ?? p.d) || 0);
          if (!depth) throw new Error(`${type} needs its depth`);
          tool = pending.extrude(depth);
          const z = num(p.z);
          if (Number.isFinite(z) && z !== 0) tool = tool.translate([0, 0, z]);
          record.cuts.push({ depth, op: type, z: Number.isFinite(z) ? z : 0 });
          pending = null;
        }
        body = type === "cut" ? body.cut(tool) : body.fuse(tool);
      } else if (type === "translate") {
        if (!body) throw new Error("no body to move");
        body = body.translate(pt3(p.by || p.d) || [0, 0, 0]);
      }
    } catch (e) {
      const msg = String((e && e.message) || e).slice(0, 300);
      throw new Error(`step ${id} (${type}): ${msg}`);
    }
    record.steps.push({ id, type, p });
  }
  if (!body) throw new Error("the recipe built no solid");
  if (typeof body.mesh !== "function") throw new Error("the recipe built no solid");
  return { body, record, warnings };
}

function pt3(v) {
  if (!v) return null;
  if (Array.isArray(v)) return [num(v[0]), num(v[1]), num(v[2] ?? 0)];
  return null;
}

/** The edges a dress-up applies to, as replicad wants them: a finder function, not a list of edges.
 *
 * "vertical" is a prism's four corners - the R5 outer corners of an enclosure - and is found by a bounding box that
 * has no extent in x or y; "all" is every straight edge. (replicad's `parallelTo` filters by plane, not direction,
 * so asking it for "Z" quietly returned all twelve edges and rounded the top and bottom faces too.)
 */
function edgeFilter(which) {
  const kind = String(which || "vertical").toLowerCase();
  if (["all", "line", "lines", "any", ""].includes(kind)) {
    return (finder) => finder.ofCurveType("LINE");
  }
  if (!["vertical", "vertikal", "corner", "corners", "sudut"].includes(kind)) {
    throw new Error(`edge selection '${which}' is not one this worker knows (vertical, all)`);
  }
  return (finder) => finder.when(({ element }) => {
    const bb = element.boundingBox.bounds;
    return Math.abs(bb[1][0] - bb[0][0]) < 1e-6 && Math.abs(bb[1][1] - bb[0][1]) < 1e-6;
  });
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
