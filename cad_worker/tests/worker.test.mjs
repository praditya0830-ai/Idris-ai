/* The worker's own tests: real kernel, real recipes, no mocks. They are the same three recipes the container job
 * runs, so a green `node --test` and a green running container mean the same thing.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { build, STEP_SCHEMA } from "../builder.mjs";
import { readFileSync } from "node:fs";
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

const PLATE = [
  { id: 1, type: "sketch", p: { shape: "rect", w: 80, h: 50 } },
  { id: 2, type: "push", p: { dist: 30 } },
];
/* Part 2a: the pocket the instruction sizes - 80 x 50 x 30, 3 mm wall on every side, closed under a 3 mm floor.
 * The assumption (closed, not open on one face) is written here and in the docs: the open variant would be a 74 x 44
 * x 27 cavity and 32088 mm3, and the two are never mixed. */
const POCKET = [
  ...PLATE,
  { id: 3, type: "sketch", p: { shape: "rect", w: 74, h: 44, at: [3, 3] } },
  { id: 4, type: "push", p: { dist: 24, op: "cut", z: 6 } },
];
const HOLE_15 = [...PLATE, { id: 3, type: "hole", p: { d: 15, at: [20, 25], thru: true } }];
// An M6 bolt hole is the ISO 273 medium clearance Ø6.6, not the bolt's own Ø6 (Part 3c of 5 Dec 2026).
const CORNERS_M6 = [...PLATE, { id: 3, type: "pattern", p: { kind: "corner", count: 4, d: 6.6, inset: 4 } }];
const FLANGE_PCD95 = [
  { id: 1, type: "sketch", p: { shape: "circle", d: 110 } },
  { id: 2, type: "push", p: { dist: 8 } },
  { id: 3, type: "pattern", p: { kind: "circle", count: 8, d: 6.6, pcd: 95, at: [0, 0] } },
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
  assert.deepEqual(got.body.holes, [{ d: 10, at: [25, 25], axis: "z", thru: true, depth: 52 }]);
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

test("a cut extrude leaves a closed pocket of the analytic volume", async () => {
  const got = await post("/build", { steps: POCKET, measure: { sections: { wall: { z: 15 } } } });
  assert.equal(got.status, 200);
  const want = 80 * 50 * 30 - 74 * 44 * 24;           // 41856 mm3: closed cavity, 3 mm floor and walls
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}, want ${want}`);
  const wall = got.body.sections.wall;
  assert.equal(wall.loops, 2);
  // The inner reading is twice the mean radius of the cavity loop (75.06 mm for a 74 x 44 rectangle), not its
  // diagonal; the wall of the section is the number this test can hold to 0.5 mm.
  assert.ok(wall.inner_diameter.value > 70 && wall.inner_diameter.value < 80, `inner ${wall.inner_diameter.value}`);
  assert.ok(Math.abs(wall.wall.value - 3) < 0.5, `wall ${wall.wall.value}`);
  assert.deepEqual(got.body.bounds, [[0, 0, 0], [80, 50, 30]]);
});

test("a Ø15 through hole removes its cylinder from a body with no pocket", async () => {
  const got = await post("/build", { steps: HOLE_15, measure: { sections: { mid: { z: 15 } } } });
  assert.equal(got.status, 200);
  const want = 80 * 50 * 30 - Math.PI * 7.5 * 7.5 * 30;   // 114698.56 mm3
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}, want ${want}`);
  assert.equal(got.body.holes.length, 1);
  assert.deepEqual(got.body.holes[0].at, [20, 25]);
  assert.ok(Math.abs(got.body.sections.mid.inner_diameter.value - 15) < 0.3);
});

test("four corner M6 bolt holes are four Ø6.6 holes at the corners", async () => {
  const got = await post("/build", { steps: CORNERS_M6 });
  assert.equal(got.status, 200);
  const want = 80 * 50 * 30 - 4 * Math.PI * 3.3 * 3.3 * 30;   // 115894.56 mm3: ISO 273 medium clearance, not Ø6
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}, want ${want}`);
  assert.equal(got.body.holes.length, 4);
  const centres = got.body.holes.map((h) => h.at.join(",")).sort();
  assert.deepEqual(centres, ["4,4", "4,46", "76,4", "76,46"]);
});

test("8 x M6 bolt holes on a PCD 95 are 8 Ø6.6 holes 45 degrees apart at 47.5 mm", async () => {
  const got = await post("/build", { steps: FLANGE_PCD95 });
  assert.equal(got.status, 200);
  const want = Math.PI * 55 * 55 * 8 - 8 * Math.PI * 3.3 * 3.3 * 8;   // 73837.04 mm3
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}, want ${want}`);
  assert.equal(got.body.holes.length, 8);
  const angles = got.body.holes.map((h) => (Math.atan2(h.at[1], h.at[0]) * 180) / Math.PI)
    .map((a) => (a + 360) % 360).sort((a, b) => a - b);
  for (let i = 0; i < 8; i++) assert.ok(Math.abs(angles[i] - i * 45) < 1e-3, angles.join(","));
  for (const h of got.body.holes) {
    assert.ok(Math.abs(Math.hypot(h.at[0], h.at[1]) - 47.5) < 1e-3, `radius ${Math.hypot(h.at[0], h.at[1])}`);
  }
});

