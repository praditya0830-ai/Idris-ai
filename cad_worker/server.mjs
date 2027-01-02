/* The CAD worker's HTTP surface: build, measure, render and STEP, one small service.
 *
 * The kernel is loaded once at start (OpenCascade's wasm, ~15 s cold), so the container's startup probe waits for
 * /health to say `kernel: "ready"`. Everything is millimetres; nothing is cached, so a measurement always describes
 * the recipe that was sent.
 */
import http from "node:http";
import fs from "node:fs";
import { randomBytes } from "node:crypto";
import { createRequire } from "node:module";
import * as R from "replicad";
import opencascade from "replicad-opencascadejs";
import { build, STEP_TYPES, STEP_SCHEMA } from "./builder.mjs";
import { studioPart, studioAssembly, studioStep, studioBuilder } from "./studio_api.mjs";
import { measurePart, clash, measureFaces } from "./measure.mjs";
import { renderPNG, VIEWS, SIZE } from "./render.mjs";
import { cloudRunIdentityToken } from "./google_identity.mjs";

import { assemblyCheck, GAP_MIN } from "./assembly.mjs";
import { dfmChecks, MACHINED_PROCESSES, POWDER_BED_PROCESSES, CAST_PROCESSES, POWDER_ESCAPE_MIN_MM } from "./dfm.mjs";

const require = createRequire(import.meta.url);
const PORT = Number(process.env.PORT || 8080);
const TOKEN = process.env.IDRIS_CAD_WORKER_TOKEN || "";
// Part 1 of 6 Dec 2026: a code part is executed by the separate, isolated `idris-code-runner` service, never in
// this process. Without that service configured, `POST /code` refuses instead of running code here.
const codeRunnerUrl = () => String(process.env.IDRIS_CODE_RUNNER_URL || "").replace(/\/+$/, "");
const MAX_BODY = Number(process.env.IDRIS_CAD_WORKER_MAX_BODY || 8 * 1024 * 1024);
const MAX_STEPS = Number(process.env.IDRIS_CAD_WORKER_MAX_STEPS || 400);
const COMMIT = process.env.IDRIS_COMMIT || process.env.GIT_COMMIT || "dev";
const started = Date.now();

/* The built solid as a binary STL (Part 1 of 10 Dec 2026): the Studio draws this exact mesh, so the picture and the
 * measured numbers describe one solid. The mesh is `{vertices: [x,y,z,…], triangles: [i,j,k,…]}` in mm. */
function stlOf(mesh) {
  if (!mesh || !mesh.vertices || !mesh.triangles) return null;
  const v = mesh.vertices, t = mesh.triangles;
  const n = Math.floor(t.length / 3);
  const buf = Buffer.alloc(84 + n * 50);
  buf.writeUInt32LE(n, 80);
  let o = 84;
  for (let i = 0; i < n; i++) {
    const a = t[i * 3] * 3, b = t[i * 3 + 1] * 3, c = t[i * 3 + 2] * 3;
    const ux = v[b] - v[a], uy = v[b + 1] - v[a + 1], uz = v[b + 2] - v[a + 2];
    const wx = v[c] - v[a], wy = v[c + 1] - v[a + 1], wz = v[c + 2] - v[a + 2];
    const nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx;
    const len = Math.hypot(nx, ny, nz) || 1;
    buf.writeFloatLE(nx / len, o); buf.writeFloatLE(ny / len, o + 4); buf.writeFloatLE(nz / len, o + 8);
    o += 12;
    for (const k of [a, b, c]) {
      buf.writeFloatLE(v[k], o); buf.writeFloatLE(v[k + 1], o + 4); buf.writeFloatLE(v[k + 2], o + 8);
      o += 12;
    }
    o += 2;                                   // attribute byte count
  }
  return { format: "stl", b64: buf.toString("base64"), triangles: n, bytes: buf.length };
}

let kernel = { state: "loading", error: null };
async function initKernel() {
  try {
    const wasm = require.resolve("replicad-opencascadejs/wasm");
    const OC = await opencascade({ locateFile: () => wasm });
    R.setOC(OC);
    kernel = { state: "ready", error: null, name: "replicad 1.2.1 / OpenCascade", wasm_bytes: fs.statSync(wasm).size };
  } catch (e) {
    kernel = { state: "failed", error: String((e && e.message) || e).slice(0, 300) };
  }
}

