/* Builder tier 1a (13 Dec 2026): reference planes / axes, and a circular pattern of the last solid feature.
 *
 * The numbers are worked out by hand and built independently with the kernel's own primitives, not with the step
 * under test: a plate 40 x 20 x 10 plus a 10 x 10 x 5 boss on a reference plane at z = 10 is 8000 + 500 = 8500 mm3,
 * and four 10 x 10 x 5 bosses turned 90 deg about the plate's centre are 4 x 500 = 2000 mm3 on top of the plate.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { build, kernel as R } from '../builder.mjs';
process.env.IDRIS_CAD_WORKER_NO_LISTEN = '1';
const { initKernel } = await import('../server.mjs');

const vol = (b) => R.measureVolume(b);

test('a sketch sits on a named reference plane at its offset', async () => {
  await initKernel();
  const got = build([
    { type: 'sketch', p: { shape: 'rect', w: 40, h: 20 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'refplane', p: { plane: 'XY', offset: 10, name: 'p1' } },
    { type: 'sketch', p: { shape: 'rect', w: 10, h: 10, at: [5, 5], refplane: 'p1' } },
    { type: 'push', p: { depth: 5 } },
  ]);
  assert.ok(Math.abs(vol(got.body) - 8500) < 1e-6, `volume ${vol(got.body)}`);
  assert.equal(Math.round(got.body.boundingBox.bounds[1][2] * 1000) / 1000, 15);
  assert.equal(got.record.refplanes[0].name, 'p1');
});

test('a second reference with the same name is refused', async () => {
  await initKernel();
  assert.throws(() => build([
    { type: 'refplane', p: { plane: 'XY', offset: 5, name: 'p1' } },
    { type: 'refplane', p: { plane: 'XY', offset: 9, name: 'p1' } },
  ]), /already exists/);
});

test('a sketch on a reference plane cannot also give its own origin', async () => {
  await initKernel();
  assert.throws(() => build([
    { type: 'refplane', p: { plane: 'XY', offset: 5, name: 'p1' } },
    { type: 'sketch', p: { shape: 'rect', w: 10, h: 10, origin: 3, refplane: 'p1' } },
  ]), /cannot also give its own plane/);
});

test('a circular feature pattern turns the last boss four times about the plate centre', async () => {
  await initKernel();
  const steps = [
    { type: 'sketch', p: { shape: 'rect', w: 60, h: 60 } },
    { type: 'push', p: { depth: 5 } },
    // the boss sits 15 mm off the centre, so its four turns are four different bosses on the plate
    { type: 'sketch', p: { shape: 'rect', w: 10, h: 10, at: [40, 25], origin: 5 } },
    { type: 'push', p: { depth: 5 } },
    { type: 'pattern', p: { feature: 'last', kind: 'circle', count: 4, center: [30, 30, 5] } },
  ];
  const got = build(steps).body;
  // hand: plate 60 x 60 x 5 = 18000, then four 10 x 10 x 5 bosses = 2000, all on the top face
  assert.ok(Math.abs(vol(got) - 20000) < 1e-6, `volume ${vol(got)}`);
  const boss = R.drawRectangle(10, 10).sketchOnPlane('XY', 5).extrude(5).translate([45, 30, 0]);
  const legacy = R.drawRectangle(60, 60).sketchOnPlane('XY').extrude(5).translate([30, 30, 0])
    .fuse(boss)
    .fuse(boss.clone().rotate(90, [30, 30, 5], [0, 0, 1]))
    .fuse(boss.clone().rotate(180, [30, 30, 5], [0, 0, 1]))
    .fuse(boss.clone().rotate(270, [30, 30, 5], [0, 0, 1]));
  assert.ok(Math.abs(vol(got) - vol(legacy)) / vol(legacy) <= 0.001, `volume ${vol(got)} vs ${vol(legacy)}`);
});

test('a circular pattern turns about a named reference axis when one is given', async () => {
  await initKernel();
  const got = build([
    { type: 'sketch', p: { shape: 'rect', w: 60, h: 60 } },
    { type: 'push', p: { depth: 5 } },
    { type: 'refaxis', p: { point: [30, 30, 5], dir: [0, 0, 1], name: 'a1' } },
    { type: 'sketch', p: { shape: 'rect', w: 10, h: 10, at: [40, 25], origin: 5 } },
    { type: 'push', p: { depth: 5 } },
    { type: 'pattern', p: { feature: 'last', kind: 'circle', count: 2, refaxis: 'a1' } },
  ]).body;
  assert.ok(Math.abs(vol(got) - 19000) < 1e-6, `volume ${vol(got)}`);   // 18000 + 2 x 500
});

test('a pattern that names a reference axis that does not exist says so', async () => {
  await initKernel();
  assert.throws(() => build([
    { type: 'sketch', p: { shape: 'rect', w: 20, h: 20 } },
    { type: 'push', p: { depth: 5 } },
    { type: 'pattern', p: { feature: 'last', kind: 'circle', count: 4, refaxis: 'nope' } },
  ]), /no reference axis named 'nope'/);
});
