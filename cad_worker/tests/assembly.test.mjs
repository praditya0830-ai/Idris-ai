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

test("two plates that overlap are placed 3 mm apart before the interference is judged", () => {
  // Bagian 3.3 of 8 Dec 2026: a part that sits inside another is moved, and the move is reported. It is not"
  // "stopped as an interference while a placement could fix it.
  const got = assemblyCheck([
    { name: "base", steps: plate([20, 20]) },
    { name: "cover", steps: plate([20, 20]), at: [0, 0, 5] },
  ]);
  assert.equal(got.ok, true, got.reason);
  assert.equal(got.clashes.length, 0, JSON.stringify(got.clashes));
  assert.equal(got.placements.length, 1, JSON.stringify(got.placements));
  assert.equal(got.placements[0].axis, "z");
  assert.ok(Math.abs(got.placements[0].moved_mm - 8) < 0.01, JSON.stringify(got.placements[0]));  // 5 overlap + 3
  assert.ok(got.gaps.every((g) => g.gap >= 3 - 1e-9), JSON.stringify(got.gaps));
});

test("a gear touching the housing wall is moved clear, with the distance and the reason", () => {
  // the S1 shape: a 40 mm gear inside a 60 mm wide housing, put against the wall on purpose
  const gear = [{ id: 1, type: "sketch", p: { shape: "circle", d: 40 } },
    { id: 2, type: "push", p: { depth: 10 } },
    { id: 3, type: "hole", p: { d: 10, at: [0, 0], thru: true } }];
  const wall = [{ id: 1, type: "sketch", p: { shape: "rect", w: 60, h: 60 } },
    { id: 2, type: "push", p: { depth: 40 } },
    { id: 3, type: "sketch", p: { shape: "rect", w: 50, h: 50, at: [5, 5] } },
    { id: 4, type: "cut", p: { depth: 30, from: "top" } }];
  const got = assemblyCheck([
    { name: "housing", steps: wall },
    { name: "gear", steps: gear, at: [10, 10, 0] },
  ]);
  assert.equal(got.parts.length, 2, JSON.stringify(got.parts));
  assert.equal(got.clashes.length, 0, JSON.stringify({ clashes: got.clashes, placements: got.placements }));
  assert.ok(got.placements.length >= 1, JSON.stringify(got.placements));
  assert.ok(got.gaps.every((g) => g.gap >= 3 - 1e-9), JSON.stringify(got.gaps));
  assert.equal(got.ok, true, got.reason);
  assert.equal(got.gap_min.value, 3);
  assert.match(String(got.gap_min.source), /assum/i);
});

test("a pair that is already 3 mm apart is not moved", () => {
  const got = assemblyCheck([
    { name: "base", steps: plate([20, 20]) },
    { name: "cover", steps: plate([20, 20]), at: [0, 0, 13] },
  ]);
  assert.equal(got.placements.length, 0, JSON.stringify(got.placements));
  assert.ok(got.gaps.every((g) => g.gap >= 3 - 1e-9));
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