test("a cut step takes the sketch before it", async () => {
  const steps = [
    ...PLATE,
    { id: 3, type: "sketch", p: { shape: "circle", d: 10, at: [40, 25] } },
    { id: 4, type: "cut", p: { depth: 10, z: 20 } },
  ];
  const got = await post("/build", { steps });
  assert.equal(got.status, 200);
  const want = 80 * 50 * 30 - Math.PI * 5 * 5 * 10;
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}`);
});

test("R5 on the vertical edges rounds the four outer corners, not the top and bottom edges", async () => {
  // The enclosure's R5 outer corners: four vertical edges, so the plate loses (4 - pi) R^2 of area over its height.
  const got = await post("/build", { steps: [...PLATE, { id: 3, type: "fillet", p: { r: 5, which: "vertical" } }] });
  assert.equal(got.status, 200);
  const want = (80 * 50 - (4 - Math.PI) * 25) * 30;   // 119356.20 mm3
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}, want ${want}`);
});

test("a 3 mm wall on an 80 x 50 x 30 box with the top open leaves the cavity the formula says", async () => {
  // Shell: the outside, less a 74 x 44 x 27 cavity (3 mm on every wall and on the floor).
  const got = await post("/build", { steps: [...PLATE, { id: 3, type: "wall", p: { t: 3, open: "top" } }] });
  assert.equal(got.status, 200);
  const want = 80 * 50 * 30 - 74 * 44 * 27;   // 32088 mm3
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}, want ${want}`);
});

test("a revolved nozzle measures the throat and the exit the recipe states, within 1 %", async () => {
  // A plain conical nozzle: throat Ø20 at z = 0, exit Ø44 at z = 20, revolved from its own profile.
  const steps = [
    { id: 1, type: "sketch", p: { plane: "XZ", points: [[0, 0], [10, 0], [22, 20], [0, 20]], closed: true } },
    { id: 2, type: "revolve", p: { axis: [0, 0, 1] } },
  ];
  const got = await post("/build", { steps, measure: { sections: { throat: { z: 0.5 }, exit: { z: 19.5 } } } });
  assert.equal(got.status, 200);
  // The same taper, worked out by hand: Ø = 20 + (44 - 20) * z / 20.
  for (const [name, z, want] of [["throat", 0.5, 20 + 24 * 0.5 / 20], ["exit", 19.5, 20 + 24 * 19.5 / 20]]) {
    const sec = got.body.sections[name];
    assert.equal(sec.state, "measured", `${name}: ${JSON.stringify(sec)}`);
    const d = sec.outer_diameter.value;
    assert.ok(Math.abs(d - want) / want < 0.01, `${name}: ${d}, want ${want}`);
  }
});

test("an operation the kernel does not build is named, not half built", async () => {
  const got = await post("/build", { steps: [...CUBE, { id: 3, type: "sweep", p: {} }] });
  assert.equal(got.status, 400);
  assert.match(got.body.error, /operation 'sweep' not supported by the server kernel/);
  assert.equal("volume" in got.body, false);
});

test("a step this worker cannot build is named, never skipped", async () => {
  // `wall` used to be the example here; since Part 2b it is built, so the test names a feature that is still out
  // of the kernel's list.
  const got = await post("/build", { steps: [...CUBE, { id: 3, type: "loft", p: {} }] });
  assert.equal(got.status, 400);
  assert.match(got.body.error, /step 3: operation 'loft'/);
  assert.match(got.body.error, /operation 'loft' not supported by the server kernel/);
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

/* Part 1 of 7 Dec 2026: the words a recipe was missing, each with a shape whose numbers are known by hand. The
 * brief that made them necessary: an L bracket with holes in both legs (a hole on the x axis), a flange with 8 holes
 * on a PCD (a pattern), a pocket in from the top face (a cut `from: "top"`), and an R5 that belongs on one edge.
 * The plate here is 80 x 50 x 30: 120000 mm3. */
const UPRIGHT_HOLE = [...PLATE, { id: 3, type: "hole", p: { d: 10, at: [25, 15], axis: "x", thru: true } }];
test("a hole on the x axis is drilled through the upright leg", async () => {
  const got = await post("/build", { steps: UPRIGHT_HOLE });
  assert.equal(got.status, 200, JSON.stringify(got.body).slice(0, 300));
  const want = 120000 - Math.PI * 25 * 80;            // 113716.81 mm3: Ø10 through the 80 mm width
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}, want ${want}`);
  assert.equal(got.body.holes.length, 1);
  assert.equal(got.body.holes[0].axis, "x");
  assert.deepEqual(got.body.holes[0].at, [25, 15]);   // (y, z) across an x-axis hole
});

