/* The code fallback's sandbox (Part 2b): it builds a shape, and it cannot reach the network, the file system or
 * `require`, and it cannot run forever. A code part that builds the wrong shape still comes back as a shape - the
 * judge is the measurement and the contract, never the code's own word.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { runCode } from "../code_sandbox.mjs";

test("a code part builds a shape the server can measure", async () => {
  const got = await runCode({ code: "return R.makeBaseBox(10, 20, 30);", params: {} });
  assert.equal(got.state, "ok", got.error);
  assert.equal(Math.round(got.volume), 6000);
  // makeBaseBox is centred on x/y and sits on z = 0; the bounds are the kernel's, not the code's word
  assert.deepEqual(got.bounds.map((p) => p.map((v) => Math.round(v))), [[-5, -10, 0], [5, 10, 30]]);
});

test("the named parameters are the numbers the engineer can change", async () => {
  const got = await runCode({
    code: "return R.makeCylinder(params.hole_d / 2, 10);",
    params: { hole_d: 9 },
  });
  assert.equal(got.state, "ok", got.error);
  // 3.14159 * 4.5^2 * 10 = 636.17 mm3; the tolerance is the mesh's, not the recipe's
  assert.ok(Math.abs(got.volume - Math.PI * 4.5 * 4.5 * 10) / (Math.PI * 4.5 * 4.5 * 10) < 0.01, String(got.volume));
});

test("a code part that builds the wrong shape is still only a shape: the numbers are the judge", async () => {
  const got = await runCode({ code: "return R.makeBaseBox(10, 10, 10);", params: {} });
  assert.equal(got.state, "ok");
  assert.notEqual(Math.round(got.volume), 8000);        // the contract's 20 mm cube it was asked for
  assert.equal(Math.round(got.volume), 1000);
});

test("require is not there", async () => {
  const got = await runCode({ code: "const fs = require('fs'); return R.makeBaseBox(1, 1, 1);" });
  assert.equal(got.state, "failed");
  assert.match(got.error, /require is not defined/);
});

test("the network is not there", async () => {
  const got = await runCode({ code: "fetch('https://example.com'); return R.makeBaseBox(1, 1, 1);" });
  assert.equal(got.state, "failed");
  assert.match(got.error, /fetch is not defined/);
});

test("a constructor chain cannot make a function (no string code generation)", async () => {
  const got = await runCode({ code: "const f = ({}).constructor.constructor('return 1'); return R.makeBaseBox(1, 1, 1);" });
  assert.equal(got.state, "failed");
  assert.match(got.error, /EvalError|Code generation|not a function/);
});

test("code that never ends is stopped at the limit", async () => {
  const got = await runCode({ code: "while (true) {}", timeoutMs: 1000 });
  assert.equal(got.state, "failed");
  assert.match(got.error, /longer than 1 s/);
});
