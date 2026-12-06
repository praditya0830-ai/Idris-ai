/* The code runner (Part 2b, reworked by Part 1 of 6 Dec 2026): it builds a shape and returns its STEP geometry.
 *
 * It does not measure and does not judge: the worker imports the STEP and the same contract check judges a code
 * part as any other. The seven ways out of the sandbox are in `isolation.test.mjs`; this file is the ordinary use.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import * as R from "replicad";
import opencascade from "replicad-opencascadejs";
import { runIsolatedCode } from "../code_sandbox.mjs";
import { measurePart } from "../measure.mjs";

const require = createRequire(import.meta.url);

test("a code part comes back as STEP geometry the worker can measure", async () => {
  const got = await runIsolatedCode({ code: "return R.makeBaseBox(10, 20, 30);", params: {} });
  assert.equal(got.state, "ok", got.error);
  const wasm = require.resolve("replicad-opencascadejs/wasm");
  const OC = await opencascade({ locateFile: () => wasm });
  R.setOC(OC);
  const shape = await R.importSTEP(new Blob([new Uint8Array(Buffer.from(got.step_b64, "base64"))]));
  const m = measurePart(shape, { holes: [] }, { sections: {} });
  assert.equal(Math.round(m.volume), 6000);
  assert.deepEqual(m.bounds.map((p) => p.map((v) => Math.round(v))), [[-5, -10, 0], [5, 10, 30]]);
});

test("the named parameters are the numbers the engineer can change", async () => {
  const got = await runIsolatedCode({
    code: "return R.makeCylinder(params.hole_d / 2, 10);",
    params: { hole_d: 9 },
  });
  assert.equal(got.state, "ok", got.error);
  assert.ok(got.bytes > 1000);
});

test("a code part that builds the wrong shape is still only a shape: the numbers are the judge", async () => {
  const got = await runIsolatedCode({ code: "return R.makeBaseBox(10, 10, 10);", params: {} });
  assert.equal(got.state, "ok");
  assert.equal("volume" in got, false);          // the runner never measures
});

test("require is not there", async () => {
  const got = await runIsolatedCode({ code: "const fs = require('fs'); return R.makeBaseBox(1, 1, 1);" });
  assert.equal(got.state, "failed");
  assert.match(String(got.error), /require is not defined/);
});

test("the network is not there", async () => {
  const got = await runIsolatedCode({ code: "fetch('https://example.com'); return R.makeBaseBox(1, 1, 1);" });
  assert.equal(got.state, "failed");
  assert.match(String(got.error), /fetch is not defined/);
});

test("a constructor chain cannot make a function (no string code generation)", async () => {
  const got = await runIsolatedCode({
    code: "const f = ({}).constructor.constructor('return 1'); return R.makeBaseBox(1, 1, 1);",
  });
  assert.equal(got.state, "failed");
  assert.match(String(got.error), /EvalError|Code generation|not a function/);
});

test("code that never ends is stopped at the limit", async () => {
  const got = await runIsolatedCode({ code: "while (true) {}", timeoutMs: 1000 });
  assert.equal(got.state, "failed");
  assert.match(String(got.error), /longer than 1 s/);
});
