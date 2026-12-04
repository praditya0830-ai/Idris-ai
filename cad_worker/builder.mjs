/* The recipe builder: the feature vocabulary of the Studio's feature tree, built with the same kernel.
 *
 * A recipe is `{steps: [{id, type, p}]}`. The builder keeps one body, runs each step against it, and records what
 * the step was, so a measurement can be explained (which feature set the wall, where the holes are) instead of
 * only being a number. A step the builder does not know is reported by name, never skipped silently: a partly built
 * part that looks finished is the one failure this must not have.
 */
import * as R from "replicad";

export const STEP_TYPES = [
  "sketch", "push", "extrude", "revolve", "hole", "wall", "fillet", "chamfer", "cut", "fuse", "translate",
];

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

/** Build a recipe -> {body, record, warnings}. Throws with the step id and its type when the kernel refuses. */
export function build(steps) {
  if (!Array.isArray(steps) || !steps.length) throw new Error("the recipe has no steps");
  let body = null;
  let pending = null;                      // the sketch waiting for push / revolve
  const record = { steps: [], holes: [], profile: null, plane: null, wall: null, depth: null, outer_d: null };
  const warnings = [];

  for (const raw of steps) {
    const step = raw && typeof raw === "object" ? raw : {};
    const type = String(step.type || step.name || "").toLowerCase();
    const p = step.p || step.params || step.args || {};
    const id = String(step.id != null ? step.id : record.steps.length + 1);
    if (!STEP_TYPES.includes(type)) {
      throw new Error(`step ${id}: '${type}' is not a feature this worker builds (it builds ${STEP_TYPES.join(", ")})`);
    }
    try {
      if (type === "sketch") {
        const got = sketchOf({ ...p, id });
        if (got.circle || got.rect) {
          const at = got.at || [0, 0];
          const plane = String(p.plane || "XY").toUpperCase();
          const make = got.circle
            ? new R.Sketcher(plane).movePointerTo([at[0] + got.circle / 2, at[1]])
              .circle(got.circle / 2, [at[0] + got.circle / 2, at[1]])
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
        const depth = num(p.depth ?? p.d ?? 10);
        body = pending.extrude(depth);
        record.depth = depth;
        pending = null;
      } else if (type === "revolve") {
        if (!pending) throw new Error("no sketch to revolve");
        body = pending.revolve(pt3(p.axis) || [0, 0, 1], p.config || {});
        record.profile = { ...(record.profile || {}), revolved: true };
        pending = null;
      } else if (type === "hole") {
        if (!body) throw new Error("no body to cut the hole in");
        const d = num(p.d ?? p.diameter);
        const at = pts([p.at || [p.x ?? 0, p.y ?? 0]])[0];
        const thru = p.thru !== false;
        const depth = thru ? topOf(body) + 2 : num(p.depth ?? 0);
        const tool = R.makeCylinder(d / 2, depth, [at[0], at[1], thru ? -1 : num(p.z ?? 0)]);
        body = body.cut(tool);
        record.holes.push({ d, at, thru, depth });
      } else if (type === "wall") {
        // shelling is a Studio kernel feature (makeOffset/shell); until it is here, a wall recipe must say so
        throw new Error(`wall ${num(p.t ?? p.thickness)} mm: shelling is not in this build yet `
          + `(the Studio's wall/sheet-metal feature is); the wall is measured from the revolve profile instead`);
      } else if (type === "fillet") {
        if (!body) throw new Error("no body to fillet");
        const r = num(p.r ?? p.radius);
        body = body.fillet(r, (p.edges || body.edges).filter((e) => e.geomType === "LINE"));
      } else if (type === "chamfer") {
        if (!body) throw new Error("no body to chamfer");
        body = body.chamfer(num(p.d ?? p.size), (p.edges || body.edges).filter((e) => e.geomType === "LINE"));
      } else if (type === "cut" || type === "fuse") {
        if (!body) throw new Error(`no body to ${type}`);
        const other = step.other && typeof step.other.mesh === "function" ? step.other : null;
        if (!other) throw new Error(`${type} needs a shape, and a recipe passes only its own steps`);
        body = type === "cut" ? body.cut(other) : body.fuse(other);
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

function topOf(shape) {
  try { return shape.boundingBox.bounds[1][2]; } catch (e) { return 100; }
}

export const measure = {
  volume: (s) => R.measureVolume(s),
  area: (s) => R.measureArea(s),
  bounds: (s) => s.boundingBox.bounds,
};

export { R as kernel };