test("a 3D origin puts the hole on its axis, not at the body's centre", async () => {
  const got = await post("/build", { steps: [...PLATE,
    { id: 3, type: "hole", p: { d: 10, origin: [-5, 25, 15], axis: "x" } }] });
  assert.equal(got.status, 200, JSON.stringify(got.body).slice(0, 300));
  const want = 120000 - Math.PI * 25 * 80;
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}, want ${want}`);
  assert.deepEqual(got.body.holes[0].at, [25, 15]);
});

test("a pattern on the y axis cuts a ring of holes through the plate's face", async () => {
  const got = await post("/build", { steps: [...PLATE,
    { id: 3, type: "pattern", p: { kind: "circle", count: 4, d: 6, pcd: 20, axis: "y", origin: [40, -5, 15] } }] });
  assert.equal(got.status, 200, JSON.stringify(got.body).slice(0, 300));
  const want = 120000 - 4 * Math.PI * 9 * 50;         // 114345.13 mm3
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}, want ${want}`);
  assert.equal(got.body.holes.length, 4);
  const centres = got.body.holes.map((h) => h.at.join(",")).sort();
  assert.deepEqual(centres, ["30,15", "40,25", "40,5", "50,15"]);   // (x, z) across a y-axis hole
});

test("a sketch on an offset plane cuts a pocket 6 mm into the top face", async () => {
  const offset = await post("/build", { steps: [...PLATE,
    { id: 3, type: "sketch", p: { plane: "XY", shape: "rect", w: 20, h: 20, at: [30, 15], origin: [0, 0, 24] } },
    { id: 4, type: "cut", p: { depth: 6 } }] });
  assert.equal(offset.status, 200, JSON.stringify(offset.body).slice(0, 300));
  const want = 120000 - 20 * 20 * 6;                  // 117600 mm3
  assert.ok(Math.abs(offset.body.volume - want) / want < 0.001, `volume ${offset.body.volume}`);
  const from_top = await post("/build", { steps: [...PLATE,
    { id: 3, type: "sketch", p: { plane: "XY", shape: "rect", w: 20, h: 20, at: [30, 15] } },
    { id: 4, type: "cut", p: { depth: 6, from: "top" } }] });
  assert.equal(from_top.status, 200, JSON.stringify(from_top.body).slice(0, 300));
  // the same pocket by the shorter road: `from:"top"` starts at the top face (z = 30 - 6)
  assert.ok(Math.abs(from_top.body.volume - want) / want < 0.001, `volume ${from_top.body.volume}`);
  assert.match(from_top.body.built_summary, /cut 6 mm from the top face/);
});

test("a fillet near one point rounds that one edge, and no other", async () => {
  const got = await post("/build", { steps: [...PLATE, { id: 3, type: "fillet", p: { r: 5, near: [40, 0, 30] } }] });
  assert.equal(got.status, 200, JSON.stringify(got.body).slice(0, 300));
  // one 80 mm top edge, R5: the corner square less its quarter circle, times the edge length
  const want = 120000 - 80 * 25 * (1 - Math.PI / 4);  // 119570.80 mm3
  assert.ok(Math.abs(got.body.volume - want) / want < 0.002, `volume ${got.body.volume}, want ${want}`);
  assert.match(got.body.built_summary, /fillet R5 on 1 edge/);
});

test("a chamfer near one point cuts that one edge", async () => {
  const got = await post("/build", { steps: [...PLATE, { id: 3, type: "chamfer", p: { d: 2, near: [40, 0, 0] } }] });
  assert.equal(got.status, 200, JSON.stringify(got.body).slice(0, 300));
  const want = 120000 - 2 * 2 * 80 / 2;               // 119840 mm3: a 2 x 2 chamfer over 80 mm
  assert.ok(Math.abs(got.body.volume - want) / want < 0.001, `volume ${got.body.volume}, want ${want}`);
});

