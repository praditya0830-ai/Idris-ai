/* One code part, built in its own process, and nothing else.
 *
 * Part 1 of the 6 Dec 2026 order: `vm` is not a security boundary. The boundary here is the process, started by
 * `code_sandbox.mjs` with Node's permission model:
 *
 *   node --permission --allow-fs-read=<runner file> --allow-fs-read=<replicad> --allow-fs-read=<opencascade>
 *        --max-old-space-size=512 code_runner.mjs
 *
 * so even code that reaches a Node builtin cannot read a file, start a child process, start a worker or load a
 * native addon: the kernel refuses at the syscall layer (`ERR_ACCESS_DENIED`), whatever the JavaScript says.
 *
 * On top of that, this process removes the usual escape hatches before a part runs:
 *   - `globalThis.process` is deleted (the module keeps its own reference, so the answer is still written);
 *   - `fetch`, `WebSocket`, `XMLHttpRequest` and `EventSource` are deleted;
 *   - the part runs in a vm context whose only globals are a frozen whitelist of replicad functions and `params`,
 *     with string/WebAssembly code generation off, so `eval` and `new Function` from inside the part throw.
 *
 * What this process does NOT do: measure, render, judge or claim anything. It returns the STEP geometry of the
 * shape the code built; the worker imports that STEP, measures it, renders it and checks the contract. The runner
 * has no contract, no key and no way to say a part passed.
 *
 * Input  (stdin JSON): {code, params, timeout_ms}
 * Output (stdout, one marked line): @@IDRIS@@{"state":"ok","step_b64":"...","bytes":N,"ms":N}
 *                                   @@IDRIS@@{"state":"failed","error":"...","ms":N}
 */
import { createRequire } from "node:module";
import vm from "node:vm";
import * as R from "replicad";
import opencascade from "replicad-opencascadejs";

const MARK = "@@IDRIS@@";
const host = process;                       // kept before the sandbox loses its own `process`
const require = createRequire(import.meta.url);

const ALLOWED = [
  "makeCylinder", "makeBox", "makeSphere", "makeCone", "makeFace", "makePolygon", "makeCompound", "makeBaseBox",
  "draw", "drawCircle", "drawRectangle", "drawRoundedRectangle", "drawPolynomialCurve", "drawSingleCircle",
  "makeOffset", "makeLine", "Sketcher",
];

const msg = (e) => String((e && e.message) || e).slice(0, 300);

function answer(obj) {
  host.stdout.write("\n" + MARK + JSON.stringify(obj) + "\n");
}

async function main() {
  const chunks = [];
  for await (const c of host.stdin) chunks.push(c);
  let data = {};
  try {
    data = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}");
  } catch (e) {
    return answer({ state: "failed", error: "the request is not JSON" });
  }
  const code = String(data.code || "");
  if (!code.trim()) return answer({ state: "failed", error: "the code is empty" });
  const params = data.params && typeof data.params === "object" ? data.params : {};
  const limitMs = Math.max(1000, Math.min(60000, Number(data.timeout_ms) || 60000));

  // The kernel has to be up before the sandbox global goes away: opencascade reads its wasm and starts its
  // runtime here, and every later call works on the runtime that already exists.
  const wasm = require.resolve("replicad-opencascadejs/wasm");
  const OC = await opencascade({ locateFile: () => wasm });
  R.setOC(OC);

  const api = {};
  for (const name of ALLOWED) if (R[name] !== undefined) api[name] = R[name];
  Object.freeze(api);

  for (const name of ["fetch", "WebSocket", "XMLHttpRequest", "EventSource"]) {
    try { delete globalThis[name]; } catch (e) { /* not there */ }
  }
  // The vm realm's own `Function` only sees the vm's globals; the hole was `R.<fn>.constructor`, which is the
  // host realm's `Function` and therefore the host's scope. With no `process` on the host global there is nothing
  // there to reach, and the permission model refuses the Node builtins even if a future hole returns one.
  try { delete globalThis.process; } catch (e) { /* not configurable */ }

  const ctx = vm.createContext({ R: api, params: Object.freeze({ ...params }) },
    { codeGeneration: { strings: false, wasm: false } });
  const source = `(function () {\n"use strict";\n${code}\n})()`;
  const t0 = Date.now();
  let shape;
  try {
    shape = new vm.Script(source, { filename: "part.js" }).runInContext(ctx, { timeout: limitMs });
  } catch (e) {
    const text = msg(e);
    const slow = /timed out|Script execution timed out/i.test(text);
    return answer({ state: "failed", ms: Date.now() - t0,
      error: slow ? `the code ran longer than ${Math.round(limitMs / 1000)} s and was stopped` : `the code failed: ${text}` });
  }
  if (!shape || typeof shape.blobSTEP !== "function" || typeof shape.mesh !== "function") {
    return answer({ state: "failed", ms: Date.now() - t0,
      error: "the code did not return a shape (return one replicad shape at the end)" });
  }
  try {
    const step = Buffer.from(await shape.blobSTEP().arrayBuffer());
    return answer({ state: "ok", ms: Date.now() - t0, step_b64: step.toString("base64"), bytes: step.length });
  } catch (e) {
    return answer({ state: "failed", ms: Date.now() - t0, error: `the shape could not be written as STEP: ${msg(e)}` });
  }
}

main().catch((e) => answer({ state: "failed", error: `the sandbox failed: ${msg(e)}` }));
