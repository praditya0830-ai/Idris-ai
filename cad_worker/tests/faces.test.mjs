/* The measuring instrument itself (Part 3): shapes whose answer is known, measured to +-0.1%.
 *
 * A judge is only as good as its ruler. These four shapes are the ones the order names: a box minus a cylinder, a
 * rounded corner from `drawRoundedRectangle`, a ring of 8 holes, and an L profile. Each test compares the kernel's
 * measurement with the analytic answer, not with the recipe.
 */
import { test, before } from "node:test";
import assert from "node:assert/strict";
import * as R from "replicad";
import opencascade from "replicad-opencascadejs";
import { createRequire } from "node:module";
import { build } from "../builder.mjs";
import { meshOf, cylinderFaces, planeFaces, holePatterns, removedBlocks, measureFaces } from "../measure.mjs";

const require = createRequire(import.meta.url);
const near = (got, want, tol = 0.001) => Math.abs(got - want) <= tol * Math.abs(want) + 1e-6;

before(async () => {
  const wasm = require.resolve("replicad-opencascadejs/wasm");
  const OC = await opencascade({ locateFile: () => wasm });
  R.setOC(OC);
});

const PLATE_WITH_HOLE = [
  { id: 1, type: "sketch", p: { shape: "rect", w: 80, h: 50 } },
  { id: 2, type: "push", p: { depth: 30 } },
  { id: 3, type: "hole", p: { d: 15, at: [20, 25], thru: true } },
];

test("a box minus a 15 mm cylinder: one hole of Ø15 whose axis probe finds no material", async () => {
  const { body } = build(PLATE_WITH_HOLE);
  const cyl = cylinderFaces(body);
  assert.equal(cyl.length, 1, JSON.stringify(cyl));
  assert.equal(cyl[0].kind, "hole");
  assert.equal(cyl[0].axis, "z");
  assert.ok(near(cyl[0].diameter, 15, 0.001), String(cyl[0].diameter));
  assert.ok(near(cyl[0].diameter_from_area, 15, 0.001), String(cyl[0].diameter_from_area));
  assert.ok(Math.abs(cyl[0].center[0] - 20) <= 0.05 && Math.abs(cyl[0].center[1] - 25) <= 0.05,
    JSON.stringify(cyl[0].center));
});

test("a boss is convex, by the same axis probe that makes a hole a hole", async () => {
  const boss = R.drawCircle(8).sketchOnPlane("XY").extrude(10);
  const base = R.makeBaseBox(40, 40, 4).translate([-20, -20, 0]);
  const shape = base.fuse(boss);
  const cyl = cylinderFaces(shape);
  assert.equal(cyl.length, 1);
  assert.equal(cyl[0].kind, "convex");
  assert.ok(near(cyl[0].diameter, 16, 0.001), String(cyl[0].diameter));
});

test("R5 corners from drawRoundedRectangle measure Ø10 cylinders at the four corners", async () => {
  const shape = R.drawRoundedRectangle(60, 40, 5).sketchOnPlane("XY").extrude(8);
  const cyl = cylinderFaces(shape).filter((c) => c.axis === "z");
  assert.equal(cyl.length, 4, JSON.stringify(cyl));
  for (const c of cyl) {
    assert.ok(near(c.diameter, 10, 0.001), String(c.diameter));
    assert.equal(c.kind, "convex");
  }
  const planes = planeFaces(shape, 100);
  const flat = planes.planes.filter((p) => Math.abs(p.normal[2]) > 0.99);
  assert.equal(flat.length, 2);                         // top and bottom
  assert.ok(near(planes.planes.reduce((a, p) => Math.max(a, p.area), 0), 60 * 40 - (4 - Math.PI) * 25, 0.01));
});

test("a ring of 8 holes on a Ø95 circle: count, diameter, PCD and 45 degree spacing", async () => {
  const steps = [
    { id: 1, type: "sketch", p: { shape: "circle", d: 110 } },
    { id: 2, type: "push", p: { dist: 8 } },
    { id: 3, type: "pattern", p: { kind: "circle", count: 8, d: 6.6, pcd: 95, at: [0, 0] } },
  ];
  const { body } = build(steps);
  const cyl = cylinderFaces(body);
  assert.equal(cyl.filter((c) => c.kind === "hole").length, 8, JSON.stringify(cyl.map((c) => [c.diameter, c.kind])));
  const pat = holePatterns(cyl);
  assert.equal(pat.counts[0].count, 8);
  assert.ok(Math.abs(pat.counts[0].diameter - 6.6) <= 0.05, String(pat.counts[0].diameter));
  assert.equal(pat.circles.length, 1);
  assert.ok(near(pat.circles[0].pcd, 95, 0.001), String(pat.circles[0].pcd));
  assert.ok(near(pat.circles[0].spacing_deg, 45, 0.001));
  assert.equal(pat.circles[0].even, true);
});

