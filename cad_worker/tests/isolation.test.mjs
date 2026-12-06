/* The seven ways out, all of them closed (Part 1, 6 Dec 2026).
 *
 * `vm` is not a security boundary: `R.<fn>.constructor` used to reach the host `Function`, and from there
 * `process.getBuiltinModule("node:fs")`, the parent's environment and the network. Each test below is one of those
 * ways, written as a part would write it. A test passes only when the run is refused and the reason is reported -
 * not when the part happens to build something.
 *
 * The boundary these tests exercise:
 *   - the code runs in its own process, started with `--permission` (no fs read outside the kernel, no
 *     child_process, no worker, no addon, no write),
 *   - `globalThis.process` is deleted before the part runs, so the constructor chain has no `process` to return,
 *   - the vm context's only globals are the frozen replicad whitelist and `params`, with code generation off,
 *   - the parent kills the process at the limit and the memory ceiling stops a large allocation.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { runIsolatedCode, isolationFlags } from "../code_sandbox.mjs";

const ESCAPE = "const F = R.makeBaseBox.constructor;\nlet p = null;\ntry { p = F('return process')(); } catch (e) { p = null; }";

test("the spawn flags are exactly the isolation the order asks for", () => {
  const flags = isolationFlags({ timeoutMs: 60000, memoryMb: 512 });
  assert.ok(flags.includes("--permission"), flags.join(" "));
  // read: the runner file and the two kernel packages - nothing else on disk
  const reads = flags.filter((f) => f.startsWith("--allow-fs-read="));
  assert.equal(reads.length, 3, flags.join(" "));
  assert.ok(reads.some((f) => f.endsWith("/code_runner.mjs")));
  assert.ok(reads.some((f) => f.endsWith("/node_modules/replicad")));
  assert.ok(reads.some((f) => f.endsWith("/node_modules/replicad-opencascadejs")));
  // and none of the ways back out
  for (const bad of ["allow-child-process", "allow-worker", "allow-addons", "allow-fs-write", "allow-wasi"]) {
    assert.equal(flags.some((f) => f.includes(bad)), false, `${bad} is in ${flags.join(" ")}`);
  }
  assert.ok(flags.includes("--max-old-space-size=512"));
});

test("1. the constructor chain cannot reach process", async () => {
  const got = await runIsolatedCode({
    code: `${ESCAPE}
if (p) { return R.makeBaseBox(1, 1, 1); }
throw new Error("no process through R.<fn>.constructor");`,
  });
  assert.equal(got.state, "failed", "the escape worked: " + JSON.stringify(got).slice(0, 200));
  assert.match(String(got.error), /no process through R\.<fn>\.constructor/);
});

test("2. the parent's environment and /etc/passwd cannot be read", async () => {
  const got = await runIsolatedCode({
    code: `${ESCAPE}
if (!p) { throw new Error("blocked: no process, so no file can be read"); }
const fs = p.getBuiltinModule("node:fs");
fs.readFileSync("/proc/" + p.ppid + "/environ");
fs.readFileSync("/etc/passwd");
return R.makeBaseBox(1, 1, 1);`,
  });
  assert.equal(got.state, "failed", "an environment file was read: " + JSON.stringify(got).slice(0, 200));
  assert.match(String(got.error), /blocked: no process|ERR_ACCESS_DENIED|EACCES/);
});

test("3. an outbound request cannot be made", async () => {
  const got = await runIsolatedCode({
    code: `${ESCAPE}
if (!p) { throw new Error("blocked: no process, so no https module"); }
const https = p.getBuiltinModule("node:https");
https.request("https://example.com");
return R.makeBaseBox(1, 1, 1);`,
  });
  assert.equal(got.state, "failed", "a request left the sandbox: " + JSON.stringify(got).slice(0, 200));
  assert.match(String(got.error), /blocked: no process|ERR_ACCESS_DENIED/);
});

test("4. child_process cannot be started", async () => {
  const got = await runIsolatedCode({
    code: `${ESCAPE}
if (!p) { throw new Error("blocked: no process, so no child_process"); }
p.getBuiltinModule("node:child_process").execSync("id");
return R.makeBaseBox(1, 1, 1);`,
  });
  assert.equal(got.state, "failed", "a child process ran: " + JSON.stringify(got).slice(0, 200));
  assert.match(String(got.error), /blocked: no process|ERR_ACCESS_DENIED/);
});

test("5. a file cannot be written", async () => {
  const got = await runIsolatedCode({
    code: `${ESCAPE}
if (!p) { throw new Error("blocked: no process, so no file can be written"); }
p.getBuiltinModule("node:fs").writeFileSync("/tmp/idris-escape.txt", "x");
return R.makeBaseBox(1, 1, 1);`,
  });
  assert.equal(got.state, "failed", "a file was written: " + JSON.stringify(got).slice(0, 200));
  assert.match(String(got.error), /blocked: no process|ERR_ACCESS_DENIED/);
});

test("6. code that never ends is stopped at the limit", async () => {
  const t0 = Date.now();
  const got = await runIsolatedCode({ code: "while (true) {}", timeoutMs: 2000 });
  assert.equal(got.state, "failed");
  assert.match(String(got.error), /longer than 2 s/);
  assert.ok(Date.now() - t0 < 60000, `the limit took ${Date.now() - t0} ms to fire`);
});

test("7. a large allocation is stopped at the memory ceiling", async () => {
  const got = await runIsolatedCode({
    code: "const keep = []; for (;;) { keep.push(new Array(2_000_000).fill(7)); }",
    timeoutMs: 30000,
  });
  assert.equal(got.state, "failed");
  assert.match(String(got.error), /memory limit|heap out of memory|no answer|Allocation failed/i);
});

test("a normal part is still built through the same isolated process", async () => {
  const got = await runIsolatedCode({
    code: "const b = R.makeBaseBox(40, 60, 3); return b;",
    params: {},
  });
  assert.equal(got.state, "ok", got.error);
  assert.ok(got.step_b64 && got.step_b64.length > 1000, "no STEP came back");
  const step = Buffer.from(got.step_b64, "base64").toString("utf8");
  assert.match(step.slice(0, 40), /ISO-10303-21/);
  // the runner is geometry only: it never measures and never judges
  assert.equal("volume" in got, false);
  assert.equal("measured" in got, false);
});

test("the same part run twice gives the same geometry", () => {
  // a code part is deterministic enough to be replayed; the two STEP files are compared by size and header only,
  // because OpenCascade's ids inside the file are not stable
  return (async () => {
    const code = "return R.makeCylinder(4.5, 10);";
    const a = await runIsolatedCode({ code });
    const b = await runIsolatedCode({ code });
    assert.equal(a.state, "ok", a.error);
    assert.equal(b.state, "ok", b.error);
    assert.equal(a.bytes, b.bytes);
  })();
});

