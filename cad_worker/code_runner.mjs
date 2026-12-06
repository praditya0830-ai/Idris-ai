/* One code part, in its own process, with only the replicad API and the named parameters.
 *
 * Part 2b of the 6 Dec 2026 order: when the feature tree has no feature for a shape, Claude writes replicad code
 * for that part. The code is a fallback, not a bypass: this process only builds a shape, and the server measures
 * it, renders it and checks it against the same locked contract as a feature recipe. It never sees a contract, a
 * key or a file.
 *
 * The sandbox, in the order's terms:
 *   - no network: this process gets an empty environment and `fetch`/`WebSocket` are removed before any code runs;
 *   - no file system, no `require`, no `import`: the code is a plain function body, evaluated in a vm context that
 *     has only `R` (a frozen whitelist of replicad functions) and `params`;
 *   - no `eval`/`new Function`: the context disables string code generation, so the constructor chain cannot make
 *     one either;
 *   - 60 s: the whole body runs under the vm's own timeout;
 *   - memory: the process is started with `--max-old-space-size=512` (see code_sandbox.mjs).
 *
 * Input (stdin JSON): {code, params, measure: {sections}, density}
 * Output (stdout JSON): {state, volume, area, bounds, measured, mesh, ms, error}
 */
import { createRequire } from "node:module";
import vm from "node:vm";
import * as R from "replicad";
import opencascade from "replicad-opencascadejs";
import { measurePart } from "./measure.mjs";

const require = createRequire(import.meta.url);
const LIMIT_MS = Number(process.env.IDRIS_CODE_LIMIT_MS || 60000);

const ALLOWED = [
  "makeCylinder", "makeBox", "makeSphere", "makeCone", "makeFace", "makePolygon", "makeCompound", "makeBaseBox",
  "draw", "drawCircle", "drawRectangle", "drawRoundedRectangle", "drawPolynomialCurve", "drawSingleCircle",
  "makeOffset", "makeLine", "Sketcher",
];

const msg = (e) => String((e && e.message) || e).slice(0, 300);

function write(obj) {
  process.stdout.write(JSON.stringify(obj));
}

async function main() {
  const chunks = [];
  for await (const c of process.stdin) chunks.push(c);
  let data = {};
  try {
    data = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}");
  } catch (e) {
    return write({ state: "failed", error: "the request is not JSON" });
  }
  const code = String(data.code || "");
  if (!code.trim()) return write({ state: "failed", error: "the code is empty" });
  const params = data.params && typeof data.params === "object" ? data.params : {};

  const wasm = require.resolve("replicad-opencascadejs/wasm");
  const OC = await opencascade({ locateFile: () => wasm });
  R.setOC(OC);

  const api = {};
  for (const name of ALLOWED) if (R[name] !== undefined) api[name] = R[name];
  Object.freeze(api);
  // Nothing a part needs lives on these; removing them first means a code part cannot reach the network even
  // before the vm's missing `require` stops it.
  for (const name of ["fetch", "WebSocket", "XMLHttpRequest", "EventSource"]) {
    try { delete globalThis[name]; } catch (e) { /* not there */ }
  }

  // `codeGeneration` belongs to the context, not to the script: with strings off, `new Function` and `eval` inside
  // the part (and the `({}).constructor.constructor` route to them) throw instead of making new code.
  const ctx = vm.createContext({ R: api, params: Object.freeze({ ...params }) },
    { codeGeneration: { strings: false, wasm: false } });
  const source = `(function () {\n"use strict";\n${code}\n})()`;
  const t0 = Date.now();
  let shape;
  try {
    shape = new vm.Script(source, { filename: "part.js" }).runInContext(ctx, { timeout: LIMIT_MS });
  } catch (e) {
    const text = msg(e);
    const slow = /timed out|Script execution timed out/i.test(text);
    return write({ state: "failed", ms: Date.now() - t0,
      error: slow ? `the code ran longer than ${Math.round(LIMIT_MS / 1000)} s and was stopped` : `the code failed: ${text}` });
  }
  if (!shape || typeof shape.mesh !== "function" || typeof shape.boundingBox === "undefined") {
    return write({ state: "failed", ms: Date.now() - t0,
      error: "the code did not return a shape (return one replicad shape at the end)" });
  }
  try {
    const measured = measurePart(shape, { holes: [] }, {
      sections: (data.measure || {}).sections || {}, density: (data.measure || {}).density,
    });
    const mesh = measured.mesh;
    return write({
      state: "ok", ms: Date.now() - t0,
      volume: measured.volume, area: measured.area, bounds: measured.bounds, mass_g: measured.mass_g,
      measured: { ...measured, mesh: undefined }, mesh,
      source: "code part (replicad, sandboxed process)",
    });
  } catch (e) {
    return write({ state: "failed", ms: Date.now() - t0, error: `the shape could not be measured: ${msg(e)}` });
  }
}

main().catch((e) => write({ state: "failed", error: `the sandbox failed: ${msg(e)}` }));
