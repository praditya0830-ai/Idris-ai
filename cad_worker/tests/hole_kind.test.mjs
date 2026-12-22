/* Uji-100 brief 38 (22 Dec 2026): hole or boss from the face, not from a probe on its axis.
 * A hub Ø40 x 50 with a Ø12 bore 25 deep from the top and a Ø14 bore 25 deep from the bottom has no material at the
 * middle of its axis, where the two bores meet. The axis probe called the outside of the hub a Ø40 hole. The face
 * normal against the axis says it: outward normal away from the axis = boss, toward it = hole. */
import { test, before } from "node:test";
import assert from "node:assert/strict";
import * as R from "replicad";
import opencascade from "replicad-opencascadejs";
import { createRequire } from "node:module";
import { build } from "../builder.mjs";
import { cylinderFaces } from "../measure.mjs";

const require = createRequire(import.meta.url);
before(async () => {
  const wasm = require.resolve("replicad-opencascadejs/wasm");
  const OC = await opencascade({ locateFile: () => wasm });
  R.setOC(OC);
});

const HUB = [
  { id: "k1", type: "sketch", p: { plane: "XY", shape: "circle", d: 40, at: [0, 0] } },
  { id: "k2", type: "push", p: { depth: 50 } },
  { id: "k3", type: "hole", p: { d: 12, at: [0, 0], axis: "z", thru: false, depth: 25 } },
  { id: "k4", type: "sketch", p: { plane: "XY", shape: "circle", d: 14, at: [0, 0] } },
  { id: "k5", type: "push", p: { depth: 25, op: "cut" } },
];

test("the outside of a hub whose bores meet mid-axis is a boss, the two bores are holes", async () => {
  const got = await build(HUB);
  const shape = got.body;
  const cyl = cylinderFaces(shape).map((c) => [c.kind, c.diameter]).sort((a, b) => b[1] - a[1]);
  assert.deepEqual(cyl, [["convex", 40], ["hole", 14], ["hole", 12]]);
});

test("a plain plate hole is still a hole and a round bar is still a boss", async () => {
  const plate = await build([{ id: 1, type: "sketch", p: { shape: "rect", w: 60, h: 40, at: [-30, -20] } }, { id: 2, type: "push", p: { depth: 10 } },
    { id: 3, type: "hole", p: { d: 8, at: [0, 0], axis: "z", thru: true } }]);
  assert.deepEqual(cylinderFaces(plate.body).map((c) => [c.kind, c.diameter]), [["hole", 8]]);
  const bar = await build([{ id: 1, type: "sketch", p: { shape: "circle", d: 20, at: [0, 0] } }, { id: 2, type: "push", p: { depth: 30 } }]);
  const faces = cylinderFaces(bar.body);   /* a seam may split the round face in two: every piece is the same boss */
  assert.ok(faces.length >= 1 && faces.every((c) => c.kind === "convex" && c.diameter === 20), JSON.stringify(faces.map((c) => [c.kind, c.diameter])));
});
