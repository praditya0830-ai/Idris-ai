/* The door to the code sandbox: one child process per code part, empty environment, 512 MB, hard time limit.
 *
 * The runner (code_runner.mjs) enforces the 60 s on the code itself; this wrapper enforces it on the whole process
 * so a part that hangs during kernel start-up is stopped too. The environment is empty on purpose: no key, no
 * token, no path from the server's own process can be read by the code.
 */
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const RUNNER = fileURLToPath(new URL("./code_runner.mjs", import.meta.url));
const START_ALLOWANCE_MS = 45000;          // kernel start-up is not design time; the code's own limit is inside

export function runCode({ code, params, sections, density, timeoutMs = 60000, memoryMb = 512 } = {}) {
  return new Promise((resolve) => {
    const budget = Number(timeoutMs) + START_ALLOWANCE_MS;
    const child = spawn(process.execPath, [`--max-old-space-size=${Number(memoryMb)}`, RUNNER], {
      stdio: ["pipe", "pipe", "pipe"],
      env: { IDRIS_CODE_LIMIT_MS: String(Number(timeoutMs)) },
    });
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
    child.on("close", (codeNo) => {
      clearTimeout(timer);
      if (killed) {
        return resolve({ state: "failed", error: `the code part was stopped after ${Math.round(budget / 1000)} s` });
      }
      let got = null;
      try { got = JSON.parse(out || "{}"); } catch (e) { got = null; }
      if (got && typeof got === "object" && got.state) return resolve(got);
      resolve({ state: "failed",
        error: `the sandbox produced no answer (exit ${codeNo}${err ? ": " + err.slice(0, 200) : ""})` });
    });
    child.stdin.end(JSON.stringify({ code, params: params || {}, measure: { sections: sections || {}, density } }));
  });
}
