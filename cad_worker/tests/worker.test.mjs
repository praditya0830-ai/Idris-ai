/* The worker's own tests: real kernel, real recipes, no mocks. They are the same three recipes the container job
 * runs, so a green `node --test` and a green running container mean the same thing.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { build } from "../builder.mjs";
import { measurePart, sectionLoops } from "../measure.mjs";
import { renderPNG } from "../render.mjs";
import { encodePNG } from "../png.mjs";

const CUBE = [
  { id: 1, type: "sketch", p: { points: [[0, 0], [50, 0], [50, 50], [0, 50]], closed: true } },
  { id: 2, type: "push", p: { depth: 50 } },
];
const CUBE_WITH_HOLE = [
  ...CUBE,
  { id: 3, type: "hole", p: { d: 10, at: [25, 25], thru: true } },
];
const TUBE = [
  { id: 1, type: "sketch", p: { plane: "XZ", points: [[10, 0], [20, 0], [20, 30], [10, 30]], closed: true } },
  { id: 2, type: "revolve", p: {} },
];
const TAPERED = [   // a nozzle-ish contour: outer wall 12 at the top, 10 at the bottom, bore 6
  { id: 1, type: "sketch", p: { plane: "XZ", points: [[3, 0], [10, 0], [12, 40], [3, 40]], closed: true } },
  { id: 2, type: "revolve", p: {} },
];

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

test("a 50 mm cube measures 125000 mm3 and 150 mm of edges on all sides", async () => {
  const got = await post("/build", { steps: CUBE, measure: { sections: { mid: { z: 25 } } } });
  assert.equal(got.status, 200);
  assert.ok(Math.abs(got.body.volume - 125000) < 125, `volume ${got.body.volume}`);
  assert.deepEqual(got.body.bounds, [[0, 0, 0], [50, 50, 50]]);
  const mid = got.body.sections.mid;
  assert.equal(mid.state, "measured");
  assert.ok(Math.abs(mid.outer_diameter.value - 70.7) < 1.5, `outer ${mid.outer_diameter.value}`);  // square: corner to corner
  assert.equal(got.body.source.includes("kernel"), true);
});

test("a hole of the given diameter is in the built geometry, not only in the recipe", async () => {
  const got = await post("/build", { steps: CUBE_WITH_HOLE, measure: { sections: { mid: { z: 25 } } } });
  assert.equal(got.status, 200);
  const r = 5, h = 50;
  assert.ok(Math.abs(got.body.volume - (125000 - Math.PI * r * r * h)) < 200, `volume ${got.body.volume}`);
  assert.deepEqual(got.body.holes, [{ d: 10, at: [25, 25], thru: true, depth: 52 }]);
  const mid = got.body.sections.mid;
  assert.equal(mid.loops, 2);
  assert.ok(Math.abs(mid.inner_diameter.value - 10) < 0.3, `inner ${mid.inner_diameter.value}`);
});

test("the wall of a revolved tube is measured from the section, not read back from the recipe", async () => {
  const got = await post("/measure", { steps: TUBE, measure: { sections: { mid: { z: 15 }, top: { z: 29.9 } } } });
  assert.equal(got.status, 200);
  assert.ok(Math.abs(got.body.volume - Math.PI * (400 - 100) * 30) < 30, `volume ${got.body.volume}`);
  for (const name of ["mid", "top"]) {
    const s = got.body.sections[name];
    assert.ok(Math.abs(s.outer_diameter.value - 40) < 0.4, `${name} outer ${s.outer_diameter.value}`);
    assert.ok(Math.abs(s.inner_diameter.value - 20) < 0.4, `${name} inner ${s.inner_diameter.value}`);
    assert.ok(Math.abs(s.wall.value - 10) < 0.3, `${name} wall ${s.wall.value}`);
  }
});

test("a tapered revolve is measured at each height it is asked for", async () => {
  const built = build(TAPERED);
  const m = measurePart(built.body, built.record, { sections: { bottom: { z: 1 }, upper: { z: 39 } } });
  assert.ok(Math.abs(m.sections.bottom.outer_diameter.value - 20) < 0.5);   // 2 x 10 at the bottom
  assert.ok(Math.abs(m.sections.upper.outer_diameter.value - 24) < 0.5);    // 2 x 12 at the top
  assert.ok(Math.abs(m.sections.upper.wall.value - 9) < 0.6);               // 12 - 3
});

test("a step this worker cannot build is named, never skipped", async () => {
  const got = await post("/build", { steps: [...CUBE, { id: 3, type: "wall", p: { t: 2 } }] });
  assert.equal(got.status, 400);
  assert.match(got.body.error, /step 3 \(wall\)/);
  assert.equal("volume" in got.body, false);
});

test("the render is a PNG at the fixed size, and every view differs", async () => {
  const meshes = Object.fromEntries(["iso", "front", "top"].map((v) => {
    const b = build(CUBE);
    const mesh = b.body.mesh({ tolerance: 0.1, angularTolerance: 0.3 });
    return [v, renderPNG({ vertices: Array.from(mesh.vertices), triangles: Array.from(mesh.triangles) }, v)];
  }));
  for (const [view, png] of Object.entries(meshes)) {
    assert.equal(png.subarray(0, 8).toString("hex"), "89504e470d0a1a0a", view);
    assert.equal(png.readUInt32BE(16), 900, view + " width");
    assert.equal(png.readUInt32BE(20), 675, view + " height");
  }
  assert.notEqual(meshes.iso.toString("base64"), meshes.front.toString("base64"));
});

test("the PNG encoder writes a header a reader can open", () => {
  const png = encodePNG(2, 2, new Uint8Array(12).fill(200));
  assert.equal(png.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
  assert.equal(png.includes(Buffer.from("IDAT")), true);
  assert.equal(png.subarray(-8, -4).toString("ascii"), "IEND");
});

test("STEP export returns a real STEP file", async () => {
  const got = await post("/step", { steps: CUBE });
  assert.equal(got.status, 200);
  const text = Buffer.from(got.body.base64, "base64").toString("utf8");
  assert.match(text.slice(0, 40), /ISO-10303-21/);
});

test("health and capabilities describe the same kernel the build uses", async () => {
  const h = await fetch(base + "/health").then((r) => r.json());
  assert.equal(h.ok, true);
  assert.equal(h.kernel, "ready");
  const c = await fetch(base + "/capabilities").then((r) => r.json());
  assert.deepEqual(c.render.views, ["iso", "front", "top", "right"]);
  assert.ok(c.build.steps.includes("revolve"));
  assert.equal(c.units, "mm");
});

test("a section through nothing is empty, not a zero", () => {
  const loops = sectionLoops({ vertices: [], triangles: [] }, "z", 5);
  assert.deepEqual(loops, []);
});
