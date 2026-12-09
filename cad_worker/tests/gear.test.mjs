/* Bagian 3.2 of 8 Dec 2026: the kernel counts a gear's teeth.

The count is read from the built geometry, not from the recipe: the section at the middle of the gear's thickness is
a closed outline, and a tooth is a run of that outline that stands further out than the gap between the root circle
and the tip circle. The tip diameter comes from the same outline, so "module 2, 30 teeth" is checked by a number a
person can measure on the part (64 mm tip) instead of by the word "gear".

The test builds a real involute gear: module 2, 30 teeth, 20° pressure angle. Each flank is the involute of the base
circle, sampled at five radii, so the outline is a gear and not a saw blade.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";

let base, server;
before(async () => {
  process.env.IDRIS_CAD_WORKER_NO_LISTEN = "1";          // the test owns the listener
  const mod = await import("../server.mjs");
  server = mod.server;
  await mod.initKernel();
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  base = "http://127.0.0.1:" + server.address().port;
});
after(() => new Promise((r) => server.close(r)));

const post = (path, body) => fetch(base + path, {
  method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
}).then(async (r) => ({ status: r.status, body: await r.json() }));

/** A straight-sided approximation of a 20° involute gear, as one closed polygon: the outline the kernel can build. */
function involuteGear({ module: m, teeth: z, pressureDeg = 20, faceWidth = 20, samples = 5 }) {
  const rp = (m * z) / 2, rt = rp + m, rf = rp - 1.25 * m;
  const alpha = (pressureDeg * Math.PI) / 180;
  const rb = rp * Math.cos(alpha);
  const inv = (a) => Math.tan(a) - a;
  const baseInv = inv(alpha);
  // half the angular width of one tooth at radius r: tooth thickness at the pitch circle is half the pitch
  const halfWidth = (r) => Math.PI / (2 * z) - (inv(Math.acos(Math.min(1, rb / r))) - baseInv);
  const radii = [];
  const rStart = Math.max(rb, rf);
  for (let i = 0; i <= samples; i++) radii.push(rStart + ((rt - rStart) * i) / samples);
  const step = (2 * Math.PI) / z;
  const points = [];
  for (let k = 0; k < z; k++) {
    const c = k * step;
    points.push([rf * Math.cos(c - halfWidth(rf)), rf * Math.sin(c - halfWidth(rf))]);
    for (const r of radii) points.push([r * Math.cos(c - halfWidth(r)), r * Math.sin(c - halfWidth(r))]);
    for (const r of [...radii].reverse()) points.push([r * Math.cos(c + halfWidth(r)), r * Math.sin(c + halfWidth(r))]);
    points.push([rf * Math.cos(c + halfWidth(rf)), rf * Math.sin(c + halfWidth(rf))]);
  }
  return { steps: [{ id: 1, type: "sketch", p: { points, closed: true } },
    { id: 2, type: "push", p: { depth: faceWidth } }], tip: 2 * rt, root: 2 * rf };
}

test("a gear of module 2 and 30 teeth measures 30 teeth and a 64 mm tip circle", async () => {
  const gear = involuteGear({ module: 2, teeth: 30, faceWidth: 20 });
  const got = await post("/build", { steps: gear.steps });
  assert.equal(got.status, 200, JSON.stringify(got.body).slice(0, 300));
  const read = got.body.faces.gear;
  assert.ok(read, "the worker reported no gear at all");
  assert.equal(read.teeth, 30, `teeth ${read.teeth}`);
  assert.ok(Math.abs(read.tip_diameter - 64) <= 64 * 0.01,
    `tip diameter ${read.tip_diameter}, expected 64 ±1%`);
  assert.ok(Math.abs(read.root_diameter - gear.root) <= gear.root * 0.03,
    `root diameter ${read.root_diameter}, expected about ${gear.root}`);
  // the tooth count is read at the middle of the thickness, so a section anywhere else is not what decided it
  assert.ok(Math.abs(read.at - 10) <= 0.51, `read at z=${read.at}, not the middle of a 20 mm gear`);
});

test("the same gear with 12 teeth is counted as 12, not as a number the recipe said", async () => {
  const gear = involuteGear({ module: 2, teeth: 12, faceWidth: 10 });
  const got = await post("/build", { steps: gear.steps });
  assert.equal(got.status, 200);
  assert.equal(got.body.faces.gear.teeth, 12);
});

test("a plain cylinder is not a gear, and is not reported with zero teeth", async () => {
  const got = await post("/build", { steps: [
    { id: 1, type: "sketch", p: { shape: "circle", d: 40 } },
    { id: 2, type: "push", p: { depth: 10 } }] });
  assert.equal(got.status, 200);
  assert.equal(got.body.faces.gear, null);
});