function json(res, code, obj) {
  const body = Buffer.from(JSON.stringify(obj));
  res.writeHead(code, { "content-type": "application/json; charset=utf-8", "content-length": body.length });
  res.end(body);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const parts = [];
    req.on("data", (c) => {
      size += c.length;
      if (size > MAX_BODY) { reject(new Error(`body over ${MAX_BODY} bytes`)); req.destroy(); return; }
      parts.push(c);
    });
    req.on("end", () => resolve(Buffer.concat(parts)));
    req.on("error", reject);
  });
}

async function table(req) {
  const body = await readBody(req);
  let data = {};
  try { data = body.length ? JSON.parse(body.toString("utf8")) : {}; }
  catch (e) { throw new Error("the request is not JSON"); }
  return data;
}

/** Build a recipe and, when asked, measure and render it. Shared by /build and /measure. */
export function runRecipe(data) {
  const steps = data.steps || (data.recipe && data.recipe.steps);
  if (!Array.isArray(steps) || !steps.length) throw new Error("send `steps` (an array of feature steps)");
  if (steps.length > MAX_STEPS) throw new Error(`the recipe has ${steps.length} steps; this worker builds up to ${MAX_STEPS}`);
  const t0 = Date.now();
  const built = build(steps);
  const opts = data.measure || {};
  const measured = measurePart(built.body, built.record, {
    sections: opts.sections || {}, tolerance: opts.tolerance, density: opts.density,
  });
  const probes = [];
  for (const [name, spec] of Object.entries(opts.probes || {})) {
    try {
      const p = build(spec.steps || []).body;
      const c = clash(built.body, p);
      probes.push({ name, ...c, volume: c.volume });
    } catch (e) {
      probes.push({ name, clashing: false, volume: 0, error: String((e && e.message) || e).slice(0, 200) });
    }
  }
  const mesh = measured.mesh;
  // The manufacturability rules that need the solid itself (a closed cavity is the first) run on the shape the
  // kernel just built, never on the recipe: the recipe looks the same whether a pocket left a lid on it or not.
  // Asked for with `dfm: {process}`; a build that does not ask pays nothing for it.
  const dfm = data.dfm && data.dfm !== false
    ? { ...dfmChecks(built.body, {
      process: data.dfm.process, cell_mm: data.dfm.cell_mm,
      powder_escape_min_mm: data.dfm.powder_escape_min_mm,
    }), asked: true }
    : null;
  const faces = measureFaces(built.body, mesh, { removed: opts.removed || {} });
  return { built, mesh, measured: { ...measured, mesh: undefined }, faces, probes, dfm, ms: Date.now() - t0 };
}