test("a parameter a step does not take is an error with the step that does, never ignored", async () => {
  // The recipe Sonnet wrote for k6: `hole {d: 6.6, count: 8, radius: 47.5}`. It used to build one hole in the
  // middle and look finished; now it says what to write instead.
  const got = await post("/build", { steps: [...PLATE,
    { id: 3, type: "hole", p: { d: 6.6, count: 8, radius: 47.5 } }] });
  assert.equal(got.status, 400);
  assert.match(got.body.error, /hole has no 'count'\/'radius'/);
  assert.match(got.body.error, /\{type:"pattern", p:\{kind:"circle", pcd:95, count:8, d:6\.6\}\}/);
  assert.equal("volume" in got.body, false);
});

test("every step reports what it really built", async () => {
  const got = await post("/build", { steps: FLANGE_PCD95 });
  assert.equal(got.status, 200);
  assert.equal(got.body.built.length, 3);
  assert.match(got.body.built[2].summary, /pattern circle: 8 × Ø6\.6 on PCD 95 axis z, 8 holes/);
  assert.match(got.body.built_summary, /2 push: add extrude 8 mm/);
});

test("health and capabilities describe the same kernel the build uses", async () => {
  const h = await fetch(base + "/health").then((r) => r.json());
  assert.equal(h.ok, true);
  assert.equal(h.kernel, "ready");
  const c = await fetch(base + "/capabilities").then((r) => r.json());
  assert.deepEqual(c.render.views, ["iso", "front", "top", "right"]);
  assert.ok(c.build.steps.includes("revolve"));
  // Part 2a: the operations the kernel cuts with are listed, so a recipe can ask whether they are there.
  assert.ok(c.build.steps.includes("cut") && c.build.steps.includes("hole") && c.build.steps.includes("pattern"));
  assert.deepEqual(c.build.operations.pattern.kinds, ["circle", "linear", "corner"]);
  // Part 2b: shelling and a revolved profile are part of what the kernel says it builds.
  assert.ok(c.build.steps.includes("wall") && c.build.steps.includes("revolve"));
  assert.ok(c.build.operations.wall && c.build.operations.revolve);
  // Part 3a: the cavity rule and the process it applies to are part of what the kernel says it does.
  assert.ok(c.build.dfm.checks.closed_internal_cavity);
  assert.equal(c.build.dfm.checks.closed_internal_cavity.powder_escape_min_mm, 0.5);
  assert.ok(c.build.dfm.checks.closed_internal_cavity.no_tool_access.includes("cnc"));
  assert.ok(c.build.dfm.checks.closed_internal_cavity.powder_bed.includes("lpbf"));
  assert.equal(c.units, "mm");
  // Part 1 of 7 Dec 2026: the schema is served from the builder's own table, so the prompt and the check agree.
  assert.deepEqual(c.build.schema, STEP_SCHEMA);
  for (const word of ["axis", "origin"]) assert.ok(c.build.schema.hole.takes[word], `hole takes ${word}`);
  assert.ok(c.build.schema.sketch.takes.origin);
  for (const word of ["edges", "near"]) assert.ok(c.build.schema.fillet.takes[word], `fillet takes ${word}`);
  assert.ok(c.build.schema.cut.takes.from);
});

test("the schema snapshot the Python side reads is the schema the kernel serves", () => {
  // `cad_worker/schema.json` is what `recipe_from_claude` puts in its prompt when no worker is configured; this
  // test is why it can never go stale. Regenerate with `node cad_worker/tests/schema_snapshot.mjs`.
  const snapshot = JSON.parse(readFileSync(new URL("../schema.json", import.meta.url), "utf8"));
  assert.deepEqual(snapshot, STEP_SCHEMA);
});

/* Part 3a of 5 Dec 2026: a closed internal cavity. The pocket below is shut inside the plate - 6 mm of floor under
 * it and a 4 mm lid over it - which is a valid solid and a part no cutter can make. Its open twin cuts the same
 * 65120 mm3 of air in from the top face, and is buildable. Both are the same volume on purpose: the difference is
 * manufacturability, not a number. */
const POCKET_SHUT = [
  ...PLATE,
  { id: 3, type: "sketch", p: { shape: "rect", w: 74, h: 44, at: [3, 3] } },
  { id: 4, type: "push", p: { dist: 20, op: "cut", z: 6 } },
];
const POCKET_FROM_THE_TOP = [
  ...PLATE,
  { id: 3, type: "sketch", p: { shape: "rect", w: 74, h: 44, at: [3, 3] } },
  { id: 4, type: "push", p: { dist: 20, op: "cut", z: "top" } },
];