test("an L profile is two large planes at 90 degrees, and its bounding box is the legs", async () => {
  const steps = [
    { id: 1, type: "sketch", p: { points: [[0, 0], [40, 0], [40, 3], [3, 3], [3, 60], [0, 60]], closed: true } },
    { id: 2, type: "push", p: { depth: 40 } },
  ];
  const { body } = build(steps);
  const planes = planeFaces(body, 20);
  const at90 = planes.angles.filter((a) => Math.abs(a.angle_deg - 90) <= 0.5
    && a.area_a > 100 && a.area_b > 100);
  assert.ok(at90.length >= 1, JSON.stringify(planes.angles.slice(0, 8)));
  const b = body.boundingBox.bounds;
  assert.ok(near(b[1][0] - b[0][0], 40, 0.001) && near(b[1][1] - b[0][1], 60, 0.001), JSON.stringify(b));
});

test("a pocket is an enclosed block of removed material, and a keyway is not enclosed", async () => {
  const pocket = [
    { id: 1, type: "sketch", p: { shape: "rect", w: 60, h: 40 } },
    { id: 2, type: "push", p: { depth: 20 } },
    { id: 3, type: "sketch", p: { shape: "rect", w: 30, h: 20, at: [10, 10] } },
    { id: 4, type: "push", p: { dist: 8, op: "cut", z: 8 } },
  ];
  const { body } = build(pocket);
  const mesh = meshOf(body, 0.6);
  const blocks = removedBlocks(mesh, body.boundingBox.bounds, { step: 1 });
  const enclosed = blocks.filter((b) => b.enclosed && b.volume > 1000);
  assert.ok(enclosed.length >= 1, JSON.stringify(blocks.slice(0, 3)));
  const box = enclosed[0];
  assert.ok(Math.abs(box.size[0] - 30) <= 2 && Math.abs(box.size[1] - 20) <= 2 && Math.abs(box.size[2] - 8) <= 2,
    JSON.stringify(box.size));

  const shaft = R.makeCylinder(10, 60);
  const key = R.makeBaseBox(6, 60, 3).translate([8, -30, -1.5]);
  const cut = shaft.cut(key);
  const kblocks = removedBlocks(meshOf(cut, 0.6), cut.boundingBox.bounds, { step: 1 });
  const open = kblocks.filter((b) => b.open && b.size.filter((s) => s <= 8).length >= 2);
  assert.ok(open.length >= 1, JSON.stringify(kblocks.map((b) => b.size)));
});

test("a keyway in a round shaft is sized from the round stock, not from the box corners", async () => {
  // Bagian 3 of 9 Dec 2026: a 1/2 in key (12.7 x 6.35) in a 2 in shaft, 3 in long. The bbox complement of a round
  // shaft is four corner slabs and the keyway is lost in them; the stock minus the part is the keyway.
  const shaft = R.makeCylinder(25.4, 254);
  const key = R.makeBaseBox(12.7, 6.35, 76.2).translate([-6.35, 25.4 - 6.35, (254 - 76.2) / 2]);
  const cut = shaft.cut(key);
  const got = measureFaces(cut, meshOf(cut, 0.6), { removed: { tolerance: 0.1 } });
  const block = (got.removed || []).find((r) => r.stock && r.open);
  assert.ok(block, JSON.stringify(got.removed.map((r) => r.size)));
  const near1 = (g, want) => Math.abs(g - want) <= 0.01 * Math.abs(want) + 1e-6;
  assert.ok(near1(block.size[0], 12.7), `width ${block.size[0]} is not 12.7`);
  assert.ok(near1(block.size[1], 6.35), `depth ${block.size[1]} is not 6.35`);
  assert.ok(near1(block.size[2], 76.2), `length ${block.size[2]} is not 76.2`);
  // the four corner slabs of the bbox are gone: only the cut is reported
  assert.equal((got.removed || []).length, 1, JSON.stringify(got.removed.map((r) => r.size)));
});

test("measureFaces returns every read in one object the check can consume", async () => {
  const { body } = build(PLATE_WITH_HOLE);
  const got = measureFaces(body, meshOf(body, 0.6));
  for (const key of ["cylinders", "planes", "angles", "hole_counts", "bolt_circles", "removed", "source"]) {
    assert.ok(key in got, key);
  }
  assert.equal(got.cylinders[0].kind, "hole");
});
