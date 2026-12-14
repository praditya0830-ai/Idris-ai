/* Bagian 4 of the 10 Dec 2026 audit: five builder words the recipes use and the kernel ignored or refused.
 *
 * Each test is the real kernel on a recipe whose answer is known, so a regression breaks a number, not a string:
 *   * `depthMode` (the Studio's word) was refused outright — "hole has no 'depthmode'";
 *   * `sketch: "id"` was accepted and then ignored, so a step extruded the step before it;
 *   * `revolve` replaced the body a recipe had already built and gave no word when it made no solid;
 *   * a `z`/`from: "top"` pocket was moved along z even when the sketch sat on XZ or YZ;
 *   * `wall.open` refused every side face.
 */
import { test, before } from "node:test";
import assert from "node:assert/strict";
import * as R from "replicad";
import opencascade from "replicad-opencascadejs";
import { createRequire } from "node:module";
import { build } from "../builder.mjs";

const require = createRequire(import.meta.url);
const near = (got, want, tol = 0.001) => Math.abs(got - want) <= tol * Math.abs(want) + 1e-6;
const volume = (body) => R.measureVolume(body);
const box = (w, d) => [
  { id: "s1", type: "sketch", p: { plane: "XY", shape: "rect", w, h: d } },
  { id: "e1", type: "push", p: { depth: 20 } },
];

before(async () => {
  const wasm = require.resolve("replicad-opencascadejs/wasm");
  R.setOC(await opencascade({ locateFile: () => wasm }));
});

test("depthMode 'blind' cuts 8 mm deep and 'thru' goes through, as the Studio sends them", () => {
  const blind = build([...box(40, 40), { id: "h1", type: "hole", p: { d: 6, at: [20, 20], depthMode: "blind", depth: 8 } }]);
  assert.ok(near(volume(blind.body), 40 * 40 * 20 - Math.PI * 9 * 8, 0.001), String(volume(blind.body)));
  assert.equal(blind.record.holes[0].thru, false);
  const thru = build([...box(40, 40), { id: "h1", type: "hole", p: { d: 6, at: [20, 20], depthMode: "thru", depth: 8 } }]);
  assert.ok(near(volume(thru.body), 40 * 40 * 20 - Math.PI * 9 * 20, 0.001), String(volume(thru.body)));
  /* the old word still works, and a word the worker does not cut is named, not guessed */
  assert.equal(build([...box(40, 40), { id: "h1", type: "hole", p: { d: 6, at: [20, 20], through: true } }])
    .record.holes[0].thru, true);
  assert.throws(() => build([...box(40, 40), { id: "h1", type: "hole", p: { d: 6, depthMode: "spiral" } }]),
    /depthMode 'spiral' is not one this worker cuts/);
});

test("a pattern reads depthMode too", () => {
  const r = build([...box(60, 60), { id: "p1", type: "pattern",
    p: { kind: "circle", count: 4, d: 6, pcd: 40, at: [30, 30], depthMode: "blind", depth: 5 } }]);
  assert.ok(near(volume(r.body), 60 * 60 * 20 - 4 * Math.PI * 9 * 5, 0.001), String(volume(r.body)));
});

test("push and cut take the sketch the step names, not the step before it", () => {
  const r = build([
    { id: "outline", type: "sketch", p: { plane: "XY", shape: "rect", w: 40, h: 40 } },
    { id: "hint", type: "sketch", p: { plane: "XY", shape: "rect", w: 10, h: 10, at: [30, 30] } },
    { id: "e1", type: "push", p: { depth: 10, sketch: "outline" } },
  ]);
  assert.ok(near(volume(r.body), 40 * 40 * 10), String(volume(r.body)));
  /* a named sketch that is not there is an error that names the sketches that are */
  assert.throws(() => build([{ id: "s1", type: "sketch", p: { plane: "XY", shape: "rect", w: 5, h: 5 } },
    { id: "e1", type: "push", p: { depth: 5, sketch: "nope" } }]), /no sketch step with that id .*sketches: s1/);
});

test("revolve adds to or cuts the body, and never replaces it", () => {
  const plate = box(60, 60).map((s) => (s.type === "push" ? { ...s, p: { depth: 4 } } : s));
  const tube = { id: "s2", type: "sketch", p: { plane: "XZ", points: [[10, 4], [20, 4], [20, 14], [10, 14]] } };
  const add = build([...plate, tube, { id: "r1", type: "revolve", p: { axis: [0, 0, 1], op: "add" } }]);
  assert.ok(near(volume(add.body), 60 * 60 * 4 + Math.PI * 300 * 10, 0.002), String(volume(add.body)));
  /* a revolve that makes no solid is refused with a reason, not stored as an empty body */
  assert.throws(() => build([
    { id: "s1", type: "sketch", p: { plane: "XZ", points: [[0, 0], [10, 0], [10, 5], [0, 5]] } },
    { id: "r1", type: "revolve", p: { axis: [0, 1, 0] } },
  ]), /the revolved profile has no volume/);
});

test("a top pocket on XZ goes in from that plane's face, not along z", () => {
  const r = build([
    { id: "s1", type: "sketch", p: { plane: "XY", shape: "rect", w: 40, h: 40 } },
    { id: "e1", type: "push", p: { depth: 20 } },
    { id: "s2", type: "sketch", p: { plane: "XZ", shape: "rect", w: 10, h: 10, origin: [15, 20, 10] } },
    { id: "c1", type: "cut", p: { depth: 3, from: "top" } },
  ]);
  assert.ok(near(volume(r.body), 40 * 40 * 20 - 10 * 10 * 3), String(volume(r.body)));
  /* a height is a height on XY: the recipe is told, not quietly moved along z */
  assert.throws(() => build([
    { id: "s1", type: "sketch", p: { plane: "XY", shape: "rect", w: 40, h: 40 } },
    { id: "e1", type: "push", p: { depth: 20 } },
    { id: "s2", type: "sketch", p: { plane: "YZ", shape: "rect", w: 10, h: 10 } },
    { id: "e2", type: "push", p: { depth: 3, z: 5 } },
  ]), /a z height is a height on XY/);
});

test("wall opens the side face the recipe names", () => {
  const shell = (open) => build([...box(40, 30), { id: "w1", type: "wall", p: { t: 2, open } }]);
  const top = volume(shell("top").body);
  const bottom = volume(shell("bottom").body);
  const left = volume(shell("left").body);
  const front = volume(shell("front").body);
  assert.ok(near(bottom, top), `${bottom} vs ${top}`);
  /* a side opening leaves one more wall than a top opening, so the solid is heavier */
  assert.ok(left > top && front > top, JSON.stringify({ top, left, front }));
  assert.ok(!near(left, front), "left and front cannot weigh the same on a 40 x 30 x 20 box");
  assert.equal(shell("kiri").body.boundingBox.bounds[1][0], 40);
  assert.throws(() => shell("sideways"), /open face 'sideways' is not one this worker shells/);
});
