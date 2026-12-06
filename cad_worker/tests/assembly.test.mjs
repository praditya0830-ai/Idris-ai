/* The assembly check (Part 4) on shapes whose answer is known: two plates that meet, two that overlap, and a hole
 * that does not line up.
 */
import { test, before } from "node:test";
import assert from "node:assert/strict";
import * as R from "replicad";
import opencascade from "replicad-opencascadejs";
import { createRequire } from "node:module";
import { assemblyCheck } from "../assembly.mjs";

const require = createRequire(import.meta.url);

before(async () => {
  const wasm = require.resolve("replicad-opencascadejs/wasm");
  const OC = await opencascade({ locateFile: () => wasm });
  R.setOC(OC);
});

const plate = (holeAt) => [
  { id: 1, type: "sketch", p: { shape: "rect", w: 40, h: 40 } },
  { id: 2, type: "push", p: { depth: 10 } },
  { id: 3, type: "hole", p: { d: 10, at: holeAt, thru: true } },
];

test("two plates that meet at z = 10 do not interfere and their Ø10 holes line up", () => {
  const got = assemblyCheck([
    { name: "base", steps: plate([20, 20]) },
    { name: "cover", steps: plate([20, 20]), at: [0, 0, 10] },
  ]);
  assert.equal(got.ok, true, got.reason);
  assert.equal(got.clashes.length, 0);
  assert.ok(got.gaps.every((g) => g.gap >= 0));
  const axis = got.axes.find((a) => a.diameter === 10);
  assert.ok(axis && axis.collinear, JSON.stringify(got.axes));
});

test("two plates at the same height interfere, and the volume says by how much", () => {
  const got = assemblyCheck([
    { name: "base", steps: plate([20, 20]) },
    { name: "cover", steps: plate([20, 20]), at: [0, 0, 5] },
  ]);
  assert.equal(got.ok, false);
  assert.equal(got.clashes.length, 1);
  // 40 x 40 x 5 mm of shared material, less the Ø10 hole through both: 8000 - 392.7
  assert.ok(Math.abs(got.clashes[0].volume - (8000 - Math.PI * 25 * 5)) < 5, String(got.clashes[0].volume));
});

test("a hole 5 mm off the other part's hole is not collinear", () => {
  const got = assemblyCheck([
    { name: "base", steps: plate([20, 20]) },
    { name: "cover", steps: plate([25, 20]), at: [0, 0, 10] },
  ]);
  assert.equal(got.ok, false);
  const axis = got.axes.find((a) => a.diameter === 10);
  assert.ok(axis && axis.collinear === false && Math.abs(axis.lateral_mm - 5) < 0.05, JSON.stringify(got.axes));
});

test("a part the kernel refuses is a failed part, not a passed assembly", () => {
  const got = assemblyCheck([{ name: "bad", steps: [{ id: 1, type: "sweep", p: {} }] }]);
  assert.equal(got.ok, false);
  assert.equal(got.failed.length, 1);
  assert.match(got.failed[0].error, /sweep/);
});