/** Run one code part through the isolated runner, then measure the STEP it returns here. */
async function codePart(data) {
  const t0 = Date.now();
  const section = (data.measure || {}).sections || {};
  const density = (data.measure || {}).density;
  const runner = codeRunnerUrl();
  if (!runner) {
    return { state: "failed", ms: 0,
      error: "the isolated code runner is not configured (IDRIS_CODE_RUNNER_URL); a code part is never run on "
        + "the worker itself" };
  }
  // The runner is `--no-allow-unauthenticated`: Cloud Run checks the caller before the application runs, so the
  // worker sends its own ID token, minted by the metadata server for exactly this URL, and `roles/run.invoker` on
  // the runner is the only grant involved. Without that token the call is a 403 - so when no token can be had,
  // the part fails here with the reason instead of being attempted anonymously.
  let authorization;
  try {
    const identity = await cloudRunIdentityToken(runner);
    authorization = `Bearer ${identity.token}`;
  } catch (e) {
    return { state: "failed", ms: Date.now() - t0,
      error: "the worker has no Cloud Run identity for the code runner, and the runner refuses an anonymous call "
        + `(403): ${String((e && e.message) || e).slice(0, 200)}` };
  }
  const timeoutS = Math.max(1, Math.min(120, Number(data.timeout_s) || 60));
  let got = {};
  try {
    const r = await fetch(runner + "/code", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        authorization,
        // an anti-replay hint for one instance, not the authentication: the runner cannot verify an identity it
        // never sees, Cloud Run IAM already did that before the request arrived
        "x-idris-ticket": randomBytes(24).toString("base64url"),
      },
      body: JSON.stringify({ code: data.code, params: data.params, timeout_s: timeoutS }),
      signal: AbortSignal.timeout((timeoutS + 60) * 1000),
    });
    got = await r.json().catch(() => ({}));
    if (!r.ok) {
      return { state: "failed", ms: Date.now() - t0,
        error: `the code runner answered HTTP ${r.status}: ${String(got.error || "").slice(0, 200)}` };
    }
  } catch (e) {
    return { state: "failed", ms: Date.now() - t0, error: `the code runner could not be reached (${e.message})` };
  }
  if (!got.step_b64) {
    return { state: "failed", ms: Date.now() - t0, error: got.error || "the code runner returned no geometry" };
  }
  let shape;
  try {
    // importSTEP reads a Blob: a Node Buffer has no arrayBuffer(), a Blob does.
    shape = await R.importSTEP(new Blob([new Uint8Array(Buffer.from(got.step_b64, "base64"))]));
  } catch (e) {
    return { state: "failed", ms: Date.now() - t0,
      error: `the geometry the runner returned could not be read as a STEP solid (${String((e && e.message) || e).slice(0, 200)})` };
  }
  try {
    const measured = measurePart(shape, { holes: [] }, { sections: section, density });
    return {
      state: "ok", ms: Date.now() - t0, runner_ms: got.ms || 0,
      volume: measured.volume, area: measured.area, bounds: measured.bounds, mass_g: measured.mass_g,
      measured: { ...measured, mesh: undefined }, mesh: measured.mesh,
      source: "code part (STEP from the isolated runner, measured and rendered by the worker)",
    };
  } catch (e) {
    return { state: "failed", ms: Date.now() - t0,
      error: `the shape could not be measured: ${String((e && e.message) || e).slice(0, 200)}` };
  }
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url || "/", "http://worker");
  try {
    if (TOKEN && req.headers["x-idris-token"] !== TOKEN) return json(res, 401, { ok: false, error: "missing or wrong x-idris-token" });
    if (req.method === "GET" && url.pathname === "/health") {
      return json(res, kernel.state === "ready" ? 200 : 503, {
        ok: kernel.state === "ready", service: "idris-cad-worker", commit: COMMIT,
        kernel: kernel.state, kernel_name: kernel.name, kernel_error: kernel.error,
        kernel_wasm_bytes: kernel.wasm_bytes, uptime_s: Math.round((Date.now() - started) / 1000),
      });
    }
    if (req.method === "GET" && url.pathname === "/capabilities") {
      return json(res, 200, {
        ok: true,
        build: {
          steps: STEP_TYPES,
          // Part 1 of 7 Dec 2026: one schema, from `builder.mjs`, served here so the recipe prompt is written from
          // the same list the builder checks against - a step's parameters, their meaning and their aliases. A
          // parameter outside `schema[type].takes` is refused with a hint, never ignored.
          schema: STEP_SCHEMA,
          strict: "a parameter a step does not take is an error with a hint, never silently ignored",
          // Part 2a (5 Dec 2026): what the kernel can cut, at which numbers, and what a recipe says to ask for it.
          operations: {
            cut: "push/extrude with op 'cut' removes material; a 'cut' step takes the sketch before it",
            hole: "hole d, at [x, y], thru true (through) or depth mm (blind, from the top unless z is given)",
            pattern: {
              kinds: ["circle", "linear", "corner"],
              circle: "count, d, pcd, at/center [x, y], start_deg",
              linear: "count, d, at [x, y], dx, dy",
              corner: "count 4, d, inset (from the built body's bounding box)",
            },
            fillet: "fillet r on the body's straight edges (which: vertical for a prism's corners, all)",
            wall: "shell t mm with one face open (open: top or bottom) - the enclosure's walls and floor",
            revolve: "a closed profile revolved about an axis (a nozzle's own profile)",
            unsupported: "an operation outside `steps` answers \"operation X not supported by the server kernel\"",
          },
          // Part 3a (5 Dec 2026): the rules that need the built solid, not the recipe.
          dfm: {
            ask: "send `dfm: {process}` with /build or /measure to have the built solid judged; without it no DFM "
              + "rule runs and nothing is claimed",
            checks: {
              closed_internal_cavity: {
                no_tool_access: MACHINED_PROCESSES.concat(CAST_PROCESSES),
                powder_bed: POWDER_BED_PROCESSES,
                powder_escape_min_mm: POWDER_ESCAPE_MIN_MM,
                reads: "the built mesh: an empty region no path from the outside reaches is a closed cavity",
              },
            },
          },
        },
        measure: {
          sections: ["diameter", "outer_diameter", "inner_diameter", "wall", "at_center"],
          probes: true, volume: true, area: true, bounds: true, mass: "volume x density (g/cm^3)",
          method: "kernel mesh section at the height asked for; a single-wall section reads directly",
          // Part 3 (6 Dec 2026): the faces the contract check reads. A hole is an axis probe with no material, never
          // a face orientation; a bolt circle is the holes' own centre, radii and angles.
          faces: ["cylinders (diameter, axis, centre, hole|convex)", "planes (normal, area, angle between faces)",
                  "hole counts per diameter", "bolt circles (pcd, spacing_deg)",
                  "removed material (bbox, volume, enclosed)"],
        },
        render: { views: VIEWS, size: [SIZE.width, SIZE.height], format: "image/png", camera: "orthographic, fixed angle per view" },
        // Part 2b: the code fallback. The list is what a code part may call; anything else is not there.
        code: {
          endpoint: "POST /code",
          returns: "one replicad shape: the body of (R, params) => shape",
          api: ["makeCylinder", "makeBox", "makeSphere", "makeCone", "makeFace", "makePolygon", "makeCompound",
                "draw", "drawCircle", "drawRectangle", "drawRoundedRectangle", "drawPolynomialCurve", "Sketcher"],
          limits: { time_s: 60, memory_mb: 512, network: false, filesystem: false, require_or_import: false },
          // Part 1 of 6 Dec 2026: the process is not this worker. The code runs in the separate isolated runner
          // (Node permission model, no process, no network, no files, empty environment); this worker measures the
          // STEP it returns, so the runner can never say a part passed.
          isolation: {
            service: "idris-code-runner",
            configured: Boolean(codeRunnerUrl()),
            boundary: "separate Cloud Run service: no secret, no role, all egress blocked; the child process runs "
              + "with --permission and no process global",
            identity: "this worker's Cloud Run ID token, minted by the metadata server per request audience = the "
              + "runner's URL; the runner is --no-allow-unauthenticated and roles/run.invoker for this identity is "
              + "the only grant, so IAM is the lock",
            ingress: "all, with --no-allow-unauthenticated: IAM refuses an anonymous caller (403) before the app",
            measured_by: "this worker, from the STEP the runner returns",
          },
        },
        step: { format: "base64 STEP" }, units: "mm",
      });
    }
    if (req.method !== "POST") return json(res, 405, { ok: false, error: "GET /health, GET /capabilities, POST /build, /measure, /render, /step, /studio/part, /studio/assembly" });
    if (kernel.state !== "ready") return json(res, 503, { ok: false, error: "the kernel is not ready", kernel_error: kernel.error });

    const data = await table(req);
    if (url.pathname === "/code") {
      // Part 1: the code runs in the isolated runner service; this worker imports the STEP it returns and does the
      // measuring and the rendering, so the same judge sees a code part as any feature recipe. The runner cannot
      // measure and cannot say a part passed.
      const got = await codePart(data);
      const png = {};
      if (got.state === "ok" && got.mesh) {
        for (const v of (data.render || []).slice(0, 4)) {
          if (VIEWS.includes(String(v))) png[v] = renderPNG(got.mesh, String(v)).toString("base64");
        }
      }
      const { mesh, ...rest } = got;
      return json(res, 200, { ...rest, png, commit: COMMIT });
    }
    // 2 Jan 2027 (Muse queue item 5): the Studio's own feature tree and assembly rules, for /v1/cad and the MCP server.
    if (url.pathname === "/studio/part") {
      const got = await studioPart(R, data.part);
      const step = data.export === "step" && got.body ? await studioStep(R, [got.body]) : undefined;
      return json(res, 200, { ok: !!got.body, ...got.report, ...(step ? { step } : {}), commit: COMMIT });
    }
    if (url.pathname === "/studio/assembly") {
      const got = await studioAssembly(R, data.assembly);
      const step = data.export === "step" ? await studioStep(R, got.comps.filter((c) => c.ok).map((c) => c.shape)) : undefined;
      return json(res, 200, { ok: got.report.built === got.report.of, ...got.report, ...(step ? { step } : {}), commit: COMMIT });
    }
    if (url.pathname === "/assembly") {
      // Part 4: the assembly check. Each part is built here and judged from its solid: overlap 0, the assumed
      // minimum clearance, and interface holes on one axis.
      return json(res, 200, { ok: true, ...assemblyCheck(data.parts || [], { gap_min: data.gap_min }),
        gap_min_assumption: GAP_MIN, commit: COMMIT });
    }
    if (url.pathname === "/build" || url.pathname === "/measure") {
      const out = runRecipe(data);
      const png = {};
      if (url.pathname === "/build") {
        for (const v of (data.render || []).slice(0, 4)) {
          if (VIEWS.includes(String(v))) png[v] = renderPNG(out.mesh, String(v)).toString("base64");
        }
      }
      // Part 1 of 10 Dec 2026: the solid this worker built, as a binary STL, when the caller asks for it. The Studio
      // shows THIS mesh, so the picture and the measured numbers are the same solid.
      const mesh = data.mesh ? stlOf(out.mesh) : undefined;
      return json(res, 200, {
        ok: true, commit: COMMIT,
        volume: out.measured.volume, area: out.measured.area, bounds: out.measured.bounds,
        solids: out.measured.solids,
        mass_g: out.measured.mass_g, sections: out.measured.sections, holes: out.measured.holes,
        faces: out.faces, probes: out.probes, dfm: out.dfm, source: out.measured.source, png, ms: out.ms,
        mesh,
        // Part 1 of 7 Dec 2026: what each step really built, in words, so the next round is told what happened
        // instead of being asked to guess from a volume.
        built: out.built.built, built_summary: out.built.summary,
      });
    }
    if (url.pathname === "/render") {
      const steps = data.steps || (data.recipe && data.recipe.steps);
      if (!Array.isArray(steps) || !steps.length) throw new Error("send `steps`");
      const shape = build(steps).body;
      const mesh = shape.mesh({ tolerance: data.tolerance ?? 0.08, angularTolerance: 0.25 });
      const meshData = { vertices: Array.from(mesh.vertices), triangles: Array.from(mesh.triangles) };
      const view = String(data.view || "iso");
      if (!VIEWS.includes(view)) throw new Error(`view '${view}' is not one of ${VIEWS.join(", ")}`);
      const png = renderPNG(meshData, view, data.size || SIZE);
      res.writeHead(200, { "content-type": "image/png", "content-length": png.length, "x-idris-view": view });
      return res.end(png);
    }
    if (url.pathname === "/step") {
      const steps = data.steps || (data.recipe && data.recipe.steps);
      if (!Array.isArray(steps) || !steps.length) throw new Error("send `steps`");
      const shape = build(steps).body;
      const buf = Buffer.from(await shape.blobSTEP().arrayBuffer());
      return json(res, 200, { ok: true, format: "step", base64: buf.toString("base64"), bytes: buf.length });
    }
    return json(res, 404, { ok: false, error: `no route ${url.pathname}` });
  } catch (e) {
    return json(res, 400, { ok: false, error: String((e && e.message) || e).slice(0, 500), commit: COMMIT });
  }
});

if (process.env.IDRIS_CAD_WORKER_NO_LISTEN !== "1") {
  initKernel().then(() => {
    server.listen(PORT, "0.0.0.0", () => {
      console.log(`idris-cad-worker on :${PORT} — kernel ${kernel.state}${kernel.error ? ": " + kernel.error : ""}`);
    });
  });
}

export { server, initKernel, kernel };
