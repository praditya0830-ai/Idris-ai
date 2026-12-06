/* The door to the isolated code process: Node's permission model, an empty environment, 512 MB, a hard time limit.
 *
 * Part 1 of the 6 Dec 2026 order: `vm` is not a security boundary, so the boundary is this spawn. The child gets:
 *
 *   --permission                    fs/child_process/worker_threads/addons refused by the runtime
 *   --allow-fs-read=<runner>        the runner file itself
 *   --allow-fs-read=<replicad>      the kernel it has to load, nothing else on disk
 *   --allow-fs-read=<opencascade>   the wasm the kernel runs
 *   --max-old-space-size=512        a memory ceiling, so a large allocation cannot take the host down
 *   env: {}                          no key, no token, no path from the parent process
 *
 * No `--allow-child-process`, no `--allow-worker`, no `--allow-addons`, no write permission of any kind. A part that
 * needs a Node builtin gets `ERR_ACCESS_DENIED`, and a part that reaches `Function("return process")()` finds no
 * `process` at all (code_runner.mjs removes the global before the part runs).
 *
 * The code's own 60 s is enforced inside the child; this wrapper also enforces it on the whole process, so a part
 * that hangs during kernel start-up is stopped too.
 */
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const HERE = fileURLToPath(new URL(".", import.meta.url)).replace(/\/$/, "");
const RUNNER = fileURLToPath(new URL("./code_runner.mjs", import.meta.url));
const KERNEL = [
  `${HERE}/node_modules/replicad`,
  `${HERE}/node_modules/replicad-opencascadejs`,
];
const START_ALLOWANCE_MS = 45000;          // kernel start-up is not design time; the code's own limit is inside
const MARK = "@@IDRIS@@";

function flags({ timeoutMs, memoryMb }) {
  return [
    "--permission",
    `--allow-fs-read=${RUNNER}`,
    ...KERNEL.map((p) => `--allow-fs-read=${p}`),
    `--max-old-space-size=${Number(memoryMb)}`,
  ];
}

export function runIsolatedCode({ code, params, timeoutMs = 60000, memoryMb = 512, nodePath = process.execPath } = {}) {
  return new Promise((resolve) => {
    const budget = Number(timeoutMs) + START_ALLOWANCE_MS;
    let child;
    try {
      child = spawn(nodePath, [...flags({ timeoutMs, memoryMb }), RUNNER], {
        stdio: ["pipe", "pipe", "pipe"],
        env: {},                                    // nothing from this process reaches the code
      });
    } catch (e) {
      return resolve({ state: "failed", error: `the sandbox could not start (${e.message})` });
    }
    let out = "";
    let err = "";
    let killed = false;
    const timer = setTimeout(() => {
      killed = true;
      try { child.kill("SIGKILL"); } catch (e) { /* already gone */ }
    }, budget);
    child.stdout.on("data", (c) => { out += c.toString(); });
    child.stderr.on("data", (c) => { err += c.toString(); });
    child.on("error", (e) => {
      clearTimeout(timer);
      resolve({ state: "failed", error: `the sandbox could not start (${e.message})` });
    });
    child.on("close", (codeNo, signal) => {
      clearTimeout(timer);
      const at = out.lastIndexOf(MARK);
      let got = null;
      if (at >= 0) {
        const line = out.slice(at + MARK.length).split("\n")[0].trim();
        try { got = JSON.parse(line); } catch (e) { got = null; }
      }
      if (got && typeof got === "object" && got.state) return resolve(got);
      if (killed) {
        return resolve({ state: "failed", error: `the code part was stopped after ${Math.round(budget / 1000)} s` });
      }
      const oom = /heap out of memory|Allocation failed|Reached heap limit/i.test(err);
      resolve({ state: "failed",
        error: oom
          ? `the code part was stopped at the ${Number(memoryMb)} MB memory limit`
          : `the sandbox produced no answer (exit ${codeNo}${signal ? ", " + signal : ""}${err ? ": " + err.slice(0, 200) : ""})` });
    });
    child.stdin.end(JSON.stringify({ code, params: params || {}, timeout_ms: Number(timeoutMs) }));
  });
}

/** The HTTP surface the separate `idris-code-runner` service exposes: one ticket, one part, one isolated process. */
export { flags as isolationFlags, HERE as CAD_WORKER_DIR };
