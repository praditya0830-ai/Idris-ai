/* 2 Jan 2027 (Muse queue item 5): the Studio's own builder on the server gives the numbers the Studio UI gives for the
 * same recipe. The expected values are the ones Idris-studio's browser specs measured in the page (same kernel build):
 *   tests/muse-2jan-item4b.spec.mjs — the five-part assembly at gap 140 and 160;
 *   tests/muse-2jan-item4.spec.mjs  — the mitred table frame. */
import { test, before } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import * as R from "replicad";
import opencascade from "replicad-opencascadejs";
import { createRequire } from "node:module";
import { studioPart, studioAssembly, studioStep } from "../studio_api.mjs";

const require = createRequire(import.meta.url);
before(async () => { const OC = await opencascade({ locateFile: () => require.resolve("replicad-opencascadejs/wasm") }); R.setOC(OC); });
const near = (a, b, t, m) => assert.ok(Math.abs(a - b) <= t, `${m}: ${a} vs ${b}`);
const five = () => JSON.parse(fs.readFileSync(new URL("../../tests/fixtures/five_part_assembly.json", import.meta.url))).assembly;

test("five-part assembly at gap 140: the numbers the Studio page measured", async () => {
  const got = await studioAssembly(R, five());
  const by = (n) => got.report.components.find((c) => c.name === n);
  assert.equal(got.report.built, 6);
  near(by("Shaft").volume_mm3, 107992.24746714915, 1e-6, "shaft volume (Studio 107 992.247)");
  near(by("Cover").volume_mm3, 95452.60889603852, 1e-6, "cover volume (Studio 95 452.609)");
  near(by("Pedestal 1").mass_g, 2347.8, 0.05, "pedestal mass (Studio BOM 2 347.8 g)");
  near(by("Gear m2 z36").mass_g, 555.5, 0.05, "gear mass (Studio BOM 555.5 g)");
  assert.deepEqual([by("Pedestal 1").t[0], by("Pedestal 2").t[0]], [-70, 70]);
  assert.equal(got.report.interference.length, 0, JSON.stringify(got.report.interference));
});

test("…gap 160: pedestals at ±80, shaft 240 long (Studio 117 809.725 mm³), still no interference", async () => {
  const a = five(); a.params[0].value = 160;
  const got = await studioAssembly(R, a);
  const by = (n) => got.report.components.find((c) => c.name === n);
  near(by("Shaft").volume_mm3, 117809.72450961726, 1e-6, "shaft volume at 160");
  near(by("Shaft").bounds[1][0] - by("Shaft").bounds[0][0], 240, 1e-6, "shaft length");
  assert.deepEqual([by("Pedestal 1").t[0], by("Pedestal 2").t[0]], [-80, 80]);
  assert.equal(got.report.interference.length, 0);
});

test("a part: the mitred table frame of brief 1 (Studio 1 527 360 mm³, 2 × 1200 + 2 × 600 long point)", async () => {
  const ents = [[-580, -280], [580, -280], [580, 280], [-580, 280]].map((a, i, c) => ({ id: "e" + i, t: "line", a, b: c[(i + 1) % 4], c: 0 }));
  const got = await studioPart(R, { name: "Table frame", material: "aluminium", features: [{ id: "s", type: "sketch", p: { prof: "ents", plane: "XY", at: "value", off: 750, u: 0, v: 0, ents, rels: [], dims: [] } }, { id: "m", type: "member", p: { profile: "SHS 40x40x3", trim: "mitre", op: "add" } }] });
  near(got.report.volume_mm3, 1527360, 1e-3, "frame volume");
  assert.equal(got.report.material, "Structural steel S235");
  const cut = got.part.features[1].cut.map((c) => +c.len.toFixed(3)).sort((x, y) => x - y);
  assert.deepEqual(cut, [600, 600, 1200, 1200]);
});

test("an overlap is found and a failed step is reported, not hidden", async () => {
  const box = (x) => ({ name: "B" + x, material: "steel", features: [{ id: "b", type: "shape", p: { kind: "box", L: 20, W: 20, H: 20, x: 0, y: 0, z: 0, op: "add" } }] });
  const got = await studioAssembly(R, { comps: [{ name: "A", part: box(0), t: [0, 0, 0] }, { name: "B", part: box(1), t: [10, 0, 0] }] });
  near(got.report.interference[0].volume_mm3, 4000, 1e-6, "10 × 20 × 20 overlap");
  const bad = await studioPart(R, { name: "bad", features: [{ id: "b", type: "shape", p: { kind: "box", L: 20, W: 20, H: 20, x: 0, y: 0, z: 0, op: "add" } }, { id: "r", type: "revolve", p: { axis: "Z", angle: 360, op: "add" } }] });
  assert.equal(bad.report.failed_steps, 1);
  assert.match(bad.report.steps[1].error, /needs a Sketch before it/);
});

test("STEP of the assembly holds every component", async () => {
  const got = await studioAssembly(R, five());
  const st = await studioStep(R, got.comps.map((c) => c.shape));
  const txt = Buffer.from(st.base64, "base64").toString("latin1");
  assert.ok(st.bytes > 100000 && /ISO-10303-21/.test(txt) && (txt.match(/MANIFOLD_SOLID_BREP/g) || []).length >= 6, `${st.bytes} bytes`);
});