const cavityOf = async (steps, dfm) => {
  const got = await post("/build", { steps, dfm });
  assert.equal(got.status, 200, JSON.stringify(got.body).slice(0, 200));
  return (((got.body.dfm || {}).checks) || [])[0] || null;
};

test("a pocket with a lid over it is a closed cavity, red for machining", async () => {
  const c = await cavityOf(POCKET_SHUT, { process: "cnc" });
  assert.ok(c, "no dfm verdict came back");
  assert.equal(c.status, "fail");
  assert.match(c.message, /closed internal cavity cannot be machined: no tool access/);
  assert.equal(c.value, 1);
  assert.ok(Math.abs(c.cavities[0].volume_mm3 - 74 * 44 * 20) / (74 * 44 * 20) < 0.06, c.cavities[0].volume_mm3);
});

test("the same pocket cut in from the top is green for machining", async () => {
  const c = await cavityOf(POCKET_FROM_THE_TOP, { process: "cnc" });
  assert.ok(c);
  assert.equal(c.status, "pass", c.message);
  assert.match(c.message, /no closed cavity/);
});

test("a shell with the top open is not a cavity: the void meets the air at the open face", async () => {
  const c = await cavityOf([...PLATE, { id: 3, type: "wall", p: { t: 3, open: "top" } }], { process: "cnc" });
  assert.ok(c);
  assert.equal(c.status, "pass", c.message);
});

test("powder bed needs a way out: a closed cavity is red, a 1 mm escape hole makes it green", async () => {
  const sh = await cavityOf(POCKET_SHUT, { process: "lpbf" });
  assert.ok(sh);
  assert.equal(sh.status, "fail");
  assert.match(sh.message, /closed cavity without powder escape hole/);
  const with_hole = await cavityOf([...POCKET_SHUT, { id: 5, type: "hole", p: { d: 1, at: [40, 25], thru: true } }],
    { process: "lpbf" });
  assert.ok(with_hole);
  assert.equal(with_hole.status, "pass", with_hole.message);
  // a 0.3 mm hole is under the 0.5 mm the process prints reliably, and the answer says why
  const too_small = await cavityOf([...POCKET_SHUT, { id: 5, type: "hole", p: { d: 0.3, at: [40, 25], thru: true } }],
    { process: "lpbf" });
  assert.ok(too_small);
  assert.equal(too_small.status, "fail", too_small.message);
});

test("a process with no cavity rule is not judged, and never a pass", async () => {
  const c = await cavityOf(POCKET_SHUT, { process: "paper" });
  assert.ok(c);
  assert.equal(c.status, "not_checked");
  assert.match(c.message, /no closed-cavity rule for process 'paper'/);
});

test("a build that does not ask for DFM runs no rule", async () => {
  const got = await post("/build", { steps: POCKET_FROM_THE_TOP });
  assert.equal(got.status, 200);
  assert.equal(got.body.dfm, null);
});

test("a cut step accepts op 'cut' — the word a real recipe wrote — and refuses the opposite one", async () => {
  // The 7 Dec 2026 recording wrote `{type:"cut", p:{depth:27, op:"cut"}}`; the strict schema refused it, two of
  // the four enclosure recipes never built, and the gate went red. The word is redundant, not wrong.
  const ok = await post("/build", { steps: [...PLATE, { id: 3, type: "sketch", p: { shape: "rect", w: 20, h: 10, at: [40, 25] } },
    { id: 4, type: "cut", p: { depth: 2, from: "top", op: "cut" } }] });
  assert.equal(ok.status, 200, JSON.stringify(ok.body).slice(0, 300));
  assert.match(ok.body.built_summary, /cut 2 mm from the top face/);
  assert.ok(ok.body.volume < 80 * 50 * 30, `the cut removed nothing: ${ok.body.volume}`);
  // and the word cannot turn a cut into an add
  const bad = await post("/build", { steps: [...PLATE,
    { id: 3, type: "sketch", p: { shape: "rect", w: 20, h: 10, at: [40, 25] } },
    { id: 4, type: "cut", p: { depth: 2, op: "add" } }] });
  assert.equal(bad.status, 400);
  assert.match(String(bad.body.error), /removes material/);
});

test("a section through nothing is empty, not a zero", () => {
  const loops = sectionLoops({ vertices: [], triangles: [] }, "z", 5);
  assert.deepEqual(loops, []);
});
